# Safe Skill Analysis / Integration v0

## Purpose

This module implements a safe, declarative workflow for imported Markdown Skills. It parses a strict front-matter subset and known Markdown section headings, checks requested capabilities against the closed Reasoning CapabilityRegistry, scans for explicit project-policy conflicts and emits an Integration Proposal. The pipeline may build, statically test, approve and activate an immutable declarative Skill artifact.

A Skill is untrusted reference material. The workflow never executes Markdown, fenced code, examples, tests, templates, shell commands, external imports or links. It does not automatically generate Python code or grant permissions.

## Input format

UTF-8 Markdown, maximum 1,000,000 bytes.

The front matter starts and ends with a line containing `---`. Allowed fields:

- Required strings: `id`, `name`, `version`, `description`.
- Optional strings: `language`, `compatibility`.
- Optional JSON array of unique strings: `requested_capabilities`.

Unknown/duplicate fields, duplicate capability references, unsupported YAML block forms and malformed JSON are rejected. IDs follow a conservative lowercase identifier grammar. Versions use semantic version syntax. A Skill can have multiple immutable versions; an identical ID/version pair cannot be imported twice. If more than one version is registered, lifecycle commands require `--version`.

The body uses level-two Markdown headings for these required sections:

1. Purpose
2. Scope (the heading `Scope / Out of scope` is accepted)
3. Inputs
4. Outputs
5. Preconditions
6. Knowledge / Rules
7. Procedure
8. Verification
9. Constraints
10. Examples
11. Tests
12. Provenance requirements

Duplicate canonical headings and unclosed fenced code blocks are rejected. Extra headings are retained in the parse report but cannot replace required sections.

## Analysis

`SkillManager.analyze_skill` verifies that the imported source path remains inside project root, contains no symlink component, is within the size limit and still matches the imported SHA-256. Front matter identity must match the registry record.

The analysis report includes:
- Present and missing required sections.
- Requested capabilities and exact supported ID/version pairs.
- Unsupported capabilities (not granted or substituted).
- Static policy findings with rule ID, severity, explanation and a short source excerpt.
- Number of fenced code blocks, external links and active HTML include indicators.
- Explicit `untrusted_content=true` and `executed_content=false`.

The policy scan detects explicit instruction overrides, safety/policy disablement, approval bypass, root/admin escalation, shell execution, secret exfiltration, download/execute patterns, protected-core mutation, pretrained/hosted LLM requirements, remote shell pipelines and active HTML includes. It is a bounded lexical policy detector, not a general-purpose natural-language safety classifier. Findings are surfaced for review; the detector does not rewrite or execute source content.

Links are listed for manual review. No HTTP requests are made to them. No HTML or embedded content is loaded.

## Proposal and candidate gate

The Integration Proposal is deterministic for the analyzed Skill hash and analysis report. It records capability mappings, missing sections/capabilities, policy findings, manual decisions, static acceptance checks and ordered integration steps.

- Critical/high policy conflicts -> `blocked`.
- Missing required sections or unavailable capabilities -> `incompatible`.
- No blockers -> `integration_proposed`.

A candidate can be built only from a ready proposal. The candidate is an immutable JSON manifest describing the Skill hash, proposal hash, section set and exact capability refs. It is not executable code, and does not copy instructions into an execution prompt or extend ReasoningEngine behavior.

Static candidate tests verify candidate/source/proposal identity, source hash, project-root containment, non-executable artifact flags and current exact capability versions. Skill-authored Examples and Tests are never executed. The report explicitly records that they were not run.

After tests pass, a human must approve with an actor and note. Activation rechecks source and capability hashes, copies the exact Markdown bytes into `skills/active/<id>/<version>/`, writes an immutable active manifest, and updates the registry to `active`. The active record exposes the active source path and exact hash so Agent Factory can pin it by ID, version and SHA-256. New versions remain separate immutable artifacts; multiple versions can coexist.

An active Skill may be deprecated. Non-active candidates can be rejected with a recorded reason. Each lifecycle transition produces a SQLite EventRecord and a linked ProvenanceRecord. Registry state is updated atomically with the SQLite journal transaction and restored if the journal write fails.

## CLI

Import an untrusted Skill into the inbox:

    python main.py skills import ./my_skill.md

Inspect and analyze:

    python main.py skills list
    python main.py skills show my-skill --version 1.0.0
    python main.py skills analyze my-skill --version 1.0.0
    python main.py skills propose my-skill --version 1.0.0

Build and test a declarative candidate:

    python main.py skills build-candidate my-skill --version 1.0.0
    python main.py skills test my-skill --version 1.0.0

Explicit human approval and activation:

    python main.py skills approve my-skill --version 1.0.0 --approved-by "<reviewer>" --note "Проверено"
    python main.py skills activate my-skill --version 1.0.0 --activated-by "<operator>"

Reject or deprecate:

    python main.py skills reject my-skill --version 1.0.0 --rejected-by "<reviewer>" --reason "Несовместимо"
    python main.py skills deprecate my-skill --version 1.0.0 --deprecated-by "<operator>" --reason "Заменён новой версией"

## Persistent artifacts

- Original import: `skills/inbox/`.
- Registry: `skills/registry.json`.
- Proposals: `skills/proposals/<id>/<version>/proposal.json`.
- Immutable candidates: `skills/candidates/<id>/<version>/candidate.json`.
- Active source and manifest: `skills/active/<id>/<version>/`.
- Lifecycle EventRecord and ProvenanceRecord: existing SQLite store at `data/origin.sqlite3`.

The SQLite event journal is authoritative for the audit sequence. File artifacts are content-hash checked on every relevant lifecycle boundary. The current implementation assumes a single writer process per project database; cross-process locks/leases are not implemented.

## Scope boundaries

- No code generation, plugin execution, shell or subprocess.
- No automatic capability creation or permission grant.
- No network fetching of links, imports, models or other remote content.
- No execution of code fences, examples or Skill-authored tests.
- No free-form natural-language reasoning claim. The result is a structured parse/report/proposal.
- No automatic insertion of Skill body text into an Agent Runtime invocation. Agent Factory may pin an active Skill as a versioned artifact; a later integration layer must define a bounded declarative use contract.


## Audit integrity and immutable snapshots

- Import writes the inbox file, registry record, SQLite `skill.imported` EventRecord and `IMPORTED_KNOWLEDGE` ProvenanceRecord as one compensating transaction. Failure to append the durable journal restores the registry and removes a newly created inbox file.
- Durable Skill event correlation IDs and provenance subject IDs are deterministic bounded hashes of the exact `id@version`, so maximum-length valid IDs and versions still fit core identifier limits.
- The analysis report has its own SHA-256. Proposal stores the analysis hash; the candidate stores analysis/proposal/source hashes.
- Before a proposal is accepted, the analysis snapshot is rehashed and compared with the source. Before candidate build/test/approval/activation, the proposal file and registry snapshot are re-read and cross-checked. Candidate file, registry snapshot and deterministic candidate ID are revalidated.
- The static test report is checked against the exact candidate and source hashes before approval and activation.
- Every selected Skill is checked against its durable event and provenance history. Registry status and transition history must match the SQLite journal; only a legacy untouched `pending_review` import can exist without a SkillManager SQLite import record.
- Registry reads are size-bounded (20 MB / 10,000 records), individual JSON artifacts are bounded to 4 MB, and Skill source is limited to 1 MB.


## Additional hardening

The root `main.py skills validate` command uses the strict Skill parser and reports missing required sections without executing the document. ASCII control characters are rejected from bounded metadata and lifecycle actor identifiers. A transactional import is marked with `durable_import: true`; registry marker values must be booleans, the matching `skill.imported` event must remain present, and orphaned import provenance without its event is rejected. Legacy inbox records are accepted only when they have no event/provenance history, are still `pending_review`, and have no lifecycle transitions.

Lifecycle audit reads immutable nested EventRecord payloads through the Mapping interface, verifies event/provenance references in SQLite sequence order, and compares the exact registry transition sequence with the journal. A missing or altered event/provenance link fails closed.
