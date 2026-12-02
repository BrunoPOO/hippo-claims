"""Goals 2, 3 and 4. Plain Python only: dicts, Counter and Decimal.

Average unit price has two possible definitions, chosen with ``avg_method``:
- "claim" (default): mean of each claim's unit price (price / quantity).
  Every claim counts equally.
- "quantity": sum(price) / sum(quantity). Weighted by units sold.
In the provided data, unit price is constant within each (npi, ndc), so both
give the same goal 2 result. They can differ in goal 3, where one chain has
several pharmacies.

Reverted claims count in ``fills`` and ``reverted`` but are left out of the
price metrics, because a revert invalidates the claim.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .pipeline import Dataset

AVG_METHODS = ("claim", "quantity")
TWO_PLACES = Decimal("0.01")


def to_money(value: Decimal | None) -> float | None:
    """Round half-up to 2 decimals for output (applied only at write time)."""
    if value is None:
        return None
    return float(value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


@dataclass
class _PriceAcc:
    """Running sums needed for either definition of average unit price."""

    n: int = 0
    unit_price_sum: Decimal = Decimal(0)
    price_sum: Decimal = Decimal(0)
    quantity_sum: Decimal = Decimal(0)

    def add(self, price: Decimal, quantity: Decimal) -> None:
        self.n += 1
        self.unit_price_sum += price / quantity
        self.price_sum += price
        self.quantity_sum += quantity

    def avg_unit_price(self, method: str) -> Decimal | None:
        if self.n == 0:
            return None
        if method == "claim":
            return self.unit_price_sum / self.n
        if method == "quantity":
            return self.price_sum / self.quantity_sum
        raise ValueError(f"unknown avg_method {method!r}; expected one of {AVG_METHODS}")


def metrics_by_npi_ndc(ds: Dataset, avg_method: str = "claim") -> list[dict]:
    """Goal 2: fills, reverted, avg_price (unit), total_price per (npi, ndc)."""
    fills: Counter = Counter()
    reverted: Counter = Counter()
    prices: dict[tuple[str, str], _PriceAcc] = defaultdict(_PriceAcc)
    for c in ds.claims:
        key = (c.npi, c.ndc)
        fills[key] += 1
        if ds.is_reverted(c):
            reverted[key] += 1
        else:
            prices[key].add(c.price, c.quantity)

    out = []
    for npi, ndc in sorted(fills):
        acc = prices.get((npi, ndc), _PriceAcc())
        out.append(
            {
                "npi": npi,
                "ndc": ndc,
                "fills": fills[(npi, ndc)],
                "reverted": reverted[(npi, ndc)],
                # null when every fill for this pair was reverted
                "avg_price": to_money(acc.avg_unit_price(avg_method)),
                "total_price": to_money(acc.price_sum),
            }
        )
    return out


def top_chains_by_ndc(ds: Dataset, top_n: int = 2, avg_method: str = "claim") -> list[dict]:
    """Goal 3: per drug, the ``top_n`` chains with the lowest avg unit price.

    Ties are broken by chain name so the output is stable.
    """
    acc: dict[str, dict[str, _PriceAcc]] = defaultdict(lambda: defaultdict(_PriceAcc))
    for c in ds.claims:
        if not ds.is_reverted(c):
            acc[c.ndc][ds.chains[c.npi]].add(c.price, c.quantity)

    out = []
    for ndc in sorted(acc):
        ranked = sorted(
            ((chain, a.avg_unit_price(avg_method)) for chain, a in acc[ndc].items()),
            key=lambda item: (item[1], item[0]),
        )
        out.append(
            {
                "ndc": ndc,
                "chain": [{"name": name, "avg_price": to_money(avg)} for name, avg in ranked[:top_n]],
            }
        )
    return out


def most_prescribed_quantities(ds: Dataset, top_n: int = 5) -> list[dict]:
    """Goal 4: per drug, the ``top_n`` most frequent quantities.

    Reverted claims are included: the drug was still prescribed in that
    quantity, even if the patient did not pick it up. Ordered by frequency
    (highest first), ties broken by smaller quantity. 10 and 10.0 are the
    same quantity.
    """
    counts: dict[str, Counter] = defaultdict(Counter)
    for c in ds.claims:
        counts[c.ndc][c.quantity] += 1

    out = []
    for ndc in sorted(counts):
        ranked = sorted(counts[ndc].items(), key=lambda item: (-item[1], item[0]))
        out.append(
            {
                "ndc": ndc,
                "most_prescribed_quantity": [float(q) for q, _ in ranked[:top_n]],
            }
        )
    return out
