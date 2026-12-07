"""trim_float must return exactly what Django's floatformat(value, "-1") returns.

This test may import Django's floatformat as the reference; production code
(app/config/numfmt.py) may not.
"""

from decimal import Decimal

import pytest
from django.template.defaultfilters import floatformat

from config.numfmt import one_place, trim_float

VALUES = [
    None,
    "",
    0,
    0.0,
    0.5,
    0.04,
    0.05,
    10,
    10.0,
    1.25,
    1.35,
    2.675,
    -0.5,
    -0.04,
    -3,
    Decimal("2.50"),
    Decimal("0.05"),
    "7",
    "7.5",
    "abc",
    1e12,
    12345.678,
]


@pytest.mark.parametrize("value", VALUES, ids=[repr(v) for v in VALUES])
def test_trim_float_matches_django_floatformat(value):
    assert trim_float(value) == str(floatformat(value, "-1"))


@pytest.mark.parametrize("value", VALUES, ids=[repr(v) for v in VALUES])
def test_one_place_matches_django_floatformat_1u(value):
    assert one_place(value) == str(floatformat(value, "1u"))
