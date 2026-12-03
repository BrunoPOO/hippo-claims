"""End-to-end: CLI over real files, including bad ones, plus the provided data."""
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from claims_analytics.cli import OUTPUT_FILES, main
from tests.helpers import raw_claim, raw_revert

DATA = Path(__file__).resolve().parent.parent / "data"


def _write(path: Path, content) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _read(out: Path, key: str):
    return json.loads((out / OUTPUT_FILES[key]).read_text(encoding="utf-8"))


@pytest.mark.parametrize("workers", [1, 2])
def test_end_to_end_with_bad_files(tmp_path, workers):
    keep = raw_claim(npi="0987654321", quantity=10, price=13.0)
    gone = raw_claim(npi="0987654321", quantity=2, price=100.0)
    _write(tmp_path / "ph" / "p.csv", "chain,npi\nsaint,0987654321\n")
    _write(tmp_path / "cl" / "a.json", [keep, {**raw_claim(), "quantity": None}])
    _write(tmp_path / "cl" / "b.json", [gone, raw_claim(npi="5555555555")])
    _write(tmp_path / "cl" / "broken.json", "[{not json")
    _write(tmp_path / "cl" / "object.json", {"id": "x"})
    _write(tmp_path / "cl" / "ignored.txt", "not a json file")
    _write(tmp_path / "rv" / "r.json", [raw_revert(gone["id"]), raw_revert(keep["id"], timestamp="bad")])
    _write(tmp_path / "rv" / "empty.json", [])
    out = tmp_path / "out"

    rc = main(["--pharmacies", str(tmp_path / "ph"), "--claims", str(tmp_path / "cl"),
               "--reverts", str(tmp_path / "rv"), "--output-dir", str(out), "--workers", str(workers)])

    assert rc == 0
    assert _read(out, "metrics") == [{"npi": "0987654321", "ndc": "00002323401", "fills": 2,
                                      "reverted": 1, "avg_price": 1.3, "total_price": 13.0}]
    q = _read(out, "quality")
    assert {Path(f["path"]).name for f in q["unreadable_files"]} == {"broken.json", "object.json"}
    assert q["claims"]["rejected"] == {"missing_quantity": 1}
    assert q["claims"]["filtered_unknown_pharmacy"] == 1
    assert q["reverts"]["rejected"] == {"invalid_timestamp": 1}
    rejects = (out / OUTPUT_FILES["rejects"]).read_text(encoding="utf-8").splitlines()
    assert len(rejects) == 2
    assert (out / OUTPUT_FILES["additional"]).is_file()
    assert "Pharmacy claims report" in (out / OUTPUT_FILES["report"]).read_text(encoding="utf-8")


def test_missing_input_directory_fails_fast(tmp_path):
    with pytest.raises(NotADirectoryError):
        main(["--pharmacies", str(tmp_path / "nope"), "--claims", str(tmp_path),
              "--reverts", str(tmp_path), "--output-dir", str(tmp_path / "out")])


@pytest.mark.skipif(not DATA.is_dir(), reason="provided data not present")
def test_provided_data_invariants(tmp_path):
    """Run on the provided data and cross-check against an independent,
    deliberately naive recomputation straight from the raw files."""
    out = tmp_path / "out"
    main(["--pharmacies", str(DATA / "pharmacies"), "--claims", str(DATA / "claims"),
          "--reverts", str(DATA / "reverts"), "--output-dir", str(out), "--workers", "2"])
    metrics = _read(out, "metrics")
    quality = _read(out, "quality")

    # naive recomputation
    npis = {line.split(",")[1].strip()
            for f in (DATA / "pharmacies").glob("*.csv")
            for line in f.read_text().splitlines()[1:] if line.strip()}
    raw = [r for f in sorted((DATA / "claims").glob("*.json")) for r in json.loads(f.read_text())]
    good = {r["id"]: r for r in raw if r.get("quantity") and r["npi"] in npis}
    rev = {r["claim_id"] for f in (DATA / "reverts").glob("*.json") for r in json.loads(f.read_text())}
    rev &= good.keys()
    total = defaultdict(Decimal)
    for r in good.values():
        if r["id"] not in rev:
            total[(r["npi"], r["ndc"])] += Decimal(repr(r["price"]))

    assert sum(m["fills"] for m in metrics) == len(good) == quality["claims"]["kept"]
    assert sum(m["reverted"] for m in metrics) == len(rev) == quality["claims"]["reverted"]
    for m in metrics:
        assert m["total_price"] == float(total[(m["npi"], m["ndc"])].quantize(Decimal("0.01")))
    assert quality["claims"]["rejected"] == {"missing_quantity": 2, "non_positive_quantity": 1}
    assert quality["reverts"]["duplicate_ids"] == 3


def test_pharmacy_json_using_spec_field_id(tmp_path):
    """A pharmacy file written literally to the spec (`id`, not `npi`) still joins to claims."""
    c = raw_claim(npi="0987654321", quantity=10, price=13.0)
    _write(tmp_path / "ph" / "p.json", [{"id": "0987654321", "chain": "saint"}])
    _write(tmp_path / "cl" / "a.json", [c])
    _write(tmp_path / "rv" / "r.json", [])
    out = tmp_path / "out"
    main(["--pharmacies", str(tmp_path / "ph"), "--claims", str(tmp_path / "cl"),
          "--reverts", str(tmp_path / "rv"), "--output-dir", str(out), "--workers", "1"])
    assert _read(out, "metrics")[0]["fills"] == 1
    assert _read(out, "top_chains")[0]["chain"][0]["name"] == "saint"
