# Pharmacy claims analytics

[![tests](https://github.com/BrunoPOO/hippo-claims/actions/workflows/tests.yml/badge.svg)](https://github.com/BrunoPOO/hippo-claims/actions/workflows/tests.yml)

Reads pharmacies, claim events and revert events, cleans them, and produces:

| Goal | Output file |
|---|---|
| 2. Metrics per `npi` × `ndc` | `metrics_by_npi_ndc.json` |
| 3. Top 2 cheapest chains per drug | `top_chains_by_ndc.json` |
| 4. Most common quantities per drug | `most_prescribed_quantity_by_ndc.json` |
| Extra metrics (not required, see below) | `additional_metrics.json` |
| Data quality summary | `data_quality_report.json` |
| Every rejected record, with a reason | `rejected_records.jsonl` |
| **Everything above as one readable page** | **`report.html`** |

**To see the results without running anything,** look in
[`sample_output/`](sample_output/). It holds every output file produced from
the provided data. Download `report.html` and open it in a browser.

Pure Python 3.11+, **standard library only** (no pandas, Spark, etc.) for
all four goals. `pytest` is only needed to run the tests.

## Run it

```bash
python -m claims_analytics \
    --pharmacies data/pharmacies \
    --claims data/claims \
    --reverts data/reverts \
    --output-dir output
```

(The README's other examples use `output/`, which git ignores; `sample_output/`
is a committed copy of a run.)

No installation is needed: run it from the repository root. To install it
as a command instead, run `pip install .`, then use `claims-analytics` with the
same arguments.

Each of `--pharmacies`, `--claims` and `--reverts` takes **one or more
directories**. All `*.json` files are read (and `*.csv` for pharmacies).

Then open **`output/report.html`** in any browser. It is a single,
self-contained file with no scripts or external resources, so it works offline
and can be attached to an email. It is rebuilt on every run from the same
results as the JSON files, so the two always match. It contains:
- headline numbers;
- a data-quality breakdown of what was dropped and why;
- a heatmap of average unit price for every pharmacy × drug (Goal 2), plus
  the full table;
- tables for Goals 3 and 4;
- the additional metrics, including a revert-rate bar chart per pharmacy.

Options:

| Flag | Default | Meaning |
|---|---|---|
| `--output-dir` | `output` | where results go |
| `--workers` | CPU count | processes used to parse files in parallel |
| `--avg-method` | `claim` | `claim` = mean of per-claim unit prices; `quantity` = Σprice / Σquantity |
| `--top-chains` | `2` | chains per drug (goal 3) |
| `--top-quantities` | `5` | quantities per drug (goal 4) |

## Tests

```bash
pip install pytest
python -m pytest
```

Tests cover the validation rules, revert matching, hand-calculated metrics,
tie-breaking, rounding, an end-to-end CLI run over corrupt and
non-conforming files, and a cross-check of the real data against a
separate, naive recalculation.

GitHub Actions ([`.github/workflows/tests.yml`](.github/workflows/tests.yml))
runs on every push, on Linux with Python 3.11, 3.12 and 3.13. Each run:
- installs the package;
- runs the tests;
- runs the README command on the provided data;
- checks that `sample_output/` still matches a fresh run.

## Design

```
claims_analytics/
  validation.py    raw record -> typed record, or a rejection reason (pure functions)
  readers.py       find files, parse + validate each file (in parallel processes)
  pipeline.py      goal 1: pharmacy filter, de-duplication, revert matching
  aggregations.py  goals 2, 3, 4 and the additional metrics
  report.py        the HTML report (plain HTML/CSS, no dependencies)
  cli.py           arguments, orchestration, writing output
```

- **Validate at the edge.** Every record becomes either a typed object or a
  reason. Nothing downstream needs to handle bad data.
- **Never fail the run on bad data.** A bad record goes to the reject log, and
  an unreadable file is listed in the quality report and skipped. A missing
  input directory is a usage error, so the run stops right away.
- **Exact arithmetic.** Prices and quantities are `Decimal`, built from the
  float's shortest representation, so `0.1` stays `0.1`. Values are rounded
  half-up to 2 places only when written out.
- **Order-independent.** All claims are loaded before any revert is applied,
  so a revert that arrives before its claim still matches. Files are read
  in sorted order, so "first record wins" rules give the same result every run.
- **Parallelism.** Parsing and validating JSON is the CPU-heavy part, and each
  file is independent, so files are spread over a process pool (10 cores →
  `--workers 10`). The joins and aggregations need all the data together
  and run in a single pass in the main process.

## Assumptions

These are decisions where the exercise is unclear. Each is isolated in code
so it is easy to change.

**Validation (`validation.py`)**
- Required fields must be present and non-null. Extra fields are ignored.
- `id`/`claim_id` must be UUIDs, as the schema says.
- `npi`, `ndc` and `chain` must be non-empty **strings**. A numeric NPI or
  NDC has already lost its leading zeros (e.g. `0987654321`), so it is
  rejected rather than guessed at. Pharmacies are read as text for the same reason.
- `quantity` must be a finite number **> 0**. **Fractional values such as
  `8.5` are accepted.** The schema says integer, but ~11% of the data
  and the goal 4 example output use `8.5`. `10` and `10.0` are treated as
  the same quantity.
- `price` must be a finite number ≥ 0.
- Booleans are rejected, and so are numeric strings (`"15"`).
- Timestamps must be ISO 8601.

**Pharmacy key**
- The exercise's schema names the pharmacy key `id`, but the provided CSV
  header is `chain,npi`, and claims join on `npi`. Both column names are
  accepted as the pharmacy's NPI; if a row has both, `npi` wins. Without
  this, a file written literally to the spec would match no claims, and every
  output would come out empty.

**Goal 1 (`pipeline.py`)**
- "Only events from the Pharmacy dataset": claims whose `npi` isn't in the
  pharmacy files are dropped, and reverts of those claims are dropped too.
- Duplicate claim id: the first one wins. If an NPI is listed twice with
  different chains, the first wins and the conflict is reported.
- Reverts are de-duplicated by revert `id`. A claim reverted more than once
  counts as reverted once.
- A revert with an earlier timestamp than its claim is still applied, and is
  counted in the quality report.

**Goals 2–4 (`aggregations.py`)**
- `fills` = all valid claims. `reverted` = how many of them were reverted.
  `avg_price` and `total_price` use **only non-reverted claims**, because a
  revert invalidates the claim.
- `avg_price` is the average **unit** price (`price / quantity`), the mean
  over claims by default. If every fill for a pair was reverted,
  `avg_price` is `null` and `total_price` is `0`.
- Goal 3 ranks chains by average unit price, lowest first, using non-reverted
  claims. Ties are broken by chain name. A drug sold by only one chain lists only that chain.
- Goal 4 lists the 5 most frequent quantities, highest count first, with ties
  broken by smaller quantity. **Reverted claims are included**, because the drug
  was still prescribed in that quantity.

## Additional metrics

The exercise doesn't require these. They support its stated aim, to "spot
new opportunities or pharmacies that are performing poorly". They go in a
separate file so the required outputs keep exactly the requested format.
Like the goals, they use valid claims from known pharmacies only.

| Metric | What it is | Why it is useful |
|---|---|---|
| `revert_rate_by_pharmacy` / `revert_rate_by_chain` | reverted ÷ fills | Patients who leave without the drug may have found the price too high |
| `price_spread_by_ndc` | Cheapest and most expensive pharmacy for each drug (non-reverted claims), and how many times more the most expensive one charges | Shows where switching pharmacy saves the most |
| `revert_delay` | Hours from a claim to its first revert: min, median, max, and how many are negative | Checks the revert stream for sensible timing |

## Data findings

**Handled by the pipeline** (counts from `data_quality_report.json`):

- 17 pharmacies in 3 chains.
- 27,076 claims:
  - 3 rejected: 2 have no `quantity`, 1 has `quantity: 0`.
  - 4,085 dropped because their 3 NPIs (`2345678901`, `6789012345`,
    `0000000000`) aren't in the pharmacy file.
  - 22,988 kept, of which 260 were reverted.
- 308 reverts:
  - 3 are repeated revert ids. Each copy has a different timestamp, and
    one copy is stamped about 4 months before its claim.
  - 45 point to claims from unknown pharmacies.
  - 0 point to claims that don't exist.

**Other things worth knowing** (the pipeline doesn't change them, but they
affect how far the results can be trusted):

1. **The 3 rejected claims look planted.** They share the same NPI
   (`3333333333`), the same timestamp to the second, and the same price
   (159,228.0), across different drugs.
2. **Timestamps only fall on days 1–3 of each month.** 76% of claims are on
   day 1, and none come after day 3, from January to May 2024. Any analysis
   over time would be meaningless.
3. **Whether a quantity is written as an integer or a decimal depends on
   its value.** 1, 2, 15 and 45 always appear as integers; 10.0, 30.0,
   90.0, 180.0 and 8.5 always appear as decimals. The schema says integer.
   This looks like a side effect of how the data was generated, and is why
   10 and 10.0 must be treated as the same value.
4. **Prices aren't realistic.** Each pharmacy charges one fixed unit price
   per drug, chosen from the same 8 values (0.30 to 884.60) for all 10
   drugs. For every drug, the most expensive pharmacy charges about
   **2,950 times** more than the cheapest (`price_spread_by_ndc`).
5. **Reverts barely depend on price.** The revert rate is about 1.1% for
   every chain and 0.9–1.6% per pharmacy. It is 1.06% for fills under 3 per
   unit and 1.24% for fills over 600 per unit. Reverts seem to be random,
   so the revert rate can't reveal price sensitivity in this data.
6. **Revert delays vary widely.** The median is 3 hours, but the longest is
   about 120 days and one revert is stamped before its claim.
7. **`0000000000` and sequential NPIs such as `1234567890` look like
   placeholders**, not real pharmacy identifiers.

Because unit price is constant within each (npi, ndc), both `--avg-method`
options give identical goal 2 results. In goal 3 the averages differ
(each chain has several pharmacies), but the chain ranking is the same for
every drug in this data.

## Scaling further

The current version keeps the cleaned claims in memory (about 23k here).
For much larger inputs, the next steps would be:
- each worker returns **partial aggregates** (sums and counts by key) plus a
  `claim_id → key` index, instead of whole records;
- the main process merges the partial aggregates, then adjusts them for reverts;
- a streaming JSON parser (e.g. `ijson`) for files larger than memory.

The structure doesn't change: validate → filter → join reverts → aggregate.
