"""Typed records produced by validation.

Money and quantities are held as ``Decimal`` so sums and averages are exact;
rounding happens only when results are written out.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Pharmacy:
    npi: str
    chain: str


@dataclass(frozen=True, slots=True)
class Claim:
    id: str
    npi: str
    ndc: str
    quantity: Decimal
    price: Decimal  # total price for the fill (unit_price * quantity)
    timestamp: datetime

    @property
    def unit_price(self) -> Decimal:
        return self.price / self.quantity


@dataclass(frozen=True, slots=True)
class Revert:
    id: str
    claim_id: str
    timestamp: datetime


@dataclass(frozen=True, slots=True)
class Rejection:
    """A record that failed validation, kept for the reject log."""

    source: str  # file the record came from
    index: int  # position of the record in that file
    reason: str
    record: object
