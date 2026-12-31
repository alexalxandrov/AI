import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from origin.core.models import OperationStatus, VerificationStatus
from origin.math.logic import (
    FormulaClassification,
    LogicLimitError,
    LogicLimits,
    LogicSyntaxError,
    parse_formula,
    solve_propositional_logic,
)
from origin.math.logic_audit import (
    AuditedLogicResult,
    LogicAuditError,
    solve_logic_audited,
    verify_logic_result,
)
from origin.math.logic_benchmark import (
    LogicBenchmarkFormatError,
    load_manifest,
    run_suite,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = (
    REPOSITORY_ROOT
    / "benchmarks"
    / "propositional-logic-v0"
    / "manifest.json"
)


class PropositionalLogicParsingTests(unittest.TestCase):
    def test_parses_variables_and_records_source_hash(self):
        parsed = parse_formula("Z & A")
        self.assertEqual(parsed.variables, ("A", "Z"))
        self.assertEqual(len(parsed.source_sha256), 64)
        self.assertEqual(parsed.token_count, 4)

    def test_parses_every_operator(self):
        parsed = parse_formula("!A & B ^ C | D -> E <-> F")
        self.assertEqual(parsed.variables, ("A", "B", "C", "D", "E", "F"))
        self.assertGreaterEqual(parsed.node_count, 11)

    def test_uses_declared_operator_precedence(self):
        result = solve_propositional_logic("A ^ B | C")
        self.assertEqual(result.satisfying_count, 6)

    def test_implication_is_right_associative(self):
        result = solve_propositional_logic("A -> B -> C")
        row = next(
            item for item in result.rows
            if dict(item.assignment) == {"A": True, "B": True, "C": False}
        )
        self.assertFalse(row.value)
        self.assertEqual(result.satisfying_count, 7)

    def test_variables_are_case_sensitive(self):
        parsed = parse_formula("A & a")
        self.assertEqual(parsed.variables, ("A", "a"))
        self.assertEqual(len(parsed.variables), 2)

    def test_accepts_multi_character_identifiers(self):
        parsed = parse_formula("fact_1 -> otherFact")
        self.assertEqual(parsed.variables, ("fact_1", "otherFact"))

    def test_rejects_empty_formula(self):
        with self.assertRaises(LogicSyntaxError):
            parse_formula("")

    def test_rejects_missing_operand(self):
        for formula in ("A &", "-> A", "A <->", "!"):
            with self.subTest(formula=formula):
                with self.assertRaises(LogicSyntaxError):
                    parse_formula(formula)

    def test_rejects_mismatched_parentheses(self):
        for formula in ("(A & B", "A & B)", "((A)", "()"):
            with self.subTest(formula=formula):
                with self.assertRaises(LogicSyntaxError):
                    parse_formula(formula)

    def test_rejects_unsupported_operators_and_characters(self):
        for formula in ("A && B", "A + B", "A * B", "~A", "1", "A B"):
            with self.subTest(formula=formula):
                with self.assertRaises(LogicSyntaxError):
                    parse_formula(formula)

    def test_rejects_non_ascii_identifiers(self):
        with self.assertRaises(LogicSyntaxError):
            parse_formula("переменная & A")


class PropositionalLogicSolverTests(unittest.TestCase):
    def test_truth_table_enumerates_false_then_true(self):
        result = solve_propositional_logic("A & B")
        self.assertEqual(
            [dict(row.assignment) for row in result.rows],
            [
                {"A": False, "B": False},
                {"A": False, "B": True},
                {"A": True, "B": False},
                {"A": True, "B": True},
            ],
        )
        self.assertEqual([row.value for row in result.rows], [False, False, False, True])

    def test_classifies_satisfiable_formula(self):
        result = solve_propositional_logic("A | B")
        self.assertIs(result.classification, FormulaClassification.SAT)
        self.assertEqual(result.satisfying_count, 3)
        self.assertFalse(result.is_tautology)
        self.assertFalse(result.is_contradiction)

    def test_classifies_unsatisfiable_formula(self):
        result = solve_propositional_logic("A & !A")
        self.assertIs(result.classification, FormulaClassification.UNSAT)
        self.assertEqual(result.satisfying_count, 0)
        self.assertFalse(result.is_tautology)
        self.assertTrue(result.is_contradiction)

    def test_identifies_tautology(self):
        result = solve_propositional_logic("(A -> B) <-> (!B -> !A)")
        self.assertIs(result.classification, FormulaClassification.SAT)
        self.assertTrue(result.is_tautology)
        self.assertEqual(result.satisfying_count, 4)

    def test_identifies_biconditional(self):
        result = solve_propositional_logic("A <-> B")
        self.assertEqual(result.satisfying_count, 2)
        self.assertFalse(result.is_tautology)

    def test_double_negation(self):
        result = solve_propositional_logic("!!A")
        self.assertEqual(
            [row.value for row in result.rows],
            [False, True],
        )

    def test_metrics_are_deterministic(self):
        first = solve_propositional_logic("(A | B) & !C")
        second = solve_propositional_logic("(A | B) & !C")
        self.assertEqual(first.metrics, second.metrics)
        self.assertEqual(first.to_dict(), second.to_dict())

    def test_result_serialisation_contains_complete_truth_table(self):
        result = solve_propositional_logic("A")
        record = result.to_dict()
        self.assertEqual(record["classification"], "SAT")
        self.assertEqual(len(record["truth_table"]), 2)
        self.assertEqual(len(record["satisfying_assignments"]), 1)

    def test_resource_limit_source_length(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic("A & B", limits=LogicLimits(max_source_chars=3))

    def test_resource_limit_tokens(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic("A & B", limits=LogicLimits(max_tokens=3))

    def test_resource_limit_parenthesis_nesting(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic(
                "(((A)))", limits=LogicLimits(max_nesting=2)
            )

    def test_resource_limit_ast_nodes(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic("A & B", limits=LogicLimits(max_ast_nodes=2))

    def test_resource_limit_ast_depth(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic("!!!A", limits=LogicLimits(max_ast_depth=2))

    def test_resource_limit_right_associative_implication_depth(self):
        chain = " -> ".join(["A"] * 40)
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic(
                chain, limits=LogicLimits(max_ast_depth=20)
            )

    def test_resource_limit_variable_count(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic("A & B", limits=LogicLimits(max_variables=1))

    def test_resource_limit_truth_table_rows(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic(
                "A | B", limits=LogicLimits(max_truth_table_rows=2)
            )

    def test_resource_limit_node_evaluations(self):
        with self.assertRaises(LogicLimitError):
            solve_propositional_logic(
                "A & B", limits=LogicLimits(max_node_evaluations=3)
            )

    def test_rejects_invalid_limit_values(self):
        with self.assertRaises(ValueError):
            LogicLimits(max_variables=0)
        with self.assertRaises(ValueError):
            LogicLimits(max_tokens=True)


class PropositionalLogicAuditTests(unittest.TestCase):
    def test_independent_oracle_verifies_complete_truth_table(self):
        result = solve_propositional_logic("(A -> B) & A")
        oracle = verify_logic_result(result)
        self.assertTrue(oracle["passed"])
        self.assertEqual(oracle["oracle_classification"], "SAT")
        self.assertEqual(oracle["oracle_satisfying_assignments"], 1)

    def test_oracle_detects_modified_truth_table(self):
        result = solve_propositional_logic("A")
        altered_rows = (replace(result.rows[0], value=True),) + result.rows[1:]
        altered = replace(result, rows=altered_rows)
        oracle = verify_logic_result(altered)
        self.assertFalse(oracle["passed"])
        self.assertFalse(oracle["rows_match"])

    def test_audited_result_has_linked_records(self):
        bundle = solve_logic_audited(
            "(A -> B) & A",
            task_id="logic-task-1",
            correlation_id="logic-correlation-1",
        )
        self.assertIsInstance(bundle, AuditedLogicResult)
        self.assertEqual(bundle.result.satisfying_count, 1)
        self.assertEqual(bundle.operation.status, OperationStatus.SUCCEEDED)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertTrue(bundle.verification.independent)
        self.assertTrue(bundle.verification.details["oracle"]["passed"])
        self.assertEqual(
            bundle.operation.verification_ids,
            (bundle.verification.verification_id,),
        )
        self.assertEqual(
            bundle.operation.provenance_ids,
            (bundle.provenance.provenance_id,),
        )
        self.assertEqual(bundle.operation.event_ids, (bundle.event.event_id,))
        self.assertEqual(bundle.event.provenance_ids, (bundle.provenance.provenance_id,))
        self.assertEqual(bundle.event.task_id, "logic-task-1")
        self.assertEqual(bundle.event.correlation_id, "logic-correlation-1")

    def test_audited_unsat_result_is_verified(self):
        bundle = solve_logic_audited("A & !A", task_id="logic-unsat")
        self.assertIs(bundle.result.classification, FormulaClassification.UNSAT)
        self.assertEqual(bundle.verification.status, VerificationStatus.PASSED)
        self.assertEqual(
            bundle.verification.details["oracle"]["oracle_satisfying_assignments"],
            0,
        )

    def test_task_id_is_required(self):
        with self.assertRaises(ValueError):
            solve_logic_audited("A", task_id=" ")


class PropositionalLogicBenchmarkTests(unittest.TestCase):
    def test_versioned_manifest_passes(self):
        report = run_suite(load_manifest(MANIFEST))
        self.assertTrue(report.success)
        self.assertEqual(report.total, 28)
        self.assertEqual(report.passed, 28)
        self.assertEqual(report.deterministic, 28)

    def test_rejects_unsupported_format_version(self):
        manifest = load_manifest(MANIFEST)
        manifest["format_version"] = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(LogicBenchmarkFormatError):
                load_manifest(path)

    def test_rejects_duplicate_case_ids(self):
        manifest = load_manifest(MANIFEST)
        manifest["cases"][1]["case_id"] = manifest["cases"][0]["case_id"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(LogicBenchmarkFormatError):
                load_manifest(path)

    def test_rejects_unknown_limit(self):
        manifest = load_manifest(MANIFEST)
        manifest["resource_limits"]["max_unbounded"] = 1
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(LogicBenchmarkFormatError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
