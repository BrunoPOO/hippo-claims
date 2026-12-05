"""File discovery and parsing.

Event files (claims, reverts) are JSON arrays. Pharmacy files may be CSV
(as in the provided data) or JSON arrays. Each file is parsed and validated
independently, so files can be processed in parallel across CPU cores.
A file that cannot be parsed at all is reported and skipped; it does not
stop the run.
"""
from __future__ import annotations

import csv
import json
import logging
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .models import Rejection
from .validation import validate_claim, validate_pharmacy, validate_revert

log = logging.getLogger(__name__)

EVENT_SUFFIXES = {".json"}
PHARMACY_SUFFIXES = {".csv", ".json"}


@dataclass
class FileResult:
    path: str
    records: list = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)
    error: str | None = None  # set when the whole file could not be read


def discover_files(directories: Iterable[str | Path], suffixes: set[str]) -> list[Path]:
    """All matching files in the given directories (non-recursive), sorted so
    runs are deterministic."""
    files: list[Path] = []
    for d in directories:
        d = Path(d)
        if not d.is_dir():
            raise NotADirectoryError(f"input directory not found: {d}")
        files.extend(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in suffixes)
    return sorted(files)


def _load_rows(path: Path) -> list:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError(f"expected a JSON array, got {type(data).__name__}")
    return data


def _parse_file(path: Path, validate: Callable) -> FileResult:
    result = FileResult(path.as_posix())
    try:
        rows = _load_rows(path)
    except (OSError, ValueError, UnicodeDecodeError, csv.Error) as exc:
        # json.JSONDecodeError is a ValueError
        result.error = f"{type(exc).__name__}: {exc}"
        return result
    for i, raw in enumerate(rows):
        out = validate(raw)
        if isinstance(out, str):
            result.rejections.append(Rejection(result.path, i, out, raw))
        else:
            result.records.append(out)
    return result


# Module-level functions so they can be pickled by ProcessPoolExecutor.
def parse_claims_file(path: Path) -> FileResult:
    return _parse_file(path, validate_claim)


def parse_reverts_file(path: Path) -> FileResult:
    return _parse_file(path, validate_revert)


def parse_pharmacy_file(path: Path) -> FileResult:
    return _parse_file(path, validate_pharmacy)


def parse_files(paths: list[Path], parser: Callable[[Path], FileResult], workers: int) -> list[FileResult]:
    """Parse files, in parallel processes when workers > 1.

    Results come back in the same order as ``paths``, so "first record wins"
    rules downstream stay deterministic.
    """
    workers = max(1, min(workers, len(paths)))
    if workers == 1:
        results = [parser(p) for p in paths]
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(parser, paths))
    for r in results:
        if r.error:
            log.warning("skipped unreadable file %s (%s)", r.path, r.error)
    return results


def default_workers() -> int:
    return os.cpu_count() or 1
