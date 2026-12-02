"""Goals 2-4 on small hand-checked datasets."""
import pytest

from claims_analytics.aggregations import (
    metrics_by_npi_ndc,
    most_prescribed_quantities,
    to_money,
    top_chains_by_ndc,
)
from claims_analytics.pipeline import build_dataset
from tests.helpers import claims, pharmacies, raw_claim, raw_revert, reverts

A, B, C = "1111111111", "2222222222", "3333333333"
PH = pharmacies({A: "health", B: "saint", C: "saint"})
DRUG = "00002323401"


# ---------- goal 2 ----------

def test_metrics_hand_calculated():
    rows = [
        raw_claim(npi=A, quantity=10, price=13.0),   # unit 1.3
        raw_claim(npi=A, quantity=2, price=3.0),     # unit 1.5
        raw_claim(npi=A, quantity=8.5, price=17.0),  # unit 2.0
    ]
    ds = build_dataset(PH, claims(*rows), [])
    [m] = metrics_by_npi_ndc(ds)
    assert m == {"npi": A, "ndc": DRUG, "fills": 3, "reverted": 0,
                 "avg_price": 1.6, "total_price": 33.0}


def test_reverted_claims_counted_but_excluded_from_prices():
    keep = raw_claim(npi=A, quantity=10, price=13.0)
    gone = raw_claim(npi=A, quantity=1, price=500.0)
    ds = build_dataset(PH, claims(keep, gone), reverts(raw_revert(gone["id"])))
    [m] = metrics_by_npi_ndc(ds)
    assert (m["fills"], m["reverted"], m["avg_price"], m["total_price"]) == (2, 1, 1.3, 13.0)


def test_all_fills_reverted_gives_null_avg_and_zero_total():
    c = raw_claim(npi=A)
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"])))
    [m] = metrics_by_npi_ndc(ds)
    assert (m["fills"], m["reverted"], m["avg_price"], m["total_price"]) == (1, 1, None, 0.0)


def test_avg_methods_differ_when_unit_prices_vary():
    rows = [raw_claim(npi=A, quantity=1, price=10.0),     # unit 10
            raw_claim(npi=A, quantity=9, price=9.0)]      # unit 1
    ds = build_dataset(PH, claims(*rows), [])
    assert metrics_by_npi_ndc(ds, "claim")[0]["avg_price"] == 5.5       # (10 + 1) / 2
    assert metrics_by_npi_ndc(ds, "quantity")[0]["avg_price"] == 1.9    # 19 / 10


def test_unknown_avg_method_raises():
    ds = build_dataset(PH, claims(raw_claim(npi=A)), [])
    with pytest.raises(ValueError):
        metrics_by_npi_ndc(ds, "median")


def test_output_sorted_by_npi_then_ndc():
    rows = [raw_claim(npi=B, ndc="2"), raw_claim(npi=A, ndc="9"), raw_claim(npi=A, ndc="1")]
    ds = build_dataset(PH, claims(*rows), [])
    assert [(m["npi"], m["ndc"]) for m in metrics_by_npi_ndc(ds)] == [(A, "1"), (A, "9"), (B, "2")]


def test_rounding_is_half_up_and_only_at_output():
    from decimal import Decimal
    assert to_money(Decimal("2.675")) == 2.68  # float round(2.675, 2) gives 2.67
    assert to_money(Decimal("1") / Decimal("3")) == 0.33
    # 0.1 + 0.2 summed as floats would be 0.30000000000000004
    rows = [raw_claim(npi=A, quantity=1, price=0.1), raw_claim(npi=A, quantity=1, price=0.2)]
    ds = build_dataset(PH, claims(*rows), [])
    assert metrics_by_npi_ndc(ds)[0]["total_price"] == 0.3


# ---------- goal 3 ----------

def test_top_chains_lowest_avg_first_and_chain_combines_its_pharmacies():
    rows = [
        raw_claim(npi=A, quantity=1, price=5.0),   # health: 5
        raw_claim(npi=B, quantity=1, price=2.0),   # saint (two pharmacies): (2 + 4) / 2 = 3
        raw_claim(npi=C, quantity=1, price=4.0),
    ]
    ds = build_dataset(PH, claims(*rows), [])
    assert top_chains_by_ndc(ds) == [
        {"ndc": DRUG, "chain": [{"name": "saint", "avg_price": 3.0}, {"name": "health", "avg_price": 5.0}]}
    ]


def test_top_chains_limit_ties_and_single_chain():
    ph = pharmacies({A: "health", B: "saint", C: "doctor"})
    rows = [raw_claim(npi=n, quantity=1, price=1.0) for n in (A, B, C)]
    rows.append(raw_claim(npi=A, ndc="only-one", quantity=1, price=1.0))
    ds = build_dataset(ph, claims(*rows), [])
    out = {r["ndc"]: [c["name"] for c in r["chain"]] for r in top_chains_by_ndc(ds)}
    assert out[DRUG] == ["doctor", "health"]  # three-way tie -> alphabetical, top 2
    assert out["only-one"] == ["health"]


def test_top_chains_ignore_reverted_claims():
    cheap = raw_claim(npi=B, quantity=1, price=1.0)
    rows = [raw_claim(npi=A, quantity=1, price=5.0), cheap]
    ds = build_dataset(PH, claims(*rows), reverts(raw_revert(cheap["id"])))
    assert top_chains_by_ndc(ds)[0]["chain"] == [{"name": "health", "avg_price": 5.0}]


# ---------- goal 4 ----------

def test_most_prescribed_quantity_by_frequency_then_value():
    qs = [8.5, 8.5, 8.5, 10, 10.0, 30.0, 30.0, 1, 2, 45, 90.0]
    ds = build_dataset(PH, claims(*[raw_claim(npi=A, quantity=q) for q in qs]), [])
    [r] = most_prescribed_quantities(ds)
    # 8.5 x3; 10 and 10.0 merged x2; 30 x2; then singles by value: 1, 2
    assert r == {"ndc": DRUG, "most_prescribed_quantity": [8.5, 10.0, 30.0, 1.0, 2.0]}


def test_most_prescribed_includes_reverted_and_handles_few_values():
    c = raw_claim(npi=A, quantity=90)
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"])))
    assert most_prescribed_quantities(ds)[0]["most_prescribed_quantity"] == [90.0]
