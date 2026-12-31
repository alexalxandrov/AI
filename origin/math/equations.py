"""Exact solver for single-variable linear equations over rational numbers.

Supported input is deliberately narrow:
    side := [sign] term (("+" | "-") term)*
    term := NUMBER ["*" VARIABLE] | VARIABLE ["/" NUMBER]

A NUMBER may be an integer, finite decimal, or integer/decimal fraction.
Multiplication of a numeric coefficient by a variable must use '*'. There is
no implicit multiplication, parentheses, powers, products of variables,
division by variables, or arbitrary expression evaluation.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum

from .rational import Rational, RationalError


class EquationError(ValueError):
    """Base class for equation parsing, resource, and solving errors."""


class EquationSyntaxError(EquationError):
    """Raised when input is outside the supported linear equation grammar."""


class EquationLimitError(EquationError):
    """Raised when a deterministic equation resource limit is exceeded."""


class EquationDivisionByZeroError(EquationError):
    """Raised when a rational coefficient or denominator divides by zero."""


class EquationVariableMismatchError(EquationSyntaxError):
    """Raised when an equation contains more than one variable symbol."""


@dataclass(frozen=True, slots=True)
class EquationLimits:
    max_source_chars: int = 2048
    max_tokens: int = 512
    max_terms: int = 128
    max_integer_bits: int = 4096

    def __post_init__(self) -> None:
        for name in (
            "max_source_chars",
            "max_tokens",
            "max_terms",
            "max_integer_bits",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer.")


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    lexeme: str
    offset: int


@dataclass(frozen=True, slots=True)
class LinearForm:
    """Canonical form coefficient * variable + constant."""

    coefficient: Rational
    constant: Rational

    def to_dict(self, variable: str) -> dict[str, str]:
        return {
            "coefficient": self.coefficient.canonical,
            "constant": self.constant.canonical,
            "variable": variable,
        }


@dataclass(frozen=True, slots=True)
class ParsedLinearEquation:
    source: str
    variable: str
    left: LinearForm
    right: LinearForm
    token_count: int
    term_count: int
    source_sha256: str


class EquationSolutionStatus(str, Enum):
    UNIQUE = "unique"
    NONE = "none"
    INFINITE = "infinite"


@dataclass(frozen=True, slots=True)
class EquationStep:
    step_id: str
    rule: str
    statement: str
    coefficient: Rational | None = None
    constant: Rational | None = None
    value: Rational | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "step_id": self.step_id,
            "rule": self.rule,
            "statement": self.statement,
            "coefficient": self.coefficient.canonical if self.coefficient is not None else None,
            "constant": self.constant.canonical if self.constant is not None else None,
            "value": self.value.canonical if self.value is not None else None,
        }


@dataclass(frozen=True, slots=True)
class EquationMetrics:
    token_count: int
    term_count: int
    max_intermediate_bits: int

    def to_dict(self) -> dict[str, int]:
        return {
            "token_count": self.token_count,
            "term_count": self.term_count,
            "max_intermediate_bits": self.max_intermediate_bits,
        }


@dataclass(frozen=True, slots=True)
class EquationSolution:
    parsed: ParsedLinearEquation
    status: EquationSolutionStatus
    value: Rational | None
    reduced_coefficient: Rational
    reduced_rhs: Rational
    steps: tuple[EquationStep, ...]
    metrics: EquationMetrics

    def to_dict(self) -> dict[str, object]:
        return {
            "variable": self.parsed.variable,
            "status": self.status.value,
            "value": self.value.canonical if self.value is not None else None,
            "left": self.parsed.left.to_dict(self.parsed.variable),
            "right": self.parsed.right.to_dict(self.parsed.variable),
            "reduced_coefficient": self.reduced_coefficient.canonical,
            "reduced_rhs": self.reduced_rhs.canonical,
            "steps": [step.to_dict() for step in self.steps],
            "metrics": self.metrics.to_dict(),
            "source_sha256": self.parsed.source_sha256,
        }


class _EquationParser:
    def __init__(self, source: str, tokens: tuple[_Token, ...], limits: EquationLimits) -> None:
        self.source = source
        self.tokens = tokens
        self.limits = limits
        self.index = 0
        self.terms = 0
        self.variable: str | None = None
        self.max_bits = 0

    @property
    def current(self) -> _Token:
        return self.tokens[self.index]

    def _advance(self) -> _Token:
        token = self.current
        if token.kind != "EOF":
            self.index += 1
        return token

    def _check_size(self, value: Rational) -> Rational:
        bits = max(abs(value.numerator).bit_length(), value.denominator.bit_length())
        self.max_bits = max(self.max_bits, bits)
        if bits > self.limits.max_integer_bits:
            raise EquationLimitError(
                f"integer bit length {bits} exceeds limit {self.limits.max_integer_bits}."
            )
        return value

    def _number(self) -> Rational:
        token = self.current
        if token.kind != "NUMBER":
            raise EquationSyntaxError(
                f"expected a number at offset {token.offset}, got {token.lexeme!r}."
            )
        self._advance()
        try:
            value = Rational.from_decimal_literal(token.lexeme)
        except RationalError as exc:
            raise EquationSyntaxError(
                f"invalid numeric literal at offset {token.offset}: {exc}"
            ) from exc
        return self._check_size(value)

    def _register_variable(self, token: _Token) -> None:
        if token.kind != "VARIABLE":
            raise EquationSyntaxError(
                f"expected a variable at offset {token.offset}, got {token.lexeme!r}."
            )
        if len(token.lexeme) != 1 or not token.lexeme.isascii() or not token.lexeme.isalpha():
            raise EquationSyntaxError(
                f"only a single ASCII letter may name the variable at offset {token.offset}."
            )
        if self.variable is None:
            self.variable = token.lexeme
        elif self.variable != token.lexeme:
            raise EquationVariableMismatchError(
                f"equation contains multiple variables: {self.variable!r} and {token.lexeme!r}."
            )
        self._advance()

    def _fraction_after_slash(self, numerator: Rational) -> Rational:
        self._advance()  # slash
        denominator = self._number()
        if denominator.numerator == 0:
            raise EquationDivisionByZeroError("rational denominator cannot be zero.")
        try:
            return self._check_size(numerator / denominator)
        except RationalError as exc:
            raise EquationDivisionByZeroError(str(exc)) from exc

    def _term(self) -> tuple[Rational, Rational]:
        """Return (variable coefficient, constant) for one unsigned term."""
        token = self.current
        if token.kind == "NUMBER":
            scalar = self._number()
            if self.current.kind == "SLASH":
                scalar = self._fraction_after_slash(scalar)
            if self.current.kind == "STAR":
                self._advance()
                variable_token = self.current
                self._register_variable(variable_token)
                return self._check_size(scalar), Rational(0)
            if self.current.kind == "VARIABLE":
                raise EquationSyntaxError(
                    f"implicit multiplication is unsupported at offset {self.current.offset}; "
                    "write an explicit '*'."
                )
            return Rational(0), scalar

        if token.kind == "VARIABLE":
            self._register_variable(token)
            coefficient = Rational(1)
            if self.current.kind == "SLASH":
                coefficient = self._fraction_after_slash(coefficient)
            if self.current.kind == "STAR":
                raise EquationSyntaxError(
                    f"variable multiplication is unsupported at offset {self.current.offset}."
                )
            return self._check_size(coefficient), Rational(0)

        raise EquationSyntaxError(
            f"expected a number or variable at offset {token.offset}, got {token.lexeme!r}."
        )

    def _side(self, stop_kind: str) -> LinearForm:
        if self.current.kind == stop_kind or self.current.kind == "EOF":
            raise EquationSyntaxError(f"equation side is empty at offset {self.current.offset}.")

        sign = 1
        if self.current.kind in {"PLUS", "MINUS"}:
            sign = 1 if self._advance().kind == "PLUS" else -1

        coefficient = Rational(0)
        constant = Rational(0)
        while True:
            if self.terms >= self.limits.max_terms:
                raise EquationLimitError(f"term count exceeds limit {self.limits.max_terms}.")
            term_coefficient, term_constant = self._term()
            self.terms += 1

            if sign < 0:
                term_coefficient = -term_coefficient
                term_constant = -term_constant
            coefficient = self._check_size(coefficient + term_coefficient)
            constant = self._check_size(constant + term_constant)

            if self.current.kind == stop_kind or self.current.kind == "EOF":
                break
            if self.current.kind == "PLUS":
                self._advance()
                sign = 1
                continue
            if self.current.kind == "MINUS":
                self._advance()
                sign = -1
                continue
            token = self.current
            raise EquationSyntaxError(
                f"expected '+' or '-' at offset {token.offset}, got {token.lexeme!r}."
            )
        return LinearForm(coefficient, constant)

    def parse(self) -> tuple[ParsedLinearEquation, int]:
        left = self._side("EQUALS")
        if self.current.kind != "EQUALS":
            raise EquationSyntaxError(
                f"expected exactly one '=' at offset {self.current.offset}."
            )
        self._advance()
        right = self._side("EOF")
        if self.current.kind != "EOF":
            raise EquationSyntaxError(
                f"unexpected token {self.current.lexeme!r} at offset {self.current.offset}."
            )
        if self.variable is None:
            raise EquationSyntaxError("equation must contain one variable.")
        parsed = ParsedLinearEquation(
            source=self.source,
            variable=self.variable,
            left=left,
            right=right,
            token_count=len(self.tokens),
            term_count=self.terms,
            source_sha256=hashlib.sha256(self.source.encode("utf-8")).hexdigest(),
        )
        return parsed, self.max_bits


def _tokenize(source: str, limits: EquationLimits) -> tuple[_Token, ...]:
    if len(source) > limits.max_source_chars:
        raise EquationLimitError(
            f"source length {len(source)} exceeds limit {limits.max_source_chars}."
        )
    tokens: list[_Token] = []
    index = 0

    def append(kind: str, lexeme: str, offset: int) -> None:
        if len(tokens) >= limits.max_tokens:
            raise EquationLimitError(f"token count exceeds limit {limits.max_tokens}.")
        tokens.append(_Token(kind, lexeme, offset))

    symbols = {
        "+": "PLUS",
        "-": "MINUS",
        "*": "STAR",
        "/": "SLASH",
        "=": "EQUALS",
    }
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
        if char.isascii() and char.isalpha():
            start = index
            while index < len(source) and source[index].isascii() and source[index].isalpha():
                index += 1
            append("VARIABLE", source[start:index], start)
            continue
        kind = symbols.get(char)
        if kind is None:
            raise EquationSyntaxError(
                f"unsupported character {char!r} at offset {index}."
            )
        append(kind, char, index)
        index += 1
    append("EOF", "", len(source))
    return tuple(tokens)


def parse_linear_equation(
    source: str, *, limits: EquationLimits | None = None
) -> ParsedLinearEquation:
    """Parse one linear equation over one symbolic variable."""
    if not isinstance(source, str):
        raise TypeError("source must be a string.")
    active_limits = limits or EquationLimits()
    tokens = _tokenize(source, active_limits)
    parsed, _ = _EquationParser(source, tokens, active_limits).parse()
    return parsed


def solve_linear_equation(
    source: str, *, limits: EquationLimits | None = None
) -> EquationSolution:
    """Solve A*x+B = C*x+D using exact rational transformations."""
    active_limits = limits or EquationLimits()
    tokens = _tokenize(source, active_limits)
    parser = _EquationParser(source, tokens, active_limits)
    parsed, max_bits = parser.parse()

    zero = Rational(0)
    reduced_coefficient = parser._check_size(
        parsed.left.coefficient - parsed.right.coefficient
    )
    reduced_rhs = parser._check_size(
        parsed.right.constant - parsed.left.constant
    )
    max_bits = max(max_bits, parser.max_bits)
    steps: list[EquationStep] = [
        EquationStep(
            "normalise-left",
            "collect-linear-terms",
            f"Левая часть: {parsed.left.coefficient.canonical}*{parsed.variable} "
            f"+ {parsed.left.constant.canonical}.",
            coefficient=parsed.left.coefficient,
            constant=parsed.left.constant,
        ),
        EquationStep(
            "normalise-right",
            "collect-linear-terms",
            f"Правая часть: {parsed.right.coefficient.canonical}*{parsed.variable} "
            f"+ {parsed.right.constant.canonical}.",
            coefficient=parsed.right.coefficient,
            constant=parsed.right.constant,
        ),
        EquationStep(
            "move-terms",
            "subtract-variable-coefficients-and-constants",
            f"{reduced_coefficient.canonical}*{parsed.variable} = {reduced_rhs.canonical}.",
            coefficient=reduced_coefficient,
            constant=reduced_rhs,
        ),
    ]

    if reduced_coefficient.numerator != 0:
        try:
            value = parser._check_size(reduced_rhs / reduced_coefficient)
        except RationalError as exc:
            raise EquationDivisionByZeroError(str(exc)) from exc
        max_bits = max(max_bits, parser.max_bits)
        status = EquationSolutionStatus.UNIQUE
        steps.append(
            EquationStep(
                "divide-coefficient",
                "divide-both-sides-by-nonzero-coefficient",
                f"{parsed.variable} = {value.canonical}.",
                coefficient=reduced_coefficient,
                constant=reduced_rhs,
                value=value,
            )
        )
    elif reduced_rhs.numerator == 0:
        value = None
        status = EquationSolutionStatus.INFINITE
        steps.append(
            EquationStep(
                "identity",
                "zero-equals-zero",
                "Получено 0 = 0: подходит любое значение переменной.",
                coefficient=reduced_coefficient,
                constant=reduced_rhs,
            )
        )
    else:
        value = None
        status = EquationSolutionStatus.NONE
        steps.append(
            EquationStep(
                "contradiction",
                "zero-equals-nonzero",
                f"Получено 0 = {reduced_rhs.canonical}: решений нет.",
                coefficient=reduced_coefficient,
                constant=reduced_rhs,
            )
        )

    metrics = EquationMetrics(
        token_count=parsed.token_count,
        term_count=parsed.term_count,
        max_intermediate_bits=max(max_bits, abs(reduced_rhs.numerator).bit_length(),
                                  reduced_rhs.denominator.bit_length(),
                                  abs(reduced_coefficient.numerator).bit_length(),
                                  reduced_coefficient.denominator.bit_length()),
    )
    if metrics.max_intermediate_bits > active_limits.max_integer_bits:
        raise EquationLimitError(
            f"integer bit length {metrics.max_intermediate_bits} "
            f"exceeds limit {active_limits.max_integer_bits}."
        )
    return EquationSolution(
        parsed=parsed,
        status=status,
        value=value,
        reduced_coefficient=reduced_coefficient,
        reduced_rhs=reduced_rhs,
        steps=tuple(steps),
        metrics=metrics,
    )


__all__ = [
    "EquationDivisionByZeroError",
    "EquationError",
    "EquationLimitError",
    "EquationMetrics",
    "EquationSolution",
    "EquationSolutionStatus",
    "EquationStep",
    "EquationSyntaxError",
    "EquationVariableMismatchError",
    "EquationLimits",
    "LinearForm",
    "ParsedLinearEquation",
    "parse_linear_equation",
    "solve_linear_equation",
]
