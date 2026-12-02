"""Goal 1: turn parsed files into one clean, de-duplicated dataset.

Steps, in order:
1. Pharmacies -> map npi -> chain. If an NPI is listed twice, the first
   entry wins and the conflict is reported.
2. Claims -> keep only claims whose npi is in the pharmacy dataset.
   Duplicate claim ids: the first one wins (files are read in sorted order).
3. Reverts -> de-duplicated by revert id, then matched to kept claims.
   All claims are loaded before any revert is applied, so the result does
   not depend on the order events arrive in. A claim reverted more than
   once counts as reverted once. A revert stamped before its claim is still
   applied but is counted in the data-quality report.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from .models import Claim, Rejection
from .readers import FileResult


@dataclass
class Dataset:
    chains: dict[str, str]  # npi -> chain
    claims: list[Claim]  # valid claims from known pharmacies
    reverted: set[str]  # ids of claims in `claims` that were reverted
    rejections: list[Rejection] = field(default_factory=list)
    revert_times: dict[str, datetime] = field(default_factory=dict)  # claim id -> first applied revert
    quality: dict = field(default_factory=dict)

    def is_reverted(self, claim: Claim) -> bool:
        return claim.id in self.reverted


def _rejection_counts(results: list[FileResult]) -> dict:
    return dict(sorted(Counter(r.reason for fr in results for r in fr.rejections).items()))


def build_dataset(
    pharmacy_files: list[FileResult],
    claim_files: list[FileResult],
    revert_files: list[FileResult],
) -> Dataset:
    # 1. Pharmacies
    chains: dict[str, str] = {}
    pharmacy_conflicts = 0
    pharmacy_duplicates = 0
    for fr in pharmacy_files:
        for p in fr.records:
            if p.npi not in chains:
                chains[p.npi] = p.chain
            elif chains[p.npi] == p.chain:
                pharmacy_duplicates += 1
            else:
                pharmacy_conflicts += 1

    # 2. Claims
    claims: dict[str, Claim] = {}
    filtered_ids: set[str] = set()  # valid claims from pharmacies not in the dataset
    duplicate_claims = 0
    for fr in claim_files:
        for c in fr.records:
            if c.npi not in chains:
                filtered_ids.add(c.id)
            elif c.id in claims:
                duplicate_claims += 1
            else:
                claims[c.id] = c

    # 3. Reverts
    seen_reverts: set[str] = set()
    reverted: set[str] = set()
    revert_times: dict[str, datetime] = {}
    duplicate_reverts = 0
    reverts_for_filtered_claims = 0
    orphan_reverts = 0
    repeat_reverts_same_claim = 0
    reverts_before_claim = 0
    for fr in revert_files:
        for r in fr.records:
            if r.id in seen_reverts:
                duplicate_reverts += 1
                continue
            seen_reverts.add(r.id)
            claim = claims.get(r.claim_id)
            if claim is None:
                if r.claim_id in filtered_ids:
                    reverts_for_filtered_claims += 1
                else:
                    orphan_reverts += 1
                continue
            if r.timestamp < claim.timestamp:
                reverts_before_claim += 1
            if r.claim_id in reverted:
                repeat_reverts_same_claim += 1
            else:
                revert_times[r.claim_id] = r.timestamp
            reverted.add(r.claim_id)

    all_files = pharmacy_files + claim_files + revert_files
    quality = {
        "unreadable_files": [{"path": f.path, "error": f.error} for f in all_files if f.error],
        "pharmacies": {
            "valid": len(chains),
            "rejected": _rejection_counts(pharmacy_files),
            "duplicate_rows": pharmacy_duplicates,
            "conflicting_chain_for_npi": pharmacy_conflicts,
        },
        "claims": {
            "valid_records": sum(len(f.records) for f in claim_files),
            "rejected": _rejection_counts(claim_files),
            "filtered_unknown_pharmacy": len(filtered_ids),
            "duplicate_ids": duplicate_claims,
            "kept": len(claims),
            "reverted": len(reverted),
        },
        "reverts": {
            "valid_records": sum(len(f.records) for f in revert_files),
            "rejected": _rejection_counts(revert_files),
            "duplicate_ids": duplicate_reverts,
            "for_filtered_claims": reverts_for_filtered_claims,
            "orphans": orphan_reverts,
            "repeat_for_same_claim": repeat_reverts_same_claim,
            "timestamp_before_claim": reverts_before_claim,
        },
    }
    rejections = [r for f in all_files for r in f.rejections]
    return Dataset(
        chains=chains,
        claims=list(claims.values()),
        reverted=reverted,
        rejections=rejections,
        quality=quality,
        revert_times=revert_times,
    )
