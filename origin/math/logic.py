"""Bounded propositional-logic parser and exhaustive truth-table solver.

Grammar (highest to lowest precedence):
    formula      := equivalence
    equivalence  := implication ("<->" implication)*
    implication  := disjunction ["->" implication]
    disjunction  := exclusive ("|" exclusive)*
    exclusive    := conjunction ("^" conjunction)*
    conjunction  := unary ("&" unary)*
    unary        := "!"* primary
    primary      := IDENTIFIER | "(" formula ")"

Operators are NOT (!), AND (&), XOR (^), OR (|), IMPLIES (->), and
BICONDITIONAL (<->). There are no constants, Python expressions, function
calls, implicit operators, or evaluation of arbitrary source code.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from itertools import product
from typing import TypeAlias


class LogicError(ValueError):
    """Base class for propositional-logic parser and solver errors."""


class LogicSyntaxError(LogicError):
    """Raised when a formula is outside the declared grammar."""


class LogicLimitError(LogicError):
    """Raised when a deterministic parser or truth-table limit is exceeded."""


class FormulaClassification(str, Enum):
    SAT = "SAT"
    UNSAT = "UNSAT"


@dataclass(frozen=True, slots=True)
class LogicLimits:
    max_source_chars: int = 4096
    max_tokens: int = 2048
    max_nesting: int = 128
    max_ast_nodes: int = 2048
    max_ast_depth: int = 256
    max_variables: int = 12
    max_truth_table_rows: int = 4096
    max_node_evaluations: int = 262144

    def __post_init__(self) -> None:
        for name in (
            "max_source_chars",
            "max_tokens",
            "max_nesting",
            "max_ast_nodes",
            "max_ast_depth",
            "max_variables",
            "max_truth_table_rows",
            "max_node_evaluations",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    lexeme: str
    offset: int


@dataclass(frozen=True, slots=True)
class VariableNode:
    name: str
    depth: int = field(default=1, init=False)


@dataclass(frozen=True, slots=True)
class NotNode:
    operand: FormulaNode
    depth: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "depth", self.operand.depth + 1)


@dataclass(frozen=True, slots=True)
class BinaryNode:
    operator: str
    left: FormulaNode
    right: FormulaNode
    depth: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "depth", max(self.left.depth, self.right.depth) + 1)


FormulaNode: TypeAlias = VariableNode | NotNode | BinaryNode


@dataclass(frozen=True, slots=True)
class ParsedFormula:
    source: str
    root: FormulaNode
    variables: tuple[str, ...]
    token_count: int
    node_count: int
    max_depth: int
    source_sha256: str


@dataclass(frozen=True, slots=True)
class TruthTableRow:
    assignment: tuple[tuple[str, bool], ...]
    value: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "assignment": {name: value for name, value in self.assignment},
            "value": self.value,
        }


@dataclass(frozen=True, slots=True)
class LogicMetrics:
    token_count: int
    ast_node_count: int
    ast_depth: int
    variable_count: int
    truth_table_rows: int
    node_evaluations: int

    def to_dict(self) -> dict[str, int]:
        return {
            "token_count": self.token_count,
            "ast_node_count": self.ast_node_count,
            "ast_depth": self.ast_depth,
            "variable_count": self.variable_count,
            "truth_table_rows": self.truth_table_rows,
            "node_evaluations": self.node_evaluations,
        }


@dataclass(frozen=True, slots=True)
class LogicResult:
    parsed: ParsedFormula
    classification: FormulaClassification
    rows: tuple[TruthTableRow, ...]
    metrics: LogicMetrics

    @property
    def satisfying_assignments(self) -> tuple[TruthTableRow, ...]:
        return tuple(row for row in self.rows if row.value)

    @property
    def satisfying_count(self) -> int:
        return sum(1 for row in self.rows if row.value)

    @property
    def is_tautology(self) -> bool:
        return bool(self.rows) and self.satisfying_count == len(self.rows)

    @property
    def is_contradiction(self) -> bool:
        return self.satisfying_count == 0

    def to_dict(self) -> dict[str, object]:
        return {
            "formula": self.parsed.source,
            "source_sha256": self.parsed.source_sha256,
            "variables": list(self.parsed.variables),
            "classification": self.classification.value,
            "tautology": self.is_tautology,
            "contradiction": self.is_contradiction,
            "satisfying_assignment_count": self.satisfying_count,
            "satisfying_assignments": [
                {name: value for name, value in row.assignment}
                for row in self.satisfying_assignments
            ],
            "truth_table": [row.to_dict() for row in self.rows],
            "metrics": self.metrics.to_dict(),
        }


def _tokenize(source: str, limits: LogicLimits) -> tuple[Token, ...]:
    if len(source) > limits.max_source_chars:
        raise LogicLimitError(
            f"source length {len(source)} exceeds limit {limits.max_source_chars}."
        )

    tokens: list[Token] = []

    def append(kind: str, lexeme: str, offset: int) -> None:
        if len(tokens) >= limits.max_tokens:
            raise LogicLimitError(f"token count exceeds limit {limits.max_tokens}.")
        tokens.append(Token(kind, lexeme, offset))

    index = 0
    while index < len(source):
        char = source[index]
        if char.isspace():
            index += 1
            continue

        if source.startswith("<->", index):
            append("IFF", "<->", index)
            index += 3
            continue
        if source.startswith("->", index):
            append("IMPLIES", "->", index)
            index += 2
            continue

        simple = {
            "!": "NOT",
            "&": "AND",
            "^": "XOR",
            "|": "OR",
            "(": "LPAREN",
            ")": "RPAREN",
        }
        if char in simple:
            append(simple[char], char, index)
            index += 1
            continue

        if char.isascii() and char.isalpha():
            start = index
            index += 1
            while index < len(source):
                candidate = source[index]
                if candidate.isascii() and (
                    candidate.isalpha() or candidate.isdigit() or candidate == "_"
                ):
                    index += 1
                    continue
                break
            append("IDENTIFIER", source[start:index], start)
            continue

        raise LogicSyntaxError(
            f"unsupported character {char!r} at offset {index}."
        )

    append("EOF", "", len(source))
    return tuple(tokens)


class _Parser:
    def __init__(self, tokens: tuple[Token, ...], limits: LogicLimits) -> None:
        self.tokens = tokens
        self.limits = limits
        self.index = 0
        self.nesting = 0
        self.node_count = 0
        self.implication_depth = 0
        self.variables: set[str] = set()

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def _advance(self) -> Token:
        token = self.current
        if token.kind != "EOF":
            self.index += 1
        return token

    def _new_node(self, node: FormulaNode) -> FormulaNode:
        self.node_count += 1
        if self.node_count > self.limits.max_ast_nodes:
            raise LogicLimitError(
                f"AST node count exceeds limit {self.limits.max_ast_nodes}."
            )
        if node.depth > self.limits.max_ast_depth:
            raise LogicLimitError(
                f"AST depth {node.depth} exceeds limit {self.limits.max_ast_depth}."
            )
        return node

    def parse(self) -> FormulaNode:
        if self.current.kind == "EOF":
            raise LogicSyntaxError("formula is empty.")
        root = self._equivalence()
        if self.current.kind != "EOF":
            raise LogicSyntaxError(
                f"unexpected token {self.current.lexeme!r} at offset {self.current.offset}."
            )
        if len(self.variables) > self.limits.max_variables:
            raise LogicLimitError(
                f"variable count {len(self.variables)} exceeds limit "
                f"{self.limits.max_variables}."
            )
        return root

    def _equivalence(self) -> FormulaNode:
        node = self._implication()
        while self.current.kind == "IFF":
            operator = self._advance().lexeme
            node = self._new_node(BinaryNode(operator, node, self._implication()))
        return node

    def _implication(self) -> FormulaNode:
        self.implication_depth += 1
        if self.implication_depth > self.limits.max_ast_depth:
            self.implication_depth -= 1
            raise LogicLimitError(
                f"implication nesting exceeds limit {self.limits.max_ast_depth}."
            )
        try:
            node = self._disjunction()
            if self.current.kind == "IMPLIES":
                operator = self._advance().lexeme
                node = self._new_node(BinaryNode(operator, node, self._implication()))
            return node
        finally:
            self.implication_depth -= 1

    def _disjunction(self) -> FormulaNode:
        node = self._exclusive()
        while self.current.kind == "OR":
            operator = self._advance().lexeme
            node = self._new_node(BinaryNode(operator, node, self._exclusive()))
        return node

    def _exclusive(self) -> FormulaNode:
        node = self._conjunction()
        while self.current.kind == "XOR":
            operator = self._advance().lexeme
            node = self._new_node(BinaryNode(operator, node, self._conjunction()))
        return node

    def _conjunction(self) -> FormulaNode:
        node = self._unary()
        while self.current.kind == "AND":
            operator = self._advance().lexeme
            node = self._new_node(BinaryNode(operator, node, self._unary()))
        return node

    def _unary(self) -> FormulaNode:
        operators: list[str] = []
        while self.current.kind == "NOT":
            operators.append(self._advance().lexeme)
            if len(operators) > self.limits.max_nesting:
                raise LogicLimitError(
                    f"unary operator depth exceeds limit {self.limits.max_nesting}."
                )
        node = self._primary()
        for _operator in reversed(operators):
            node = self._new_node(NotNode(node))
        return node

    def _primary(self) -> FormulaNode:
        token = self.current
        if token.kind == "IDENTIFIER":
            self._advance()
            self.variables.add(token.lexeme)
            return self._new_node(VariableNode(token.lexeme))

        if token.kind == "LPAREN":
            self._advance()
            self.nesting += 1
            if self.nesting > self.limits.max_nesting:
                raise LogicLimitError(
                    f"parenthesis nesting exceeds limit {self.limits.max_nesting}."
                )
            try:
                if self.current.kind == "RPAREN":
                    raise LogicSyntaxError(
                        f"empty parentheses at offset {token.offset}."
                    )
                node = self._equivalence()
                if self.current.kind != "RPAREN":
                    raise LogicSyntaxError(
                        f"expected ')' at offset {self.current.offset}."
                    )
                self._advance()
                return node
            finally:
                self.nesting -= 1

        if token.kind == "EOF":
            raise LogicSyntaxError(f"expected an identifier at offset {token.offset}.")
        raise LogicSyntaxError(
            f"expected an identifier or '(' at offset {token.offset}, "
            f"got {token.lexeme!r}."
        )


def parse_formula(
    source: str, *, limits: LogicLimits | None = None
) -> ParsedFormula:
    """Parse a bounded propositional formula into an immutable AST."""
    if not isinstance(source, str):
        raise TypeError("source must be a string.")
    active_limits = limits or LogicLimits()
    tokens = _tokenize(source, active_limits)
    parser = _Parser(tokens, active_limits)
    root = parser.parse()
    return ParsedFormula(
        source=source,
        root=root,
        variables=tuple(sorted(parser.variables)),
        token_count=len(tokens),
        node_count=parser.node_count,
        max_depth=root.depth,
        source_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )


def _evaluate(
    node: FormulaNode,
    assignment: dict[str, bool],
    budget: list[int],
    max_evaluations: int,
) -> bool:
    budget[0] += 1
    if budget[0] > max_evaluations:
        raise LogicLimitError(
            f"node evaluation count exceeds limit {max_evaluations}."
        )

    if isinstance(node, VariableNode):
        return assignment[node.name]
    if isinstance(node, NotNode):
        return not _evaluate(node.operand, assignment, budget, max_evaluations)

    left = _evaluate(node.left, assignment, budget, max_evaluations)
    right = _evaluate(node.right, assignment, budget, max_evaluations)
    if node.operator == "&":
        return left and right
    if node.operator == "^":
        return left != right
    if node.operator == "|":
        return left or right
    if node.operator == "->":
        return (not left) or right
    if node.operator == "<->":
        return left == right
    raise LogicSyntaxError(f"unsupported AST operator {node.operator!r}.")


def solve_propositional_logic(
    source: str, *, limits: LogicLimits | None = None
) -> LogicResult:
    """Evaluate every bounded variable assignment and classify SAT/UNSAT."""
    active_limits = limits or LogicLimits()
    parsed = parse_formula(source, limits=active_limits)
    row_count = 1 << len(parsed.variables)
    if row_count > active_limits.max_truth_table_rows:
        raise LogicLimitError(
            f"truth-table row count {row_count} exceeds limit "
            f"{active_limits.max_truth_table_rows}."
        )

    rows: list[TruthTableRow] = []
    budget = [0]
    for values in product((False, True), repeat=len(parsed.variables)):
        assignment = dict(zip(parsed.variables, values, strict=True))
        result = _evaluate(
            parsed.root,
            assignment,
            budget,
            active_limits.max_node_evaluations,
        )
        rows.append(
            TruthTableRow(
                assignment=tuple((name, assignment[name]) for name in parsed.variables),
                value=result,
            )
        )

    satisfying_count = sum(1 for row in rows if row.value)
    classification = (
        FormulaClassification.SAT if satisfying_count else FormulaClassification.UNSAT
    )
    metrics = LogicMetrics(
        token_count=parsed.token_count,
        ast_node_count=parsed.node_count,
        ast_depth=parsed.max_depth,
        variable_count=len(parsed.variables),
        truth_table_rows=len(rows),
        node_evaluations=budget[0],
    )
    return LogicResult(parsed, classification, tuple(rows), metrics)


__all__ = [
    "BinaryNode",
    "FormulaClassification",
    "FormulaNode",
    "LogicError",
    "LogicLimitError",
    "LogicMetrics",
    "LogicLimits",
    "LogicResult",
    "LogicSyntaxError",
    "NotNode",
    "ParsedFormula",
    "Token",
    "TruthTableRow",
    "VariableNode",
    "parse_formula",
    "solve_propositional_logic",
]
