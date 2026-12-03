from decimal import Decimal

import pytest

from claims_analytics.models import Claim, Revert
from claims_analytics.validation import validate_claim, validate_pharmacy, validate_revert
from tests.helpers import raw_claim, raw_revert


def test_valid_claim_is_typed():
    c = validate_claim(raw_claim(quantity=10, price=13.0))
    assert isinstance(c, Claim)
    assert c.quantity == Decimal("10") and c.price == Decimal("13.0")
    assert c.unit_price == Decimal("1.3")


@pytest.mark.parametrize("quantity", [8.5, 10, 10.0])
def test_fractional_and_float_quantities_are_accepted(quantity):
    assert isinstance(validate_claim(raw_claim(quantity=quantity)), Claim)


def test_price_zero_is_allowed():
    assert isinstance(validate_claim(raw_claim(price=0.0)), Claim)


def test_extra_fields_are_ignored():
    assert isinstance(validate_claim({**raw_claim(), "extra": 1}), Claim)


def test_float_price_converted_without_binary_noise():
    # Decimal(0.1) would be 0.1000000000000000055...; we want exactly 0.1
    assert validate_claim(raw_claim(price=0.1)).price == Decimal("0.1")


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"id": None}, "missing_id"),
        ({"npi": None}, "missing_npi"),
        ({"quantity": None}, "missing_quantity"),
        ({"id": "not-a-uuid"}, "invalid_id"),
        ({"npi": ""}, "invalid_npi"),
        ({"npi": 1234567890}, "invalid_npi"),  # numeric npi: leading zeros may be lost
        ({"ndc": 2323401}, "invalid_ndc"),
        ({"quantity": "15"}, "invalid_quantity"),  # numeric string
        ({"quantity": True}, "invalid_quantity"),  # bool is an int in Python
        ({"quantity": float("nan")}, "invalid_quantity"),
        ({"quantity": float("inf")}, "invalid_quantity"),
        ({"quantity": 0}, "non_positive_quantity"),
        ({"quantity": -1}, "non_positive_quantity"),
        ({"price": "13.0"}, "invalid_price"),
        ({"price": -0.01}, "negative_price"),
        ({"timestamp": "yesterday"}, "invalid_timestamp"),
        ({"timestamp": 1704067200}, "invalid_timestamp"),
    ],
)
def test_invalid_claims_are_rejected_with_reason(change, reason):
    assert validate_claim({**raw_claim(), **change}) == reason


def test_claim_missing_key_entirely():
    raw = raw_claim()
    del raw["quantity"]
    assert validate_claim(raw) == "missing_quantity"


@pytest.mark.parametrize("raw", [[], "x", None, 1])
def test_non_object_records(raw):
    assert validate_claim(raw) == "not_an_object"
    assert validate_revert(raw) == "not_an_object"


def test_revert_validation():
    ok = raw_revert("3075a20a-fda2-4281-bc46-f38adf00507f")
    assert isinstance(validate_revert(ok), Revert)
    assert validate_revert({**ok, "claim_id": "x"}) == "invalid_claim_id"
    assert validate_revert({**ok, "timestamp": None}) == "missing_timestamp"


def test_pharmacy_validation_keeps_leading_zeros_and_strips_whitespace():
    p = validate_pharmacy({"npi": " 0987654321", "chain": "saint "})
    assert (p.npi, p.chain) == ("0987654321", "saint")
    assert validate_pharmacy({"npi": "", "chain": "saint"}) == "invalid_npi"
    assert validate_pharmacy({"npi": "1", "chain": None}) == "missing_chain"


def test_pharmacy_accepts_spec_field_id_as_npi():
    # the exercise's schema says `id`; the provided CSV says `npi`
    p = validate_pharmacy({"id": "0987654321", "chain": "saint"})
    assert (p.npi, p.chain) == ("0987654321", "saint")


def test_pharmacy_npi_wins_over_id():
    p = validate_pharmacy({"npi": "1111111111", "id": "2222222222", "chain": "health"})
    assert p.npi == "1111111111"


def test_pharmacy_with_neither_npi_nor_id_is_rejected():
    assert validate_pharmacy({"chain": "health"}) == "missing_npi"
