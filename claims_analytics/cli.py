"""Command-line entry point.

Example:
    python -m claims_analytics \
        --pharmacies data/pharmacies --claims data/claims --reverts data/reverts \
        --output-dir output
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

from . import readers
from .aggregations import AVG_METHODS, additional_metrics, metrics_by_npi_ndc, most_prescribed_quantities, top_chains_by_ndc
from .pipeline import Dataset, build_dataset
from .report import render_report

log = logging.getLogger("claims_analytics")

OUTPUT_FILES = {
    "metrics": "metrics_by_npi_ndc.json",
    "top_chains": "top_chains_by_ndc.json",
    "quantities": "most_prescribed_quantity_by_ndc.json",
    "additional": "additional_metrics.json",
    "quality": "data_quality_report.json",
    "rejects": "rejected_records.jsonl",
    "report": "report.html",
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="claims_analytics", description="Pharmacy claims metrics.")
    p.add_argument("--pharmacies", nargs="+", required=True, metavar="DIR", help="directories with pharmacy files (.csv or .json)")
    p.add_argument("--claims", nargs="+", required=True, metavar="DIR", help="directories with claim event files (.json)")
    p.add_argument("--reverts", nargs="+", required=True, metavar="DIR", help="directories with revert event files (.json)")
    p.add_argument("--output-dir", default="output", help="where to write results (default: output)")
    p.add_argument("--workers", type=int, default=readers.default_workers(), help="parallel processes for parsing (default: CPU count)")
    p.add_argument("--avg-method", choices=AVG_METHODS, default="claim", help="how to average unit price (default: claim)")
    p.add_argument("--top-chains", type=int, default=2, help="chains per drug for goal 3 (default: 2)")
    p.add_argument("--top-quantities", type=int, default=5, help="quantities per drug for goal 4 (default: 5)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def load(args: argparse.Namespace) -> Dataset:
    pharmacy_paths = readers.discover_files(args.pharmacies, readers.PHARMACY_SUFFIXES)
    claim_paths = readers.discover_files(args.claims, readers.EVENT_SUFFIXES)
    revert_paths = readers.discover_files(args.reverts, readers.EVENT_SUFFIXES)
    log.info("found %d pharmacy, %d claim, %d revert files", len(pharmacy_paths), len(claim_paths), len(revert_paths))
    return build_dataset(
        readers.parse_files(pharmacy_paths, readers.parse_pharmacy_file, 1),  # small, rarely changes
        readers.parse_files(claim_paths, readers.parse_claims_file, args.workers),
        readers.parse_files(revert_paths, readers.parse_reverts_file, args.workers),
    )


def write_json(path: Path, data) -> None:
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=4)
        fh.write("\n")


def write_rejects(path: Path, ds: Dataset) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for r in ds.rejections:
            row = {"source": r.source, "index": r.index, "reason": r.reason, "record": r.record}
            fh.write(json.dumps(row, default=str) + "\n")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    start = time.perf_counter()

    ds = load(args)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    metrics = metrics_by_npi_ndc(ds, args.avg_method)
    top_chains = top_chains_by_ndc(ds, args.top_chains, args.avg_method)
    quantities = most_prescribed_quantities(ds, args.top_quantities)
    additional = additional_metrics(ds, args.avg_method)

    write_json(out / OUTPUT_FILES["metrics"], metrics)
    write_json(out / OUTPUT_FILES["top_chains"], top_chains)
    write_json(out / OUTPUT_FILES["quantities"], quantities)
    write_json(out / OUTPUT_FILES["additional"], additional)
    write_json(out / OUTPUT_FILES["quality"], ds.quality)
    write_rejects(out / OUTPUT_FILES["rejects"], ds)

    run_info = {
        "pharmacies": args.pharmacies,
        "claims": args.claims,
        "reverts": args.reverts,
        "average unit price method": args.avg_method,
    }
    html = render_report(metrics, top_chains, quantities, additional, ds.quality, ds.chains, run_info)
    (out / OUTPUT_FILES["report"]).write_text(html, encoding="utf-8")

    q = ds.quality
    log.info(
        "kept %d claims (%d reverted); rejected %d records; filtered %d claims from unknown pharmacies",
        q["claims"]["kept"],
        q["claims"]["reverted"],
        len(ds.rejections),
        q["claims"]["filtered_unknown_pharmacy"],
    )
    log.info("wrote results to %s in %.2fs", out.resolve(), time.perf_counter() - start)
    log.info("open the report: %s", (out / OUTPUT_FILES["report"]).resolve())
    return 0
