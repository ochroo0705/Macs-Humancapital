"""Plain number formatting, without Django's template layer.

These give the same text as the Django filter floatformat, which the pages used to call:

- trim_float(value) is floatformat(value, "-1"): one decimal place when the
  number has a fraction (10.04 gives "10.0"), no decimal place when it is a whole
  number (10 gives "10").
- one_place(value) is floatformat(value, "1u"): always one decimal place (10 gives
  "10.0"), with no localisation.

Both give "" for a value that is not a number (None, "abc"), round half up away
from zero as Django does, and follow django/template/defaultfilters.py step by step.
"""

from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation

_ONE_PLACE = Decimal("0.1")


def trim_float(value) -> str:
    """Return the text Django's floatformat(value, "-1") gives for value."""
    return _format(value, whole_numbers_bare=True)


def one_place(value) -> str:
    """Return the text Django's floatformat(value, "1u") gives for value."""
    return _format(value, whole_numbers_bare=False)


def _format(value, whole_numbers_bare: bool) -> str:
    input_val = str(value)
    try:
        d = Decimal(input_val)
    except InvalidOperation:
        try:
            d = Decimal(str(float(value)))
        except (ValueError, InvalidOperation, TypeError):
            return ""

    _, digits, exponent = d.as_tuple()
    try:
        size = len(digits) + abs(exponent)
    except TypeError:
        # Exponent is "F", "n" or "N" (infinity or NaN).
        size = 0
    if size > 200:
        # Very long numbers are returned as typed, as Django does.
        return input_val

    try:
        fraction = int(d) - d
    except (ValueError, OverflowError, InvalidOperation):
        # NaN or infinity: returned as typed.
        return input_val

    if whole_numbers_bare and not fraction:
        return str(int(d))

    # Enough precision for the quantized result, so quantize never raises.
    context = Context(prec=len(digits) + abs(exponent) + 2)
    rounded = d.quantize(_ONE_PLACE, rounding=ROUND_HALF_UP, context=context)
    if rounded.is_zero():
        # Django prints no minus sign for a value that rounds to zero.
        rounded = abs(rounded)
    return format(rounded, "f")
