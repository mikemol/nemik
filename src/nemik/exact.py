# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2785: an exact rational the pinned Codon runs, in place of fractions.Fraction.

The pinned Codon has no `fractions` module, which kept nemik.flow from compiling. `Rat` is a
reduced numerator and denominator with the arithmetic and ordering the flow solve and its callers
use. Its terms are nemik.num.Num, an unbounded integer in both runtimes: the flow's results on the
real fleet run to thousands of bits (nemik:W2800), so a machine int cannot hold them.

The operators are generic in `R: Rat` and build their answer with `type(other)`. A method cannot
name its own class here: Codon does not resolve a quoted annotation, and ruff at the repo's py313
target refuses an unquoted one. A bound is read lazily, so both accept it.
"""

from nemik.num import Num, gcd, ratio_float


class Rat:
    """A rational number in lowest terms with a positive denominator."""

    numerator: Num
    denominator: Num

    def __init__(self, numerator: int = 0, denominator: int = 1) -> None:
        """Reduce numerator over denominator."""
        # Over one it is already reduced, and every operator starts its answer from Rat().
        if denominator == 1:
            self.set_reduced(Num(numerator), Num(1))
        else:
            self.set_terms(Num(numerator), Num(denominator))

    def set_terms(self, numerator: Num, denominator: Num) -> None:
        """Take new terms, in lowest terms and with a positive denominator.

        Raises:
            ZeroDivisionError: when the denominator is zero.

        """
        if not denominator:
            msg = "a rational with a zero denominator"
            raise ZeroDivisionError(msg)
        common = gcd(numerator, denominator)
        if denominator < Num(0):
            common = Num(0) - common
        self.numerator = numerator // common
        self.denominator = denominator // common

    def set_reduced(self, numerator: Num, denominator: Num) -> None:
        """Take terms already in lowest terms with a positive denominator, without checking.

        The operators below cancel before they multiply, so their results need no gcd of their
        own, and one on terms thousands of bits wide is what made the solve slow (nemik:W2800).
        """
        self.numerator = numerator
        self.denominator = denominator

    def __add__[R: Rat](self, other: R) -> R:
        """Add.

        Returns:
            The sum.

        """
        common = gcd(self.denominator, other.denominator)
        left = other.denominator // common
        right = self.denominator // common
        total = self.numerator * left + other.numerator * right
        shared = gcd(total, common)
        out = type(other)()
        out.set_reduced(total // shared, right * (other.denominator // shared))
        return out

    def __sub__[R: Rat](self, other: R) -> R:
        """Subtract.

        Returns:
            The difference.

        """
        common = gcd(self.denominator, other.denominator)
        left = other.denominator // common
        right = self.denominator // common
        total = self.numerator * left - other.numerator * right
        shared = gcd(total, common)
        out = type(other)()
        out.set_reduced(total // shared, right * (other.denominator // shared))
        return out

    def __mul__[R: Rat](self, other: R) -> R:
        """Multiply, cancelling across before multiplying.

        Returns:
            The product.

        """
        first = gcd(self.numerator, other.denominator)
        second = gcd(other.numerator, self.denominator)
        out = type(other)()
        out.set_reduced(
            (self.numerator // first) * (other.numerator // second),
            (self.denominator // second) * (other.denominator // first),
        )
        return out

    def __truediv__[R: Rat](self, other: R) -> R:
        """Divide, cancelling across before multiplying.

        Returns:
            The quotient.

        Raises:
            ZeroDivisionError: when the divisor is zero.

        """
        if not other:
            msg = "a rational divided by zero"
            raise ZeroDivisionError(msg)
        first = gcd(self.numerator, other.numerator)
        second = gcd(self.denominator, other.denominator)
        top = (self.numerator // first) * (other.denominator // second)
        bottom = (self.denominator // second) * (other.numerator // first)
        if bottom < Num(0):
            top = Num(0) - top
            bottom = Num(0) - bottom
        out = type(other)()
        out.set_reduced(top, bottom)
        return out

    def __eq__[T](self, other: T) -> bool:
        """Say whether two rationals are the same number.

        Returns:
            True when `other` is a Rat with the same terms.

        """
        return (
            isinstance(other, Rat)
            and self.numerator == other.numerator
            and self.denominator == other.denominator
        )

    def __ne__[T](self, other: T) -> bool:
        """Say whether two rationals differ, which Codon does not derive from equality.

        Returns:
            True unless `other` is a Rat with the same terms.

        """
        return not self == other

    def __lt__[R: Rat](self, other: R) -> bool:
        """Order by value.

        Returns:
            True when this number is the smaller.

        """
        return self.numerator * other.denominator < other.numerator * self.denominator

    def __le__[R: Rat](self, other: R) -> bool:
        """Order by value, equality included.

        Returns:
            True when this number is not the larger.

        """
        return self.numerator * other.denominator <= other.numerator * self.denominator

    def __gt__[R: Rat](self, other: R) -> bool:
        """Order by value.

        Returns:
            True when this number is the larger.

        """
        return self.numerator * other.denominator > other.numerator * self.denominator

    def __ge__[R: Rat](self, other: R) -> bool:
        """Order by value, equality included.

        Returns:
            True when this number is not the smaller.

        """
        return self.numerator * other.denominator >= other.numerator * self.denominator

    def __bool__(self) -> bool:
        """Say whether the number is not zero.

        Returns:
            True unless the number is zero.

        """
        return self.numerator != Num(0)

    def __float__(self) -> float:
        """Give the nearest float.

        Returns:
            numerator / denominator, correctly rounded.

        """
        return ratio_float(self.numerator, self.denominator)

    def __hash__(self) -> int:
        """Hash the reduced terms, so equal numbers hash alike.

        Returns:
            The hash of (numerator, denominator).

        """
        return hash((self.numerator, self.denominator))

    def __repr__(self) -> str:
        """Show the number as it is constructed.

        Returns:
            Rat(numerator, denominator).

        """
        return "Rat(" + str(self.numerator) + ", " + str(self.denominator) + ")"

    def __str__(self) -> str:
        """Show the number as Fraction showed it.

        Returns:
            The numerator alone for a whole number, else numerator/denominator.

        """
        if self.denominator == Num(1):
            return str(self.numerator)
        return str(self.numerator) + "/" + str(self.denominator)


def _count(digits: str) -> int:
    # The number a run of digits is; a sign is not a digit
    if not digits.isdecimal():
        msg = "not a whole number: " + repr(digits)
        raise ValueError(msg)
    return int(digits)


def _whole(digits: str) -> int:
    # The number a run of digits is, with a sign before it or without one
    if digits[:1] in {"-", "+"}:
        return _count(digits[1:]) * (-1 if digits[:1] == "-" else 1)
    return _count(digits)


def read(text: str) -> Rat:
    """Read a number as it is written, exactly: `0.02` is 1/50, never the nearest float.

    nemik:W1899: fractions.Fraction(text) read the weights of rank-weights.toml. The forms are a
    decimal, with an exponent or without one, and `a/b`. Any other text is a ValueError and `a/0`
    a ZeroDivisionError, as they were from Fraction.

    Args:
        text: The number's text.

    Returns:
        The number.

    """
    top, slash, bottom = text.partition("/")
    if slash:
        return Rat(_whole(top), _count(bottom))
    mantissa, marked, power = text.replace("E", "e").partition("e")
    whole, _, part = mantissa.partition(".")
    value = _whole(whole + part)
    places = len(part) - (_whole(power) if marked else 0)
    scale = int("1" + "0" * abs(places))
    return Rat(value, scale) if places > 0 else Rat(value * scale)
