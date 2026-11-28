"""Engineering summary report generated from the selected result set (baseline or experiment).

Every number is read from generated outputs at the time of generation; nothing is hardcoded.
Outputs Markdown and a self-contained HTML file (print to PDF from a browser if needed).
"""
from __future__ import annotations

import datetime as dt
import html

import pandas as pd

from .data import ResultSet, project_metrics

LIMITATIONS = [
    "Hypothetical site, feeders and loads; no surveyed real-world geometry; local site grid with a notional origin.",
    "Feeder planning limit (50% of conductor ampacity) is an ASSUMED criterion - not a breaker rating; breaker ratings and protection settings are unknown/unverified.",
    "No protection coordination study has been carried out.",
    "Mechanical loading and strength factors are NESC-style PROXIES; CSA C22.3 No. 1 values are not verified; clearance screening uses a 6.0 m PLACEHOLDER.",
    "Pole class, anchor capacity and soil properties are assumed; guying is preliminary screening only.",
    "Costs are conceptual (public US/Canadian benchmarks converted to CAD plus illustrative allowances); no quotations; no AACE class claimed.",
    "Balanced (positive-sequence) power flow; BESS evaluated with a quasi-static hourly model.",
    "No utility, regulatory or professional-engineering review or approval. NOT FOR CONSTRUCTION.",
]


def _md_table(df: pd.DataFrame, fmt: dict | None = None) -> str:
    fmt = fmt or {}
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            f = fmt.get(c)
            if v is None or (isinstance(v, float) and v != v):
                cells.append("n/a")
            else:
                cells.append(f.format(v) if f and isinstance(v, (int, float)) else str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def build(rs: ResultSet) -> tuple[str, str]:
    m = project_metrics(rs)
    er = rs.econ_results()
    f = rs.feeders()
    sp = rs.spans()
    po = rs.poles()
    lcc = rs.csv("outputs/econ/lcc_summary.csv")
    feas = rs.csv("outputs/econ/feasibility_matrix.csv")
    y0 = rs.econ()["financial"]["analysis_start_year"]
    dec = er["decision"]
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    sel = f[f.scenario_id.isin(["S0", "S1", "S2", "S3", "ALT-A2", "ALT-C"])][
        ["scenario_id", "feeder", "I_head_A", "planning_limit_A", "loading_pct_of_planning_limit", "V_min_pu", "losses_kW"]]
    sel.columns = ["Scenario", "Feeder", "Head current (A)", "Planning limit (A)", "Loading (% of limit)", "Vmin (pu)", "Losses (kW)"]
    l2 = lcc[["strategy", "status", "PV_base", "EAC_base", "incremental_vs_ALT-C"]].copy()
    l2.columns = ["Strategy", "Gate status", "Lifecycle PV (CAD)", "EAC (CAD/yr)", "PV vs ALT-C (CAD)"]
    sc = rs.short_circuit()
    txl = rs.transformers_pf()
    br = rs.branches()
    vmin = f.V_min_pu.min()
    vbind = "Voltage is not the binding constraint (lowest feeder voltage {:.3f} pu, within the 0.95-1.05 pu planning band); the feeder-head current against the assumed planning limit is.".format(vmin) \
        if vmin >= 0.95 else f"Voltage IS a constraint in at least one scenario (lowest {vmin:.3f} pu, below 0.95 pu)."
    pv_pref = er["lcc"][dec["preferred"]]["PV"]
    fst = feas.set_index("strategy").status
    cheaper_excl = [k for k, v in er["lcc"].items() if v["PV"] < pv_pref and str(fst.get(k, "")).startswith("INFEASIBLE")]
    cheaper_cond = [k for k, v in er["lcc"].items() if v["PV"] < pv_pref and str(fst.get(k, "")).startswith("CONDITIONALLY")]
    flagged = po[po.further_assessment.astype(str) == "True"] if "further_assessment" in po else po.iloc[0:0]
    lines = [
        f"# Engineering summary report - {m['project_name']}",
        f"*{rs.label} - design basis revision {m['revision']} - generated {now} from model outputs.*  ",
        "**HYPOTHETICAL, PRELIMINARY, EDUCATIONAL - NOT FOR CONSTRUCTION. No professional-engineering review or approval.**",
        "",
        "## 1. Executive summary",
        f"Existing feeder F-12 carries {m['f12_S0_A']:.1f} A today. With the Cedar Ridge build-out "
        f"({m['homes']} homes, {m['dev_peak_MW']:.2f} MW development peak) it would carry {m['f12_S2_A']:.1f} A at year 10, "
        f"{m['f12_S2_pct']:.1f}% of the assumed {m['limit_A']:.1f} A planning limit; the limit is first exceeded in {m['need_year']}. "
        f"The preferred alternative is **{dec['preferred']}** - {dec['reason']}. "
        f"Its lifecycle present value is ${m['pv_pref'] / 1e6:.2f} M (real 2026 CAD) and the conceptual project schedule is {m['schedule_weeks']} weeks.",
        "",
        "## 2. Project background",
        f"A {m['v_kV']:g} kV extension from the end of F-12 supplies four subdivisions, a plaza, a school, an EV hub "
        f"({m['pv_MW']:g} MW PV and a {m['bess_MW']:g} MW / {m['bess_MWh']:g} MWh BESS in the design basis). Infrastructure in this "
        f"configuration: {m['n_poles']} poles, {m['n_spans']} spans ({m['oh_km']:.2f} km OH), {m['ug_km']:.2f} km UG cable route, "
        f"{m['n_tx']} transformers ({m['tx_kVA']:,.0f} kVA).",
        "",
        "## 3. Existing system constraints and development demand",
        _md_table(sel, {"Head current (A)": "{:.1f}", "Planning limit (A)": "{:.1f}", "Loading (% of limit)": "{:.1f}", "Vmin (pu)": "{:.3f}", "Losses (kW)": "{:.1f}"}),
        "",
        vbind,
        "",
        "## 4. Electrical analysis (pandapower load flow and IEC 60909 short circuit)",
        f"Lowest bus voltage across all scenarios {rs.buses().vm_pu.min():.3f} pu; {int(rs.buses().v_violation.astype(str).eq('True').sum())} bus-voltage flags. "
        f"Highest branch loading {br.loading_pct_ampacity.max():.1f}% of ampacity ({int(br.overload.astype(str).eq('True').sum())} overload flags); "
        f"highest transformer loading {txl.loading_pct.max():.1f}% of nameplate ({int(txl.overload.astype(str).eq('True').sum())} flags). "
        f"Maximum initial symmetrical short-circuit current {sc.ikss_kA.max():.2f} kA, minimum {sc.ikss_kA.min():.2f} kA (assumed source impedance). "
        f"Feeder-head losses in the preferred configuration: "
        f"{f[f.scenario_id == dec['preferred']].losses_kW.sum():.1f} kW." if (f.scenario_id == dec['preferred']).any() else
        f"Lowest bus voltage across all scenarios {rs.buses().vm_pu.min():.3f} pu; maximum short-circuit current {sc.ikss_kA.max():.2f} kA.",
        "",
        "## 5. Engineering alternatives and feasibility gates",
        _md_table(feas[["strategy", "status", "G1", "G2", "G3", "G4", "C1"]]),
        "",
        "## 6. Mechanical screening",
        f"{len(sp)} spans, {sp.length_m.min():.1f}-{sp.length_m.max():.1f} m; maximum 75 C sag {sp.sag_HOT_m.max():.2f} m; "
        f"minimum clearance margin {sp.clear_margin_m.min():.2f} m against a PLACEHOLDER screening value. "
        f"{len(flagged)} structures flagged for further structural assessment; {int(po.n_guys.sum())} preliminary guys. "
        "Screening results only - not verified regulatory compliance.",
        "",
        "## 7. Economic comparison (lifecycle cost, real 2026 CAD)",
        _md_table(l2, {"Lifecycle PV (CAD)": "{:,.0f}", "EAC (CAD/yr)": "{:,.0f}", "PV vs ALT-C (CAD)": "{:+,.0f}"}),
        "",
        f"Monte Carlo on cost uncertainty: P(ALT-C cheaper than best staged BESS) = {er['monte_carlo'].get('P_ALTC_lower_than_best_staged', float('nan')):.0%}.",
        "",
        "## 8. Preferred alternative",
        f"**{dec['preferred']}** - {dec['reason']}. "
        + (f"Lower-PV strategies excluded because they fail a mandatory gate: {', '.join(cheaper_excl)}. " if cheaper_excl else "")
        + (f"Lower-PV strategies that are only conditionally feasible: {', '.join(cheaper_cond)}." if cheaper_cond else ""),
        "",
        "## 9. Project schedule",
        f"{m['schedule_weeks']} weeks on the critical path ({', '.join(er['critical_path'])}); the new capacity must be in service before winter {m['need_year']}.",
        "",
        "## 10. Assumptions and limitations",
        *[f"- {x}" for x in LIMITATIONS],
        "",
        "## 11. Recommended next steps",
        "- Confirm TS feeder-position availability and capacity with the host utility (dependency D1).",
        "- Survey the F-14 route; start municipal consent and easement discussions (D2).",
        "- Obtain the host utility's planning criterion, breaker ratings and protection settings; perform a protection coordination study.",
        "- Replace benchmark unit costs with host-utility unit costs at 30% design.",
        "- Detailed pole/anchor design to the applicable CSA standard with geotechnical input.",
    ]
    md = "\n".join(lines) + "\n"
    return md, to_html(md, m["project_name"])


def to_html(md: str, title: str) -> str:
    """Minimal Markdown -> HTML (headings, paragraphs, lists, tables, bold) without dependencies."""
    import re
    out, table, ul = [], [], False

    def inline(t):
        t = html.escape(t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
        return re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)

    def flush_table():
        if table:
            rows = [r for r in table if not re.match(r"^\|[-| ]+\|$", r)]
            h = "".join(f"<th>{inline(c.strip())}</th>" for c in rows[0].strip("|").split("|"))
            b = "".join("<tr>" + "".join(f"<td>{inline(c.strip())}</td>" for c in r.strip("|").split("|")) + "</tr>" for r in rows[1:])
            out.append(f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>")
            table.clear()

    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if line.startswith("- "):
            if not ul:
                out.append("<ul>")
                ul = True
            out.append(f"<li>{inline(line[2:])}</li>")
            continue
        if ul:
            out.append("</ul>")
            ul = False
        if line.startswith("## "):
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    flush_table()
    if ul:
        out.append("</ul>")
    css = ("body{font-family:Segoe UI,Arial,sans-serif;max-width:1000px;margin:24px auto;color:#1f2937;font-size:14px;line-height:1.45}"
           "h1{color:#1f3864;font-size:22px}h2{color:#1f3864;font-size:17px;border-bottom:1px solid #d1d5db;padding-bottom:3px;margin-top:22px}"
           "table{border-collapse:collapse;font-size:12px;margin:8px 0}th{background:#1f3864;color:#fff;padding:4px 6px;text-align:left}"
           "td{border:1px solid #d1d5db;padding:3px 6px}tr:nth-child(even) td{background:#f3f4f6}")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>{css}</style></head><body>{''.join(out)}</body></html>"
