"""The HTML report is rendered from the same objects as the JSON outputs."""
from claims_analytics.aggregations import (
    additional_metrics,
    metrics_by_npi_ndc,
    most_prescribed_quantities,
    top_chains_by_ndc,
)
from claims_analytics.pipeline import build_dataset
from claims_analytics.report import _bucket, _bucket_edges, render_report
from tests.helpers import claims, pharmacies, raw_claim, raw_revert, reverts


def _render(ds) -> str:
    return render_report(
        metrics_by_npi_ndc(ds), top_chains_by_ndc(ds), most_prescribed_quantities(ds),
        additional_metrics(ds), ds.quality, ds.chains, {"claims": ["data/claims"]},
    )


def test_report_contains_every_section_and_values():
    gone = raw_claim(npi="1111111111", quantity=1, price=50.0)
    rows = [raw_claim(npi="1111111111", quantity=10, price=13.0),
            raw_claim(npi="2222222222", quantity=8.5, price=17.0), gone]
    ds = build_dataset(pharmacies({"1111111111": "health", "2222222222": "saint"}),
                       claims(*rows), reverts(raw_revert(gone["id"])))
    html = _render(ds)
    assert html.startswith("<!DOCTYPE html>")
    for anchor in ('id="quality"', 'id="goal2"', 'id="goal3"', 'id="goal4"', 'id="extra"'):
        assert anchor in html
    assert "1.30" in html and "8.5" in html and "health" in html and "saint" in html
    assert "<script" not in html  # static, opens offline


def test_report_escapes_text_from_the_data():
    ds = build_dataset(pharmacies({"1111111111": "<script>alert(1)</script>"}),
                       claims(raw_claim(npi="1111111111")), [])
    html = _render(ds)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_report_renders_with_no_claims():
    ds = build_dataset(pharmacies({"1111111111": "health"}), [], [])
    html = _render(ds)
    assert "No prices to show" in html and "No reverts" in html


def test_log_scale_buckets_cover_the_range():
    edges = _bucket_edges([0.3, 884.6])
    assert _bucket(0.3, edges) == 0
    assert _bucket(884.6, edges) == len(edges)
    assert _bucket(1.3, edges) < _bucket(715.2, edges)
    assert _bucket_edges([5.0, 5.0]) == [5.0] * len(edges)  # a single price does not crash
