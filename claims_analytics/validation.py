"""Schema validation: raw parsed JSON/CSV values -> typed records or a reason.

Each ``validate_*`` function returns either a model instance or a string with
the rejection reason. They are pure functions so they are easy to unit test.

Rules (see README "Assumptions"):
- required fields must be present and non-null; extra fields are ignored;
- identifiers must be non-empty strings (a numeric NPI/NDC has already lost
  its leading zeros, so we reject it instead of guessing);
- ids must be UUIDs, as the schema states;
- quantity must be a finite number > 0. Fractional values (e.g. 8.5) are
  accepted even though the schema says integer: the sample data and the
  goal 4 example both contain them;
- price must be a finite number >= 0;
- booleans are rejected even though Python treats them as ints;
- numeric strings ("15") are rejected: the schema says number;
- timestamps must be ISO 8601.
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from .models import Claim, Pharmacy, Revert

CLAIM_FIELDS = ("id", "npi", "ndc", "quantity", "price", "timestamp")
REVERT_FIELDS = ("id", "claim_id", "timestamp")
PHARMACY_FIELDS = ("npi", "chain")


def _missing(raw: dict, fields: tuple[str, ...]) -> str | None:
    for f in fields:
        if raw.get(f) is None:
            return f"missing_{f}"
    return None


def _is_nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and v.strip() != ""


def _is_uuid(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    try:
        uuid.UUID(v)
    except ValueError:
        return False
    return True


def _as_number(v: Any) -> Decimal | None:
    """Return v as Decimal if it is a real, finite JSON number, else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    # repr() gives the shortest string that round-trips, so 0.1 -> Decimal("0.1")
    return Decimal(repr(v)) if isinstance(v, float) else Decimal(v)


def _as_timestamp(v: Any) -> datetime | None:
    if not isinstance(v, str):
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def validate_claim(raw: Any) -> Claim | str:
    if not isinstance(raw, dict):
        return "not_an_object"
    if reason := _missing(raw, CLAIM_FIELDS):
        return reason
    if not _is_uuid(raw["id"]):
        return "invalid_id"
    if not _is_nonempty_str(raw["npi"]):
        return "invalid_npi"
    if not _is_nonempty_str(raw["ndc"]):
        return "invalid_ndc"
    quantity = _as_number(raw["quantity"])
    if quantity is None:
        return "invalid_quantity"
    if quantity <= 0:
        return "non_positive_quantity"
    price = _as_number(raw["price"])
    if price is None:
        return "invalid_price"
    if price < 0:
        return "negative_price"
    ts = _as_timestamp(raw["timestamp"])
    if ts is None:
        return "invalid_timestamp"
    return Claim(raw["id"], raw["npi"], raw["ndc"], quantity, price, ts)


def validate_revert(raw: Any) -> Revert | str:
    if not isinstance(raw, dict):
        return "not_an_object"
    if reason := _missing(raw, REVERT_FIELDS):
        return reason
    if not _is_uuid(raw["id"]):
        return "invalid_id"
    if not _is_uuid(raw["claim_id"]):
        return "invalid_claim_id"
    ts = _as_timestamp(raw["timestamp"])
    if ts is None:
        return "invalid_timestamp"
    return Revert(raw["id"], raw["claim_id"], ts)


def validate_pharmacy(raw: Any) -> Pharmacy | str:
    """The exercise's schema names the pharmacy key `id`; the provided CSV
    header calls it `npi`, which is what claims join on. Both are accepted,
    and `npi` wins if a row has both."""
    if not isinstance(raw, dict):
        return "not_an_object"
    if raw.get("npi") is None and raw.get("id") is not None:
        raw = {**raw, "npi": raw["id"]}
    if reason := _missing(raw, PHARMACY_FIELDS):
        return reason
    if not _is_nonempty_str(raw["npi"]):
        return "invalid_npi"
    if not _is_nonempty_str(raw["chain"]):
        return "invalid_chain"
    return Pharmacy(raw["npi"].strip(), raw["chain"].strip())
