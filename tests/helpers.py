"""Small builders so tests read as data, not boilerplate."""
from __future__ import annotations

import uuid

from claims_analytics.readers import FileResult
from claims_analytics.validation import validate_claim, validate_pharmacy, validate_revert


def raw_claim(npi="1111111111", ndc="00002323401", quantity=10, price=13.0,
              timestamp="2024-01-01T10:00:00", id=None) -> dict:
    return {"id": id or str(uuid.uuid4()), "npi": npi, "ndc": ndc,
            "quantity": quantity, "price": price, "timestamp": timestamp}


def raw_revert(claim_id, timestamp="2024-01-02T10:00:00", id=None) -> dict:
    return {"id": id or str(uuid.uuid4()), "claim_id": claim_id, "timestamp": timestamp}


def _file(rows, validate) -> FileResult:
    fr = FileResult("test")
    for row in rows:
        out = validate(row)
        assert not isinstance(out, str), f"test fixture invalid: {out}: {row}"
        fr.records.append(out)
    return fr


def pharmacies(npi_to_chain: dict[str, str]) -> list[FileResult]:
    rows = [{"npi": npi, "chain": chain} for npi, chain in npi_to_chain.items()]
    return [_file(rows, validate_pharmacy)]


def claims(*rows) -> list[FileResult]:
    return [_file(rows, validate_claim)]


def reverts(*rows) -> list[FileResult]:
    return [_file(rows, validate_revert)]
