"""Exact rational strings for machine-readable output."""

from fractions import Fraction
from typing import Optional


_DECIMAL_OUTPUT_CUTOFF = 10**4300


def encode_rational(value: Fraction) -> tuple[str, Optional[str]]:
    """Keep ordinary decimals and use hexadecimal for oversized integers."""
    if max(abs(value.numerator), value.denominator) < _DECIMAL_OUTPUT_CUTOFF:
        try:
            return str(value), None
        except ValueError:
            # An interpreter may use a lower integer-to-decimal conversion limit.
            pass
    return f"{value.numerator:#x}/{value.denominator:#x}", "hex"
