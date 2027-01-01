import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from origin.core.models import OperationStatus, VerificationStatus
from origin.math.deduction import (
    Atom,
    DeductionLimitError,
    DeductionLimits,
    DeductionSyntaxError,
    Rule,
    deduce,
    fact_identifier,
)
from origin.math.deduction_audit import (
    AuditedDeduction,
    DeductionAuditError,
    deduce_audited,
    verify_deduction_result,
)
from origin.math.deduction_benchmark import (
    DeductionBenchmarkFormatError,
    load_manifest,
    run_suite,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPOSITORY_ROOT / "benchmarks" / "deduction-v0" / "manifest.json"


class AtomAndRuleContractTests(unittest.TestCase):
    def test_atom_has_canonical_representation(self):
        atom = Atom("parent", ("alice", "bob"))
        self.assertEqual(atom.canonical(), '["parent",["alice","bob"]]')
        self.assertEqual(atom.to_dict(), {"predicate": "parent", "arguments": ["alice", "bob"]})
        self.assertTrue(atom.is_ground)

    def test_atom_tracks_variables(self):
        atom = Atom("parent", ("?person", "alice", "?child"))
        self.assertEqual(atom.variables, frozenset({"?person", "?child"}))
        self.assertFalse(atom.is_ground)

    def test_atom_substitution_is_explicit(self):
        atom = Atom("parent", ("?x", "?y"))
        self.assertEqual(
            atom.substitute({"?x": "alice", "?y": "bob"}),
            Atom("parent", ("alice", "bob")),
        )

    def test_atom_rejects_invalid_predicates_and_terms(self):
        for atom in (
            ("bad predicate", ()),
            ("parent", ("alice bob",)),
            ("parent", ("?x!",)),
            ("привет", ()),
            ("a" * 65, ()),
        ):
            with self.subTest(atom=atom):
                with self.assertRaises(DeductionSyntaxError):
                    Atom(*atom)

    def test_rule_requires_nonempty_premises(self):
        with self.assertRaises(DeductionSyntaxError):
            Rule("r_empty", (), Atom("always"))

    def test_rule_head_variables_must_appear_in_premises(self):
        with self.assertRaises(DeductionSyntaxError):
            Rule("r_unbound", (Atom("seed", ("?x",)),), Atom("bad", ("?y",)))

    def test_rule_accepts_range_restricted_head_constants(self):
        rule = Rule(
            "r_constant",
            (Atom("parent", ("?x", "bob")),),
            Atom("knows_bob", ("?x",)),
        )
        self.assertEqual(rule.conclusion, Atom("knows_bob", ("?x",)))

    def test_fact_identifier_is_stable_and_requires_ground_atom(self):
        atom = Atom("seed", ("a",))
        self.assertEqual(fact_identifier(atom), fact_identifier(atom))
        with self.assertRaises(ValueError):
            fact_identifier(Atom("seed", ("?x",)))


class ForwardChainingTests(unittest.TestCase):
    def test_applies_single_premise_rule(self):
        result = deduce(
            [Atom("human", ("alice",))],
            [Rule("r_mortal", (Atom("human", ("?person",)),), Atom("mortal", ("?person",)))],
        )
        self.assertTrue(result.contains(Atom("mortal", ("alice",))))
        self.assertEqual(result.metrics.derivation_count, 1)
        self.assertEqual(result.metrics.final_fact_count, 2)

    def test_applies_multi_premise_join_with_shared_variables(self):
        result = deduce(
            [Atom("employee", ("alice",)), Atom("located", ("alice", "office"))],
            [
                Rule(
                    "r_eligible",
                    (Atom("employee", ("?x",)), Atom("located", ("?x", "office"))),
                    Atom("eligible", ("?x",)),
                )
            ],
        )
        self.assertTrue(result.contains(Atom("eligible", ("alice",))))
        self.assertEqual(result.metrics.derivation_count, 1)

    def test_preserves_bindings_and_premise_ids_in_trace(self):
        result = deduce(
            [Atom("employee", ("alice",)), Atom("located", ("alice", "office"))],
            [
                Rule(
                    "r_eligible",
                    (Atom("employee", ("?x",)), Atom("located", ("?x", "office"))),
                    Atom("eligible", ("?x",)),
                )
            ],
        )
        step = result.derivations[0]
        self.assertEqual(dict(step.bindings), {"?x": "alice"})
        self.assertEqual(len(step.premise_fact_ids), 2)
        self.assertEqual(step.conclusion_fact_id, fact_identifier(Atom("eligible", ("alice",))))

    def test_match_trace_records_real_matches_and_mismatch_reasons(self):
        result = deduce(
            [
                Atom("parent", ("alice", "bob")),
                Atom("parent", ("carol", "dana")),
                Atom("likes", ("alice",)),
            ],
            [
                Rule(
                    "r_eligible",
                    (Atom("parent", ("?x", "bob")), Atom("likes", ("?x",))),
                    Atom("eligible", ("?x",)),
                )
            ],
        )
        reasons = {item.reason for item in result.rule_match_trace}
        self.assertIn("matched", reasons)
        self.assertIn("predicate_mismatch", reasons)
        self.assertIn("constant_mismatch", reasons)
        self.assertTrue(any(item.matched for item in result.rule_match_trace))
        self.assertTrue(any(not item.matched for item in result.rule_match_trace))
        report = verify_deduction_result(result)
        self.assertTrue(report["passed"])
        self.assertTrue(report["trace_valid"])

    def test_match_trace_verifier_rejects_forged_decision(self):
        result = deduce(
            [Atom("seed", ("a",))],
            [Rule("r_seed", (Atom("wanted", ("?x",)),), Atom("found", ("?x",)))],
        )
        self.assertEqual(result.rule_match_trace[0].reason, "predicate_mismatch")
        forged_first = replace(result.rule_match_trace[0], reason="matched", matched=True)
        forged = replace(result, rule_match_trace=(forged_first,) + result.rule_match_trace[1:])
        report = verify_deduction_result(forged)
        self.assertFalse(report["passed"])
        self.assertFalse(report["trace_valid"])

    def test_match_trace_is_bounded_and_reports_omitted_attempts(self):
        facts = [Atom("seed", (f"value_{index:03d}",)) for index in range(150)]
        result = deduce(
            facts,
            [Rule("r_no_match", (Atom("wanted", ("?x",)),), Atom("found", ("?x",)))],
        )
        self.assertEqual(len(result.rule_match_trace), 128)
        self.assertEqual(result.rule_match_trace_total_count, 150)
        self.assertEqual(result.rule_match_trace_omitted_count, 22)
        report = verify_deduction_result(result)
        self.assertTrue(report["passed"])
        self.assertTrue(report["trace_valid"])

    def test_same_fact_may_satisfy_multiple_rule_premises(self):
        result = deduce(
            [Atom("parent", ("alice", "bob"))],
            [
                Rule(
                    "r_shared_parent",
                    (Atom("parent", ("?x", "?z")), Atom("parent", ("?y", "?z"))),
                    Atom("sibling", ("?x", "?y")),
                )
            ],
        )
        self.assertTrue(result.contains(Atom("sibling", ("alice", "alice"))))
        self.assertEqual(result.metrics.derivation_count, 1)

    def test_repeated_variable_must_match_same_term(self):
        result = deduce(
            [Atom("pair", ("alice", "bob"))],
            [
                Rule(
                    "r_diagonal",
                    (Atom("pair", ("?x", "?x")),),
                    Atom("diagonal", ("?x",)),
                )
            ],
        )
        self.assertFalse(result.contains(Atom("diagonal", ("alice",))))

    def test_uses_constants_in_rule_premises(self):
        result = deduce(
            [Atom("parent", ("alice", "bob"))],
            [
                Rule(
                    "r_specific",
                    (Atom("parent", ("alice", "bob")),),
                    Atom("knows_bob", ("alice",)),
                )
            ],
        )
        self.assertTrue(result.contains(Atom("knows_bob", ("alice",))))

    def test_computes_transitive_closure_in_multiple_rounds(self):
        result = deduce(
            [
                Atom("parent", ("alice", "bob")),
                Atom("parent", ("bob", "carol")),
                Atom("parent", ("carol", "dana")),
            ],
            [
                Rule(
                    "r_direct",
                    (Atom("parent", ("?x", "?y")),),
                    Atom("ancestor", ("?x", "?y")),
                ),
                Rule(
                    "r_transitive",
                    (Atom("ancestor", ("?x", "?y")), Atom("parent", ("?y", "?z"))),
                    Atom("ancestor", ("?x", "?z")),
                ),
            ],
        )
        self.assertTrue(result.contains(Atom("ancestor", ("alice", "dana"))))
        self.assertEqual(result.metrics.derivation_count, 6)
        self.assertEqual(result.metrics.final_fact_count, 9)
        self.assertGreaterEqual(result.metrics.rounds, 3)

    def test_derivation_order_is_deterministic(self):
        facts = [Atom("seed", ("b",)), Atom("seed", ("a",))]
        rules = [
            Rule("r_b", (Atom("seed", ("?x",)),), Atom("second", ("?x",))),
            Rule("r_a", (Atom("seed", ("?x",)),), Atom("first", ("?x",))),
        ]
        forward = deduce(facts, rules)
        reverse = deduce(list(reversed(facts)), list(reversed(rules)))
        self.assertEqual(forward, reverse)
        self.assertEqual(
            [step.rule_id for step in forward.derivations],
            ["r_a", "r_a", "r_b", "r_b"],
        )

    def test_duplicate_conclusion_is_derived_once(self):
        result = deduce(
            [Atom("p", ("a",)), Atom("q", ("a",))],
            [
                Rule("r_second", (Atom("q", ("?x",)),), Atom("common", ("?x",))),
                Rule("r_first", (Atom("p", ("?x",)),), Atom("common", ("?x",))),
            ],
        )
        self.assertEqual(result.metrics.derivation_count, 1)
        self.assertEqual(result.derivations[0].rule_id, "r_first")

    def test_cycles_terminate_by_set_semantics(self):
        result = deduce(
            [Atom("p", ("a",))],
            [
                Rule("r_p_to_q", (Atom("p", ("?x",)),), Atom("q", ("?x",))),
                Rule("r_q_to_p", (Atom("q", ("?x",)),), Atom("p", ("?x",))),
            ],
        )
        self.assertEqual(result.metrics.final_fact_count, 2)
        self.assertEqual(result.metrics.derivation_count, 1)
        self.assertTrue(result.contains(Atom("q", ("a",))))

    def test_rules_and_input_facts_are_canonicalised(self):
        first = deduce(
            [Atom("seed", ("b",)), Atom("seed", ("a",))],
            [Rule("r_b", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))],
        )
        second = deduce(
            [Atom("seed", ("a",)), Atom("seed", ("b",))],
            [Rule("r_b", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))],
        )
        self.assertEqual(first, second)
        self.assertEqual(
            [item.atom for item in first.facts[:2]],
            [Atom("seed", ("a",)), Atom("seed", ("b",))],
        )

    def test_detects_inconsistent_predicate_arity(self):
        with self.assertRaises(DeductionSyntaxError):
            deduce(
                [Atom("edge", ("a", "b"))],
                [Rule("r_bad", (Atom("edge", ("?x",)),), Atom("reachable", ("?x",)))],
            )

    def test_rejects_duplicate_initial_facts(self):
        with self.assertRaises(DeductionSyntaxError):
            deduce([Atom("seed", ("a",)), Atom("seed", ("a",))], [])

    def test_rejects_variable_in_input_fact(self):
        with self.assertRaises(DeductionSyntaxError):
            deduce([Atom("seed", ("?x",))], [])

    def test_rejects_duplicate_rule_identifiers(self):
        rule = Rule("r_same", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))
        other = Rule("r_same", (Atom("seed", ("?x",)),), Atom("q", ("?x",)))
        with self.assertRaises(DeductionSyntaxError):
            deduce([Atom("seed", ("a",))], [rule, other])

    def test_limits_initial_facts_and_rule_count(self):
        with self.assertRaises(DeductionLimitError):
            deduce([Atom("p", ("a",)), Atom("p", ("b",))], [], limits=DeductionLimits(max_facts=1))
        with self.assertRaises(DeductionLimitError):
            deduce(
                [Atom("p", ("a",))],
                [
                    Rule("r1", (Atom("p", ("?x",)),), Atom("q", ("?x",))),
                    Rule("r2", (Atom("p", ("?x",)),), Atom("r", ("?x",))),
                ],
                limits=DeductionLimits(max_rules=1),
            )

    def test_limits_rule_premise_count(self):
        rule = Rule(
            "r_join",
            (Atom("p", ("?x",)), Atom("q", ("?x",))),
            Atom("joined", ("?x",)),
        )
        with self.assertRaises(DeductionLimitError):
            deduce(
                [Atom("p", ("a",)), Atom("q", ("a",))],
                [rule],
                limits=DeductionLimits(max_rule_premises=1),
            )

    def test_limits_rounds(self):
        facts = [Atom("seed", ("a",))]
        rules = [
            Rule("r1", (Atom("seed", ("?x",)),), Atom("p", ("?x",))),
            Rule("r2", (Atom("p", ("?x",)),), Atom("q", ("?x",))),
        ]
        with self.assertRaises(DeductionLimitError):
            deduce(facts, rules, limits=DeductionLimits(max_rounds=1))

    def test_limits_rule_match_attempts(self):
        facts = [Atom("seed", ("a",)), Atom("seed", ("b",))]
        rules = [Rule("r_seed_p", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))]
        with self.assertRaises(DeductionLimitError):
            deduce(facts, rules, limits=DeductionLimits(max_rule_matches=1))

    def test_limits_rule_applications(self):
        facts = [Atom("seed", ("a",)), Atom("seed", ("b",))]
        rules = [Rule("r_seed_p", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))]
        with self.assertRaises(DeductionLimitError):
            deduce(facts, rules, limits=DeductionLimits(max_rule_applications=1))

    def test_limits_final_facts_and_derivations(self):
        facts = [Atom("seed", ("a",)), Atom("seed", ("b",))]
        rules = [Rule("r_seed_p", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))]
        with self.assertRaises(DeductionLimitError):
            deduce(facts, rules, limits=DeductionLimits(max_facts=3))
        with self.assertRaises(DeductionLimitError):
            deduce(facts, rules, limits=DeductionLimits(max_derivations=1))

    def test_limits_atom_arity(self):
        with self.assertRaises(DeductionLimitError):
            deduce(
                [Atom("wide", tuple(f"v{index}" for index in range(17)))],
                [],
            )

    def test_limits_total_program_terms(self):
        with self.assertRaises(DeductionLimitError):
            deduce(
                [Atom("edge", ("a", "b")), Atom("edge", ("c", "d"))],
                [],
                limits=DeductionLimits(max_total_terms=3),
            )

    def test_metrics_include_program_size(self):
        result = deduce(
            [Atom("seed", ("a",))],
            [Rule("r_seed_p", (Atom("seed", ("?x",)),), Atom("p", ("?x",)))],
        )
        self.assertEqual(result.metrics.program_atom_count, 3)
        self.assertEqual(result.metrics.program_term_count, 3)
        self.assertEqual(result.metrics.max_atom_arity, 1)

    def test_limits_must_be_positive_integers(self):
        with self.assertRaises(ValueError):
            DeductionLimits(max_rounds=0)
        with self.assertRaises(ValueError):
            DeductionLimits(max_facts=True)


class DeductionVerificationTests(unittest.TestCase):
    def _sample(self):
        return deduce(
            [Atom("parent", ("alice", "bob")), Atom("parent", ("bob", "carol"))],
            [
                Rule(
                    "r_direct",
                    (Atom("parent", ("?x", "?y")),),
                    Atom("ancestor", ("?x", "?y")),
                ),
                Rule(
                    "r_transitive",
                    (Atom("ancestor", ("?x", "?y")), Atom("parent", ("?y", "?z"))),
                    Atom("ancestor", ("?x", "?z")),
                ),
            ],
        )

    def test_independent_verifier_checks_every_step_and_closure(self):
        result = self._sample()
        report = verify_deduction_result(result)
        self.assertTrue(report["passed"])
        self.assertTrue(report["closure_complete"])
        self.assertEqual(report["verified_rule_steps"], result.metrics.derivation_count)

    def test_verifier_rejects_forged_variable_bindings(self):
        result = self._sample()
        first = result.derivations[0]
        forged = replace(first, bindings=(("?x", "mallory"), ("?y", "bob")))
        invalid = replace(result, derivations=(forged,) + result.derivations[1:])
        with self.assertRaises(DeductionAuditError):
            verify_deduction_result(invalid)

    def test_verifier_rejects_facts_without_derivation(self):
        result = self._sample()
        invalid = replace(result, derivations=())
        with self.assertRaises(DeductionAuditError):
            verify_deduction_result(invalid)

    def test_audited_deduction_returns_linked_records(self):
        bundle = deduce_audited(
            [Atom("human", ("alice",))],
            [Rule("r_mortal", (Atom("human", ("?x",)),), Atom("mortal", ("?x",)))],
            task_id="deduction-task-1",
            correlation_id="deduction-correlation-1",
        )
        self.assertIsInstance(bundle, AuditedDeduction)
        self.assertEqual(bundle.operation.status, OperationStatus.SUCCEEDED)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertTrue(bundle.verification.independent)
        self.assertTrue(bundle.verification.details["oracle"]["passed"])
        self.assertEqual(bundle.operation.verification_ids, (bundle.verification.verification_id,))
        self.assertEqual(bundle.operation.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.operation.event_ids, (bundle.event.event_id,))
        self.assertEqual(bundle.event.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.event.task_id, "deduction-task-1")
        self.assertEqual(bundle.event.correlation_id, "deduction-correlation-1")

    def test_audited_deduction_requires_task_id(self):
        with self.assertRaises(ValueError):
            deduce_audited([], [], task_id=" ")


class DeductionBenchmarkTests(unittest.TestCase):
    def test_fixed_manifest_passes(self):
        report = run_suite(load_manifest(MANIFEST))
        failures = [
            {
                "case_id": item.case_id,
                "expected": item.expected,
                "actual": item.actual,
                "oracle": item.oracle,
                "error": item.error,
            }
            for item in report.results
            if not item.passed
        ]
        self.assertTrue(report.success, json.dumps(failures, ensure_ascii=False))
        self.assertEqual(report.total, 33)
        self.assertEqual(report.passed, 33)
        self.assertEqual(report.deterministic, 33)

    def test_rejects_unsupported_format_version(self):
        manifest = load_manifest(MANIFEST)
        manifest["format_version"] = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(DeductionBenchmarkFormatError):
                load_manifest(path)

    def test_rejects_duplicate_case_ids(self):
        manifest = load_manifest(MANIFEST)
        manifest["cases"][1]["case_id"] = manifest["cases"][0]["case_id"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(DeductionBenchmarkFormatError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
