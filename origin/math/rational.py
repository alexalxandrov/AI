"""Canonical exact rational numbers used by ORIGIN's mathematical engine.

This module intentionally does not use float or fractions.Fraction. The latter
is reserved for independent benchmark and verification oracles.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import gcd


class RationalError(ValueError):
    """Raised when a rational number or operation is invalid."""


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RationalError(f"{field} must be an integer.")
    return value


@dataclass(frozen=True, slots=True)
class Rational:
    """An immutable reduced fraction whose denominator is always positive."""

    numerator: int
    denominator: int = 1

    def __post_init__(self) -> None:
        numerator = _integer(self.numerator, "numerator")
        denominator = _integer(self.denominator, "denominator")
        if denominator == 0:
            raise RationalError("denominator cannot be zero.")
        common = gcd(abs(numerator), abs(denominator))
        numerator //= common
        denominator //= common
        if denominator < 0:
            numerator = -numerator
            denominator = -denominator
        object.__setattr__(self, "numerator", numerator)
        object.__setattr__(self, "denominator", denominator)

    @classmethod
    def from_decimal_literal(cls, literal: str) -> Rational:
        """Convert a non-exponent decimal literal without binary float."""
        if not isinstance(literal, str) or not literal:
            raise RationalError("decimal literal must be a non-empty string.")
        if literal.count(".") > 1:
            raise RationalError("decimal literal has more than one decimal point.")
        if "." not in literal:
            if not literal.isascii() or not literal.isdigit():
                raise RationalError("decimal literal must contain ASCII digits.")
            return cls(int(literal), 1)
        whole, fractional = literal.split(".", 1)
        if not fractional or not fractional.isascii() or not fractional.isdigit():
            raise RationalError("digits are required after the decimal point.")
        if whole and (not whole.isascii() or not whole.isdigit()):
            raise RationalError("decimal literal must contain ASCII digits.")
        whole = whole or "0"
        digits = whole + fractional
        return cls(int(digits), 10 ** len(fractional))

    @staticmethod
    def _coerce(value: Rational | int) -> Rational:
        if isinstance(value, Rational):
            return value
        if isinstance(value, bool) or not isinstance(value, int):
            return NotImplemented
        return Rational(value)

    def __add__(self, other: Rational | int) -> Rational:
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        return Rational(
            self.numerator * right.denominator + right.numerator * self.denominator,
            self.denominator * right.denominator,
        )

    def __radd__(self, other: Rational | int) -> Rational:
        return self + other

    def __sub__(self, other: Rational | int) -> Rational:
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        return Rational(
            self.numerator * right.denominator - right.numerator * self.denominator,
            self.denominator * right.denominator,
        )

    def __rsub__(self, other: Rational | int) -> Rational:
        left = self._coerce(other)
        if left is NotImplemented:
            return NotImplemented
        return left - self

    def __mul__(self, other: Rational | int) -> Rational:
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        return Rational(
            self.numerator * right.numerator,
            self.denominator * right.denominator,
        )

    def __rmul__(self, other: Rational | int) -> Rational:
        return self * other

    def __truediv__(self, other: Rational | int) -> Rational:
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        if right.numerator == 0:
            raise RationalError("division by zero.")
        return Rational(
            self.numerator * right.denominator,
            self.denominator * right.numerator,
        )

    def __rtruediv__(self, other: Rational | int) -> Rational:
        left = self._coerce(other)
        if left is NotImplemented:
            return NotImplemented
        return left / self

    def __neg__(self) -> Rational:
        return Rational(-self.numerator, self.denominator)

    def __pos__(self) -> Rational:
        return self

    def to_dict(self) -> dict[str, int | str]:
        return {
            "numerator": self.numerator,
            "denominator": self.denominator,
            "canonical": self.canonical,
        }

    @property
    def canonical(self) -> str:
        if self.denominator == 1:
            return str(self.numerator)
        return f"{self.numerator}/{self.denominator}"

    def __str__(self) -> str:
        return self.canonical
