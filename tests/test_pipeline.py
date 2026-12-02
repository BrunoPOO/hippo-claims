"""Goal 1: pharmacy filtering, duplicates and revert matching."""
from claims_analytics.pipeline import build_dataset
from tests.helpers import claims, pharmacies, raw_claim, raw_revert, reverts

PH = pharmacies({"1111111111": "health", "2222222222": "saint"})


def test_claims_from_unknown_pharmacies_are_filtered():
    ds = build_dataset(PH, claims(raw_claim(npi="1111111111"), raw_claim(npi="9999999999")), [])
    assert [c.npi for c in ds.claims] == ["1111111111"]
    assert ds.quality["claims"]["filtered_unknown_pharmacy"] == 1


def test_duplicate_claim_id_first_wins():
    a = raw_claim(id="0fdbb8bc-de7c-435c-bd5c-698a3b9b8bfb", price=13.0)
    b = {**a, "price": 99.0}
    ds = build_dataset(PH, claims(a, b), [])
    assert len(ds.claims) == 1 and float(ds.claims[0].price) == 13.0
    assert ds.quality["claims"]["duplicate_ids"] == 1


def test_conflicting_pharmacy_first_wins():
    ph = pharmacies({"1111111111": "health"}) + pharmacies({"1111111111": "saint"})
    ds = build_dataset(ph, [], [])
    assert ds.chains == {"1111111111": "health"}
    assert ds.quality["pharmacies"]["conflicting_chain_for_npi"] == 1


def test_revert_marks_claim_as_reverted():
    c = raw_claim()
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"])))
    assert ds.reverted == {c["id"]}


def test_duplicate_revert_id_counted_once():
    c = raw_claim()
    r = raw_revert(c["id"])
    ds = build_dataset(PH, claims(c), reverts(r, {**r, "timestamp": "2024-05-01T00:00:00"}))
    assert ds.reverted == {c["id"]}
    assert ds.quality["reverts"]["duplicate_ids"] == 1


def test_two_different_reverts_for_same_claim_count_once():
    c = raw_claim()
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"]), raw_revert(c["id"])))
    assert ds.reverted == {c["id"]}
    assert ds.quality["reverts"]["repeat_for_same_claim"] == 1


def test_orphan_revert_is_ignored_and_reported():
    ds = build_dataset(PH, claims(raw_claim()), reverts(raw_revert("3075a20a-fda2-4281-bc46-f38adf00507f")))
    assert ds.reverted == set()
    assert ds.quality["reverts"]["orphans"] == 1


def test_revert_for_filtered_claim_is_ignored_and_reported_separately():
    c = raw_claim(npi="9999999999")
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"])))
    assert ds.reverted == set()
    assert ds.quality["reverts"]["for_filtered_claims"] == 1
    assert ds.quality["reverts"]["orphans"] == 0


def test_revert_before_claim_is_applied_but_flagged():
    c = raw_claim(timestamp="2024-03-01T00:00:00")
    ds = build_dataset(PH, claims(c), reverts(raw_revert(c["id"], timestamp="2024-02-01T00:00:00")))
    assert ds.reverted == {c["id"]}
    assert ds.quality["reverts"]["timestamp_before_claim"] == 1
