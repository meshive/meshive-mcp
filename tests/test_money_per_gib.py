"""Storage prices per GiB-month keep up to 4 decimals, like the console: with 2, $0.015 reads as $0.02."""
import pytest

from meshive_mcp import money


@pytest.mark.parametrize("value, expected", [
    (0.015, "$0.015"), ("0.0125", "$0.0125"), ("0.06000000", "$0.06"), ("0.10", "$0.10"), ("1", "$1.00"), (None, "-")])
def test_per_gib_keeps_sub_cent_prices_apart(value, expected):
    assert money.per_gib(value) == expected
