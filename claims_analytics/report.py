"""A single self-contained HTML report, rebuilt on every run.

It is built from the same Python objects that are written to the JSON
outputs, so the report and the files always agree. Standard library only:
no JavaScript, no external CSS, fonts or images, so it opens offline by
double-clicking it.
"""
from __future__ import annotations

import math
from datetime import datetime
from html import escape

# Sequential blue ramp, light -> dark (one hue for magnitude).
RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DARK_TEXT_FROM = 3  # ramp index from which cell text turns white

CSS = """
:root { color-scheme: light; --bg:#ffffff; --panel:#f6f7f9; --line:#e3e5e8; --text:#191919;
        --muted:#666666; --bar:#257de0; --track:#e8eef6; }
@media (prefers-color-scheme: dark) {
  :root { color-scheme: dark; --bg:#191919; --panel:#222326; --line:#34363a; --text:#efefef;
          --muted:#9c9c9c; --bar:#338ced; --track:#2a3340; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width:1180px; margin:0 auto; padding:32px 24px 64px; }
h1 { font-size:26px; margin:0 0 4px; }
h2 { font-size:19px; margin:40px 0 4px; padding-top:8px; border-top:1px solid var(--line); }
h3 { font-size:15px; margin:20px 0 6px; }
p.note, .muted { color:var(--muted); }
p.note { margin:0 0 12px; max-width:80ch; }
nav { margin:12px 0 0; display:flex; flex-wrap:wrap; gap:6px 16px; }
nav a { color:var(--muted); }
.kpis { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:10px; margin:20px 0 0; }
.kpi { background:var(--panel); border-radius:8px; padding:12px 14px; }
.kpi .v { font-size:24px; font-weight:600; font-variant-numeric:tabular-nums; }
.kpi .l { color:var(--muted); font-size:12px; }
table { border-collapse:collapse; font-variant-numeric:tabular-nums; }
th, td { padding:5px 10px; text-align:left; border-bottom:1px solid var(--line); }
th { font-weight:600; font-size:12px; color:var(--muted); }
td.n, th.n { text-align:right; }
.wrap { overflow-x:auto; }
.grid2 { display:grid; grid-template-columns:repeat(auto-fit, minmax(320px, 1fr)); gap:8px 32px; }
.heat td.c { text-align:right; min-width:64px; border:2px solid var(--bg); font-size:12px; }
.heat th.d { writing-mode:vertical-rl; transform:rotate(180deg); white-space:nowrap; font-weight:500; }
.legend { display:flex; flex-wrap:wrap; gap:4px 12px; margin:8px 0; font-size:12px; color:var(--muted); }
.legend span.sw { display:inline-block; width:14px; height:14px; border-radius:3px; vertical-align:-3px; margin-right:4px; }
.bars td:nth-child(2) { width:240px; min-width:120px; }
.bar { height:10px; background:var(--track); border-radius:4px; }
.bar > div { height:10px; background:var(--bar); border-radius:4px; }
details { margin:12px 0; }
summary { cursor:pointer; color:var(--muted); }
footer { margin-top:48px; color:var(--muted); font-size:12px; }
"""


def _e(value) -> str:
    return escape(str(value))


def _num(value, digits: int = 2) -> str:
    if value is None:
        return "–"
    return f"{value:,.{digits}f}"


def _int(value) -> str:
    return f"{value:,}"


def _qty(q: float) -> str:
    return f"{q:g}"


def _table(headers: list[str], rows: list[list[str]], numeric: set[int] = frozenset(), cls: str = "") -> str:
    head = "".join(f'<th class="n">{_e(h)}</th>' if i in numeric else f"<th>{_e(h)}</th>"
                   for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(f'<td class="n">{c}</td>' if i in numeric else f"<td>{c}</td>"
                         for i, c in enumerate(row)) + "</tr>"
        for row in rows
    )
    return f'<div class="wrap"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _kpi(value: str, label: str) -> str:
    return f'<div class="kpi"><div class="v">{value}</div><div class="l">{_e(label)}</div></div>'


def _bucket_edges(values: list[float]) -> list[float]:
    """Equal-width bins on a log scale: prices span 0.30 to 884.60."""
    lo, hi = min(values), max(values)
    if lo <= 0 or lo == hi:
        return [lo] * (len(RAMP) - 1)
    step = (math.log(hi) - math.log(lo)) / len(RAMP)
    return [math.exp(math.log(lo) + step * i) for i in range(1, len(RAMP))]


def _bucket(value: float, edges: list[float]) -> int:
    return sum(1 for e in edges if value >= e)


# ---------- sections ----------

def _overview(quality: dict, metrics: list[dict]) -> str:
    c, r = quality["claims"], quality["reverts"]
    read = c["valid_records"] + sum(c["rejected"].values())
    rate = c["reverted"] / c["kept"] * 100 if c["kept"] else 0
    drugs = len({m["ndc"] for m in metrics})
    tiles = [
        _kpi(_int(read), "claims read"),
        _kpi(_int(sum(c["rejected"].values())), "claims rejected (invalid)"),
        _kpi(_int(c["filtered_unknown_pharmacy"]), "claims from unknown pharmacies"),
        _kpi(_int(c["kept"]), "claims analysed"),
        _kpi(f"{_int(c['reverted'])} <span class='muted' style='font-size:14px'>({rate:.1f}%)</span>",
             "claims reverted"),
        _kpi(_int(quality["pharmacies"]["valid"]), "pharmacies"),
        _kpi(_int(drugs), "drugs"),
        _kpi(_int(r["valid_records"]), "revert events read"),
    ]
    return f'<div class="kpis">{"".join(tiles)}</div>'


def _quality(quality: dict) -> str:
    c, r, p = quality["claims"], quality["reverts"], quality["pharmacies"]
    rejected = sum(c["rejected"].values())
    funnel = _table(
        ["Claims", "Count"],
        [
            ["Read from files", _int(c["valid_records"] + rejected)],
            ["− rejected by validation", _int(rejected)],
            ["− from pharmacies not in the pharmacy file", _int(c["filtered_unknown_pharmacy"])],
            ["− duplicate claim ids", _int(c["duplicate_ids"])],
            ["<b>= analysed</b>", f"<b>{_int(c['kept'])}</b>"],
            ["of which reverted", _int(c["reverted"])],
        ],
        numeric={1},
    )
    reverts = _table(
        ["Revert events", "Count"],
        [
            ["Read from files", _int(r["valid_records"] + sum(r["rejected"].values()))],
            ["Rejected by validation", _int(sum(r["rejected"].values()))],
            ["Duplicate revert ids (counted once)", _int(r["duplicate_ids"])],
            ["For claims from unknown pharmacies (dropped)", _int(r["for_filtered_claims"])],
            ["For claims that don't exist (dropped)", _int(r["orphans"])],
            ["Second revert of an already-reverted claim", _int(r["repeat_for_same_claim"])],
            ["Stamped before their claim (applied, flagged)", _int(r["timestamp_before_claim"])],
        ],
        numeric={1},
    )
    reasons = [[_e(f"claim: {k}"), _int(v)] for k, v in c["rejected"].items()]
    reasons += [[_e(f"revert: {k}"), _int(v)] for k, v in r["rejected"].items()]
    reasons += [[_e(f"pharmacy: {k}"), _int(v)] for k, v in p["rejected"].items()]
    reasons_html = (_table(["Rejection reason", "Records"], reasons, numeric={1}) if reasons
                    else '<p class="muted">No records were rejected.</p>')
    files = quality["unreadable_files"]
    files_html = (_table(["Unreadable file (skipped)", "Error"], [[_e(f["path"]), _e(f["error"])] for f in files])
                  if files else '<p class="muted">All input files were readable.</p>')
    pharm = ""
    if p["conflicting_chain_for_npi"] or p["duplicate_rows"]:
        pharm = (f'<p class="note">Pharmacy file: {p["duplicate_rows"]} duplicate rows, '
                 f'{p["conflicting_chain_for_npi"]} NPIs listed under two chains (first one kept).</p>')
    return (
        '<h2 id="quality">Data quality</h2>'
        '<p class="note">What was dropped or flagged before the metrics were calculated. '
        'Every rejected record, with its reason, is in <code>rejected_records.jsonl</code>.</p>'
        f'<div class="grid2"><div>{funnel}</div><div>{reverts}</div></div>'
        f'<div class="grid2"><div><h3>Rejection reasons</h3>{reasons_html}</div>'
        f'<div><h3>Files</h3>{files_html}</div></div>{pharm}'
    )


def _heatmap(metrics: list[dict], chains: dict[str, str]) -> str:
    npis = sorted({m["npi"] for m in metrics}, key=lambda n: (chains.get(n, ""), n))
    ndcs = sorted({m["ndc"] for m in metrics})
    cell = {(m["npi"], m["ndc"]): m for m in metrics}
    values = [m["avg_price"] for m in metrics if m["avg_price"] is not None]
    if not values:
        return '<p class="muted">No prices to show.</p>'
    edges = _bucket_edges(values)

    head = "<th>Pharmacy (chain)</th>" + "".join(f'<th class="d">{_e(d)}</th>' for d in ndcs)
    rows = []
    for npi in npis:
        tds = []
        for ndc in ndcs:
            m = cell.get((npi, ndc))
            if m is None or m["avg_price"] is None:
                tds.append('<td class="c muted">–</td>')
                continue
            b = _bucket(m["avg_price"], edges)
            fg = "#ffffff" if b >= DARK_TEXT_FROM else "#191919"
            tip = (f"{npi} ({chains.get(npi, '?')}) · drug {ndc}\navg unit price {_num(m['avg_price'])}"
                   f"\nfills {m['fills']}, reverted {m['reverted']}, total {_num(m['total_price'])}")
            tds.append(f'<td class="c" style="background:{RAMP[b]};color:{fg}" title="{_e(tip)}">'
                       f'{_num(m["avg_price"])}</td>')
        rows.append(f"<tr><td>{_e(npi)} <span class='muted'>({_e(chains.get(npi, '?'))})</span></td>{''.join(tds)}</tr>")

    bounds = [min(values)] + edges + [max(values)]
    legend = "".join(
        f'<span><span class="sw" style="background:{RAMP[i]}"></span>{_num(bounds[i])}–{_num(bounds[i + 1])}</span>'
        for i in range(len(RAMP))
    )
    return (f'<div class="legend">Average unit price (log scale): {legend}</div>'
            f'<div class="wrap"><table class="heat"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _goal2(metrics: list[dict], chains: dict[str, str]) -> str:
    rows = [[_e(m["npi"]), _e(chains.get(m["npi"], "?")), _e(m["ndc"]), _int(m["fills"]), _int(m["reverted"]),
             _num(m["avg_price"]), _num(m["total_price"])] for m in metrics]
    table = _table(["NPI", "Chain", "Drug (NDC)", "Fills", "Reverted", "Avg unit price", "Total price"],
                   rows, numeric={3, 4, 5, 6})
    return (
        '<h2 id="goal2">Goal 2 · Metrics per pharmacy and drug</h2>'
        '<p class="note">Average unit price for every pharmacy × drug pair, excluding reverted claims. '
        'Hover a cell for fills, reverts and total price. Darker means more expensive.</p>'
        f'{_heatmap(metrics, chains)}'
        f'<details><summary>Show all {len(metrics)} rows as a table</summary>{table}</details>'
    )


def _goal3(top_chains: list[dict]) -> str:
    n = max((len(r["chain"]) for r in top_chains), default=0)
    headers = ["Drug (NDC)"]
    for i in range(n):
        headers += [f"#{i + 1} chain", "Avg unit price"]
    rows = []
    for r in top_chains:
        row = [_e(r["ndc"])]
        for i in range(n):
            if i < len(r["chain"]):
                row += [f"<b>{_e(r['chain'][i]['name'])}</b>", _num(r["chain"][i]["avg_price"])]
            else:
                row += ["–", "–"]
        rows.append(row)
    return (
        '<h2 id="goal3">Goal 3 · Cheapest chains per drug</h2>'
        '<p class="note">The chains with the lowest average unit price for each drug, cheapest first.</p>'
        + _table(headers, rows, numeric={i for i in range(2, len(headers), 2)})
    )


def _goal4(quantities: list[dict]) -> str:
    n = max((len(r["most_prescribed_quantity"]) for r in quantities), default=0)
    rows = [[_e(r["ndc"])] + [_qty(q) for q in r["most_prescribed_quantity"]]
            + ["–"] * (n - len(r["most_prescribed_quantity"])) for r in quantities]
    return (
        '<h2 id="goal4">Goal 4 · Most common quantities per drug</h2>'
        '<p class="note">Most frequently prescribed quantities, most common first (reverted claims included).</p>'
        + _table(["Drug (NDC)"] + [f"#{i + 1}" for i in range(n)], rows, numeric=set(range(1, n + 1)))
    )


def _extra(additional: dict) -> str:
    pharm = sorted(additional["revert_rate_by_pharmacy"], key=lambda r: (-r["revert_rate"], r["npi"]))
    top = max((r["revert_rate"] for r in pharm), default=0) or 1
    bar_rows = [
        [f"{_e(r['npi'])} <span class='muted'>({_e(r['chain'])})</span>",
         f'<div class="bar"><div style="width:{r["revert_rate"] / top * 100:.1f}%"></div></div>',
         f"{r['revert_rate'] * 100:.2f}%", f"{_int(r['reverted'])} / {_int(r['fills'])}"]
        for r in pharm
    ]
    chain_rows = [[f"<b>{_e(r['chain'])}</b>", _int(r["fills"]), _int(r["reverted"]), f"{r['revert_rate'] * 100:.2f}%"]
                  for r in additional["revert_rate_by_chain"]]
    spread_rows = [
        [_e(s["ndc"]), _int(s["pharmacies"]),
         f"{_e(s['cheapest']['npi'])} <span class='muted'>({_e(s['cheapest']['chain'])})</span>",
         _num(s["cheapest"]["avg_price"]),
         f"{_e(s['most_expensive']['npi'])} <span class='muted'>({_e(s['most_expensive']['chain'])})</span>",
         _num(s["most_expensive"]["avg_price"]),
         "–" if s["spread_ratio"] is None else f"{s['spread_ratio']:,.1f}×"]
        for s in additional["price_spread_by_ndc"]
    ]
    d = additional["revert_delay"]
    if d["reverts"]:
        delay = "".join([
            _kpi(_num(d["median_hours"], 1) + " h", "median time to revert"),
            _kpi(_num(d["min_hours"], 1) + " h", "shortest (negative = before the claim)"),
            _kpi(_num(d["max_hours"], 1) + " h", f"longest (≈ {d['max_hours'] / 24:,.0f} days)"),
            _kpi(_int(d["negative"]), "reverts stamped before their claim"),
        ])
        delay = f'<div class="kpis">{delay}</div>'
    else:
        delay = '<p class="muted">No reverts.</p>'
    return (
        '<h2 id="extra">Additional metrics</h2>'
        '<p class="note">Not required by the exercise; aimed at spotting pharmacies that perform poorly.</p>'
        '<h3>Revert rate by pharmacy</h3>'
        + _table(["Pharmacy (chain)", "", "Revert rate", "Reverted / fills"], bar_rows, numeric={2, 3}, cls="bars")
        + '<h3>Revert rate by chain</h3>'
        + _table(["Chain", "Fills", "Reverted", "Revert rate"], chain_rows, numeric={1, 2, 3})
        + '<h3>Price spread per drug</h3>'
        '<p class="note">Cheapest and most expensive pharmacy by average unit price, and how many times more '
        'the most expensive one charges.</p>'
        + _table(["Drug (NDC)", "Pharmacies", "Cheapest", "Avg", "Most expensive", "Avg", "Spread"],
                 spread_rows, numeric={1, 3, 5, 6})
        + '<h3>Time from claim to revert</h3>' + delay
    )


def render_report(
    metrics: list[dict],
    top_chains: list[dict],
    quantities: list[dict],
    additional: dict,
    quality: dict,
    chains: dict[str, str],
    run_info: dict,
) -> str:
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    inputs = "".join(f"<li>{_e(k)}: {_e(', '.join(v) if isinstance(v, list) else v)}</li>"
                     for k, v in run_info.items())
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pharmacy claims report</title>
<style>{CSS}</style>
</head>
<body>
<main>
<h1>Pharmacy claims report</h1>
<div class="muted">Generated {generated}. Rebuilt every time the pipeline runs.</div>
<nav><a href="#quality">Data quality</a><a href="#goal2">Goal 2 · Metrics</a><a href="#goal3">Goal 3 · Chains</a>
<a href="#goal4">Goal 4 · Quantities</a><a href="#extra">Additional metrics</a></nav>
{_overview(quality, metrics)}
{_quality(quality)}
{_goal2(metrics, chains)}
{_goal3(top_chains)}
{_goal4(quantities)}
{_extra(additional)}
<footer><b>Run settings</b><ul>{inputs}</ul></footer>
</main>
</body>
</html>
"""
