"""Bounded recursive-descent parser and exact expression evaluator.

Grammar:
    expression := term (("+" | "-") term)*
    term       := unary (("*" | "/") unary)*
    unary      := ("+" | "-")* primary
    primary    := NUMBER | "(" expression ")"

Only ASCII decimal literals and explicit operators are accepted. No Python
expression evaluation, function calls, names, attributes, or implicit
multiplication are supported.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TypeAlias

from .rational import Rational, RationalError


class ExpressionError(ValueError):
    """Base class for parser and evaluator errors."""


class ExpressionSyntaxError(ExpressionError):
    """Raised when an expression does not match the supported grammar."""


class ExpressionLimitError(ExpressionError):
    """Raised when an input or computation exceeds a declared resource limit."""


class ExpressionEvaluationError(ExpressionError):
    """Raised when a syntactically valid expression cannot be evaluated."""


class DivisionByZeroError(ExpressionEvaluationError):
    """Raised when an expression attempts division by zero."""


@dataclass(frozen=True, slots=True)
class EvaluationLimits:
    max_source_chars: int = 4096
    max_tokens: int = 2048
    max_nesting: int = 128
    max_ast_nodes: int = 2048
    max_ast_depth: int = 256
    max_operations: int = 1024
    max_integer_bits: int = 4096

    def __post_init__(self) -> None:
        for name in (
            "max_source_chars",
            "max_tokens",
            "max_nesting",
            "max_ast_nodes",
            "max_ast_depth",
            "max_operations",
            "max_integer_bits",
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
class NumberNode:
    value: Rational
    depth: int = field(default=1, init=False)


@dataclass(frozen=True, slots=True)
class UnaryNode:
    operator: str
    operand: ExpressionNode
    depth: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "depth", self.operand.depth + 1)


@dataclass(frozen=True, slots=True)
class BinaryNode:
    operator: str
    left: ExpressionNode
    right: ExpressionNode
    depth: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "depth", max(self.left.depth, self.right.depth) + 1)


ExpressionNode: TypeAlias = NumberNode | UnaryNode | BinaryNode


@dataclass(frozen=True, slots=True)
class ParsedExpression:
    source: str
    root: ExpressionNode
    token_count: int
    node_count: int
    max_depth: int
    source_sha256: str


@dataclass(frozen=True, slots=True)
class EvaluationMetrics:
    token_count: int
    ast_node_count: int
    ast_depth: int
    operations: int
    max_intermediate_bits: int

    def to_dict(self) -> dict[str, int]:
        return {
            "token_count": self.token_count,
            "ast_node_count": self.ast_node_count,
            "ast_depth": self.ast_depth,
            "operations": self.operations,
            "max_intermediate_bits": self.max_intermediate_bits,
        }


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    value: Rational
    metrics: EvaluationMetrics
    source_sha256: str


def _tokenize(source: str, limits: EvaluationLimits) -> tuple[Token, ...]:
    if len(source) > limits.max_source_chars:
        raise ExpressionLimitError(
            f"source length {len(source)} exceeds limit {limits.max_source_chars}."
        )
    tokens: list[Token] = []
    index = 0

    def append(kind: str, lexeme: str, offset: int) -> None:
        if len(tokens) >= limits.max_tokens:
            raise ExpressionLimitError(f"token count exceeds limit {limits.max_tokens}.")
        tokens.append(Token(kind, lexeme, offset))

    while index < len(source):
        char = source[index]
        if char.isspace():
            index += 1
            continue
        if char in "0123456789" or (
            char == "." and index + 1 < len(source) and source[index + 1] in "0123456789"
        ):
            start = index
            if char == ".":
                index += 1
                while index < len(source) and source[index] in "0123456789":
                    index += 1
            else:
                while index < len(source) and source[index] in "0123456789":
                    index += 1
                if (
                    index + 1 < len(source)
                    and source[index] == "."
                    and source[index + 1] in "0123456789"
                ):
                    index += 1
                    while index < len(source) and source[index] in "0123456789":
                        index += 1
            append("NUMBER", source[start:index], start)
            continue
        kinds = {
            "+": "PLUS",
            "-": "MINUS",
            "*": "STAR",
            "/": "SLASH",
            "(": "LPAREN",
            ")": "RPAREN",
        }
        kind = kinds.get(char)
        if kind is None:
            raise ExpressionSyntaxError(
                f"unsupported character {char!r} at offset {index}."
            )
        append(kind, char, index)
        index += 1

    append("EOF", "", len(source))
    return tuple(tokens)


class _Parser:
    def __init__(self, tokens: tuple[Token, ...], limits: EvaluationLimits) -> None:
        self.tokens = tokens
        self.limits = limits
        self.index = 0
        self.nesting = 0
        self.node_count = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def _advance(self) -> Token:
        token = self.current
        if token.kind != "EOF":
            self.index += 1
        return token

    def _new_node(self, node: ExpressionNode) -> ExpressionNode:
        self.node_count += 1
        if self.node_count > self.limits.max_ast_nodes:
            raise ExpressionLimitError(
                f"AST node count exceeds limit {self.limits.max_ast_nodes}."
            )
        if node.depth > self.limits.max_ast_depth:
            raise ExpressionLimitError(
                f"AST depth {node.depth} exceeds limit {self.limits.max_ast_depth}."
            )
        return node

    def parse(self) -> tuple[ExpressionNode, int]:
        if self.current.kind == "EOF":
            raise ExpressionSyntaxError("expression is empty.")
        root = self._expression()
        if self.current.kind != "EOF":
            raise ExpressionSyntaxError(
                f"unexpected token {self.current.lexeme!r} at offset {self.current.offset}."
            )
        return root, self.node_count

    def _expression(self) -> ExpressionNode:
        node = self._term()
        while self.current.kind in {"PLUS", "MINUS"}:
            operator = self._advance().lexeme
            right = self._term()
            node = self._new_node(BinaryNode(operator, node, right))
        return node

    def _term(self) -> ExpressionNode:
        node = self._unary()
        while self.current.kind in {"STAR", "SLASH"}:
            operator = self._advance().lexeme
            right = self._unary()
            node = self._new_node(BinaryNode(operator, node, right))
        return node

    def _unary(self) -> ExpressionNode:
        operators: list[str] = []
        while self.current.kind in {"PLUS", "MINUS"}:
            operators.append(self._advance().lexeme)
            if len(operators) > self.limits.max_nesting:
                raise ExpressionLimitError(
                    f"unary operator depth exceeds limit {self.limits.max_nesting}."
                )
        node = self._primary()
        for operator in reversed(operators):
            node = self._new_node(UnaryNode(operator, node))
        return node

    def _primary(self) -> ExpressionNode:
        token = self.current
        if token.kind == "NUMBER":
            self._advance()
            try:
                value = Rational.from_decimal_literal(token.lexeme)
            except RationalError as exc:
                raise ExpressionSyntaxError(
                    f"invalid number at offset {token.offset}: {exc}"
                ) from exc
            return self._new_node(NumberNode(value))
        if token.kind == "LPAREN":
            self._advance()
            self.nesting += 1
            if self.nesting > self.limits.max_nesting:
                raise ExpressionLimitError(
                    f"parenthesis nesting exceeds limit {self.limits.max_nesting}."
                )
            try:
                if self.current.kind == "RPAREN":
                    raise ExpressionSyntaxError(
                        f"empty parentheses at offset {token.offset}."
                    )
                node = self._expression()
                if self.current.kind != "RPAREN":
                    raise ExpressionSyntaxError(
                        f"expected ')' at offset {self.current.offset}."
                    )
                self._advance()
                return node
            finally:
                self.nesting -= 1
        if token.kind == "EOF":
            raise ExpressionSyntaxError(f"expected a value at offset {token.offset}.")
        raise ExpressionSyntaxError(
            f"expected a number or '(' at offset {token.offset}, got {token.lexeme!r}."
        )


def parse_expression(
    source: str, *, limits: EvaluationLimits | None = None
) -> ParsedExpression:
    """Parse an expression into a bounded immutable AST."""
    if not isinstance(source, str):
        raise TypeError("source must be a string.")
    active_limits = limits or EvaluationLimits()
    tokens = _tokenize(source, active_limits)
    parser = _Parser(tokens, active_limits)
    root, node_count = parser.parse()
    return ParsedExpression(
        source=source,
        root=root,
        token_count=len(tokens),
        node_count=node_count,
        max_depth=root.depth,
        source_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )


def evaluate_parsed(
    parsed: ParsedExpression, *, limits: EvaluationLimits | None = None
) -> EvaluationResult:
    """Evaluate a previously parsed expression using exact rational operations."""
    if not isinstance(parsed, ParsedExpression):
        raise TypeError("parsed must be a ParsedExpression.")
    active_limits = limits or EvaluationLimits()
    operations = 0
    max_bits = 0

    def check_size(value: Rational) -> None:
        nonlocal max_bits
        bits = max(abs(value.numerator).bit_length(), value.denominator.bit_length())
        max_bits = max(max_bits, bits)
        if bits > active_limits.max_integer_bits:
            raise ExpressionLimitError(
                f"integer bit length {bits} exceeds limit {active_limits.max_integer_bits}."
            )

    def visit(node: ExpressionNode) -> Rational:
        nonlocal operations
        if isinstance(node, NumberNode):
            check_size(node.value)
            return node.value
        if isinstance(node, UnaryNode):
            operand = visit(node.operand)
            operations += 1
            if operations > active_limits.max_operations:
                raise ExpressionLimitError(
                    f"operation count exceeds limit {active_limits.max_operations}."
                )
            result = operand if node.operator == "+" else -operand
            check_size(result)
            return result
        left = visit(node.left)
        right = visit(node.right)
        operations += 1
        if operations > active_limits.max_operations:
            raise ExpressionLimitError(
                f"operation count exceeds limit {active_limits.max_operations}."
            )
        if node.operator == "+":
            result = left + right
        elif node.operator == "-":
            result = left - right
        elif node.operator == "*":
            result = left * right
        elif node.operator == "/":
            if right.numerator == 0:
                raise DivisionByZeroError("division by zero.")
            result = left / right
        else:  # defensive guard for manually constructed AST objects
            raise ExpressionEvaluationError(f"unsupported operator {node.operator!r}.")
        check_size(result)
        return result

    value = visit(parsed.root)
    metrics = EvaluationMetrics(
        token_count=parsed.token_count,
        ast_node_count=parsed.node_count,
        ast_depth=parsed.max_depth,
        operations=operations,
        max_intermediate_bits=max_bits,
    )
    return EvaluationResult(value, metrics, parsed.source_sha256)


def evaluate_expression(
    source: str, *, limits: EvaluationLimits | None = None
) -> EvaluationResult:
    active_limits = limits or EvaluationLimits()
    parsed = parse_expression(source, limits=active_limits)
    return evaluate_parsed(parsed, limits=active_limits)
