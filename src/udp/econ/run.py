"""Phase 3 economics orchestrator:  python -m udp.econ.run  (or python -m udp.build --only econ)

Reads stage-1 engineering outputs (never re-solves the network unless the forecast cache is stale),
prices the BOM, builds lifecycle cash flows, gates, decision, sensitivity, Monte Carlo, MCDA,
schedule, writes outputs/econ/*, outputs/figures/p3_*.png and the three workbooks, then (optionally)
recalculates the workbooks with LibreOffice and compares them with Python.
"""
from __future__ import annotations

import json
import os
import time

import numpy as np
import pandas as pd

from .. import config as CFG
from .. import progress as PR
from . import analysis as A
from . import forecast as F
from . import lifecycle as L
from . import model as M
from . import planning as PL
from . import workbooks as W

REFERENCES = [
    ("R1", "National Grid (Massachusetts) Electrical Service Cost Estimator, updated 2026-06-22", "https://www.nationalgrid.com/us/ma/electric/business/start-service-for-new-construction/new-electric-service/electrical-service-cost-estimator", "OH line, equipment, padmount, UG unit costs"),
    ("R2", "Central Maine Power, Typical System Modifications for DG (updated Jan 2022)", "https://www.cmpco.com/documents/40117/115964135/Typical%2BSystem%2BModifications%2Bfor%2BDG%2B01.28.22.pdf/4db88be5-74ee-eb6c-52eb-dfd4ebcf7d51", "OH line cross-check, switch, relay, settings"),
    ("R3", "Hydro One Networks, JRAP settlement commitments report (2025-12-30): pole replacement gross cost per unit 2024", "https://www.hydroone.com/abouthydroone/RegulatoryInformation/dxrates/Documents/HONI_JRAP_Settlement%20Commitments_20251230.pdf", "Installed pole structure rate"),
    ("R4", "NREL TP-6A40-93281, Cost Projections for Utility-Scale Battery Storage: 2025 Update (Cole, Ramasamy, Turan)", "https://docs.nrel.gov/docs/fy25osti/93281.pdf", "BESS energy/power cost, range, FOM, life, RTE"),
    ("R5", "Job Bank (Government of Canada), Distribution Construction Lineman wages, Ontario (NOC 72203), updated 2025-11-19", "https://www.jobbank.gc.ca/marketreport/wages-occupation/4741/ON", "Labour wage"),
    ("R6", "OEB Regulated Price Plan Price Report, Nov 1 2025 - Oct 31 2026", "https://www.oeb.ca/sites/default/files/rpp-price-report-20251017.pdf", "Loss valuation price"),
    ("R7", "OEB letter, 2026 Cost of Capital Parameters (2025-10-31): WACC 6.40%, ROE 9.11%, DLTDR 4.73%", "https://oeb.ca/sites/default/files/OEBLtr_2026%20CoC_20251031.pdf", "Discount-rate derivation"),
    ("R8", "Federal Reserve G.5A via FRED, Canadian dollars to one U.S. dollar, 2025 annual average 1.3973", "https://fred.stlouisfed.org/series/AEXCAUS", "USD-CAD FX"),
    ("R9", "Bank of Canada Daily Digest - inflation-control target range 1-3%", "https://www.bankofcanada.ca/rates/daily-digest", "Inflation assumption"),
    ("R10", "EEPower / Wood Mackenzie transformer supply chain (2025); Power Magazine (2026) switchgear 44 weeks", "https://eepower.com/market-insights/transformer-supply-chain-woes-persist-as-energy-demand-grows/", "Lead times"),
    ("R11", "Statistics Canada Table 18-10-0047-01 Electric utility construction price index (release 2017-06-20) - not current, therefore NOT used", "https://www150.statcan.gc.ca/n1/en/cansim/327-0011", "Reason escalation is an illustrative index"),
]


def _ctx_capex(eng, lv):
    pr, s, cap = eng.capex(lv=lv)
    return pr, s, cap


def main(verbose=False, xlcheck=True):
    t0 = time.perf_counter()
    econ = M.econ_config()
    b = CFG.load_basis()
    OUT = CFG.OUT_ROOT / "outputs" / "econ"
    FIG = CFG.OUT_ROOT / "outputs" / "figures"
    XL = CFG.OUT_ROOT / "excel"
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    PR.step("load forecast (cached power-flow results; re-solved only if the basis changed)", force=True)
    fc = F.forecast(b, econ["forecast"], log=lambda m: PR.step(m, force=True))
    eng = A.Engine(b, econ, fc)
    PR.step("cost library, BOM, CAPEX (low/base/high)", force=True)
    pr, summ, cap = eng.capex()
    caps = {lv: M.alt_capex(summ, lv) for lv in M.LEVELS}
    st, _, req = eng.run()
    st_lv = {lv: eng.run(lv=lv)[0] for lv in ("low", "high")}
    cand = eng.cand_capex()
    p2f = pd.read_csv(CFG.OUT_ROOT / "outputs" / "tables" / "p2_feeders.csv")
    feas = A.feasibility_matrix(st, fc, b, p2f, econ)
    PR.step("Monte Carlo (seeded), tornado, break-even, two-way, MCDA", force=True)
    mc = A.monte_carlo(eng, econ)
    decision = A.decide(st, feas, mc, tie_pct=econ.get("decision", {}).get("tie_band", 0.05))
    tor = A.tornado(eng, A.delta_metric)
    be = [("BESS capital-cost factor at which the best staged BESS strategy equals ALT-C (PV)", A.breakeven(eng, "factor:group:BESS", 0.3, 2.5)[0],
           "Below this factor the staged option has the lower PV; above it ALT-C is cheaper. Feasibility gates unchanged."),
          ("F-14 capital factor at which ALT-C equals the best staged BESS strategy (PV)", A.breakeven(eng, "override:feeder_factor", 0.4, 2.5)[0],
           "Above this factor the staged option is cheaper (it defers the feeder)."),
          ("Real discount rate at which ALT-C equals the best staged BESS strategy", A.breakeven(eng, "override:r", 0.01, 0.12)[0],
           "Higher discount rates favour deferral (staged BESS)."),
          ("BESS residual / redeploy factor at break-even", A.breakeven(eng, "override:redeploy", 0.0, 1.0)[0], "Value recovered when the BESS is retired early.")]
    tw = A.two_way(eng, "factor:group:BESS", [0.6, 0.8, 1.0, 1.2, 1.4], "override:feeder_factor", [0.75, 1.0, 1.25, 1.5])
    gbe = A.bess_growth_breakeven(eng)
    R_, S_, mc_scores = A.mcda(st, feas, econ, b, fc)
    val = L.validate_against_simulation(b, econ)
    k = L.k_A_per_MW(b)
    shape, _ = L.hourly_shape()
    sched = PL.cpm()
    need = st["ALT-C"]["need_year"]
    y0 = econ["financial"]["analysis_start_year"]

    # ---------------------------------------------------------- outputs
    PR.step("writing outputs/econ (CSV/JSON) and figures", force=True)
    eng.lib.to_csv(OUT / "cost_library_cad.csv")
    pr.to_csv(OUT / "bom_priced.csv", index=False)
    summ.to_csv(OUT / "capex_summary.csv", index=False)
    req.to_csv(OUT / "bess_requirement_by_year.csv", index=False)
    val.to_csv(OUT / "bess_method_validation.csv", index=False)
    pd.concat([v["gates"].assign(strategy=kk) for kk, v in st.items() if "gates" in v]).to_csv(OUT / "bess_candidate_gates.csv", index=False)
    for kk, v in st.items():
        v["cf"].to_csv(OUT / f"cashflow_{kk.replace(' ', '_').replace('/', '-')}.csv", index=False)
    lcc = pd.DataFrame([{"strategy": kk, "label": v["label"], "PV_base": v["PV"], "PV_low_capex": st_lv["low"][kk]["PV"],
                         "PV_high_capex": st_lv["high"][kk]["PV"], "EAC_base": v["EAC"], "need_year": v.get("need_year"),
                         "feeder_in_service_year": v.get("feeder_year"), "bess_last_year": v.get("bess_last_year"),
                         "deferral_years": v.get("deferral_years"), **{f"PV_{c}": x for c, x in v["PV_components"].items()}}
                        for kk, v in st.items()]).merge(feas[["strategy", "status"]], on="strategy")
    lcc["incremental_vs_ALT-C"] = lcc.PV_base - st["ALT-C"]["PV"]
    lcc.to_csv(OUT / "lcc_summary.csv", index=False)
    feas.to_csv(OUT / "feasibility_matrix.csv", index=False)
    tor.to_csv(OUT / "tornado_delta_pv.csv", index=False)
    tw.to_csv(OUT / "two_way_bess_vs_feeder.csv")
    gbe.to_csv(OUT / "bess_deferral_vs_growth.csv", index=False)
    mc_scores.to_csv(OUT / "mcda_scores.csv", index=False)
    S_.to_csv(OUT / "mcda_normalised.csv")
    sched.to_csv(OUT / "schedule_cpm.csv", index=False)
    PL.risk_register().to_csv(OUT / "risk_register.csv", index=False)
    if mc:
        mc["samples_csv"].to_csv(OUT / "monte_carlo_samples.csv", index=False)
    # capacity metrics
    lim = CFG.planning_limit_A(b, "F-14")
    kv = b["system"]["v_nominal_kV"]
    y10 = fc.set_index("year").loc[10]
    f14_margin_A = lim - y10.ALTC_F14_I_head_A
    f14_margin_MW = np.sqrt(3) * kv * f14_margin_A * 0.95 / 1000
    f14_cap_MW = np.sqrt(3) * kv * lim * 0.95 / 1000
    cap_metrics = {"F14_remaining_A_yr10": float(f14_margin_A), "F14_remaining_MW_yr10_pf0.95": float(f14_margin_MW),
                   "F14_planning_capacity_MW_pf0.95": float(f14_cap_MW),
                   "ALT-C_capex_per_MW_planning_capacity": cap["ALT-C"] / f14_cap_MW,
                   "ALT-C_PV_incremental_per_MW_capacity": (st["ALT-C"]["PV"] - st["REF"]["PV"]) / f14_cap_MW,
                   "F12_freed_A_yr10": float(y10.F12_F12_I_head_A - y10.ALTC_F12_I_head_A),
                   "route_length_basis": econ["feeder"]["route_basis"]}
    nom = {kk: L.nominal_check(v["cf"], econ["financial"]["real_discount_rate"], econ["financial"]["inflation"]) for kk, v in st.items()}
    bs_key, bs_v = A.best_staged(st)
    res = {"need_year": need, "need_calendar_year": need + y0, "planning_limit_A": CFG.planning_limit_A(b, "F-12"),
           "k_A_per_MW": k, "decision": {kk: v for kk, v in decision.items() if kk != "ranking"},
           "ranking": [{"strategy": a_, "PV": p_} for a_, p_ in decision["ranking"]],
           "capex": caps, "lcc": {kk: {"PV": v["PV"], "EAC": v["EAC"], "status": feas.set_index("strategy").loc[kk, "status"]} for kk, v in st.items()},
           "best_staged": bs_key, "delta_pv_best_staged_minus_altc": bs_v["PV"] - st["ALT-C"]["PV"] if bs_v else None,
           "monte_carlo": {kk: v for kk, v in (mc or {}).items() if kk != "samples_csv"},
           "breakevens": [{"question": q, "value": v, "note": n} for q, v, n in be],
           "bess_method_validation": {"agree": int(val.agree.sum()), "of": len(val), **{kk: float(v) for kk, v in val.attrs.items()}},
           "capacity": cap_metrics, "nominal_pv_equals_real_pv": {kk: abs(nom[kk] - st[kk]["PV"]) < 1e-3 * abs(st[kk]["PV"]) for kk in st},
           "background_F12_limit_year_under_ALTC": next((int(y) for y, i in zip(fc.year, fc.ALTC_F12_I_head_A) if i > CFG.planning_limit_A(b, "F-12")), None),
           "mcda_top_by_profile": mc_scores[mc_scores["rank"] == 1].set_index("profile").strategy.to_dict(),
           "schedule_weeks": int(sched.EF.max()), "critical_path": sched[sched.critical].id.tolist()}
    CFG.dump_json(res, OUT / "econ_results.json")
    _figures(fc, st, feas, tor, gbe, mc, b, econ, FIG, need)

    # ---------------------------------------------------------- workbooks
    PR.step("writing WB1 / WB2 / WB3 (formula-driven)", force=True)
    poles = pd.read_csv(CFG.OUT_ROOT / "outputs" / "schedules" / "pole_schedule.csv")
    spans = pd.read_csv(CFG.OUT_ROOT / "outputs" / "schedules" / "span_schedule.csv")
    txs = pd.read_csv(CFG.OUT_ROOT / "outputs" / "schedules" / "transformer_schedule.csv")
    ugs = pd.read_csv(CFG.OUT_ROOT / "outputs" / "schedules" / "ug_cable_schedule.csv")
    eqs = pd.read_csv(CFG.OUT_ROOT / "outputs" / "schedules" / "equipment_schedule.csv")
    devb = pd.read_csv(CFG.OUT_ROOT / "outputs" / "tables" / "p2_development_balance.csv").set_index("scenario_id")
    km = spans.groupby("line_id").length_m.sum()
    homes = sum(s["homes"] for s in b["subdivisions"].values())
    design_values = [
        ("Nominal voltage", b["system"]["v_nominal_kV"], "kV", "design_basis.system"),
        ("F-12 planning limit", CFG.planning_limit_A(b, "F-12"), "A", "50% of conductor ampacity (ASM-S05) - assumption"),
        ("F-12 head current, build-out yr 10, ALT-A (S2)", float(p2f[(p2f.scenario_id == "S2") & (p2f.feeder == "F-12")].I_head_A.iloc[0]), "A", "p2_feeders.csv"),
        ("F-12 head current, ALT-C", float(p2f[(p2f.scenario_id == "ALT-C") & (p2f.feeder == "F-12")].I_head_A.iloc[0]), "A", "p2_feeders.csv"),
        ("F-14 head current, ALT-C", float(p2f[(p2f.scenario_id == "ALT-C") & (p2f.feeder == "F-14")].I_head_A.iloc[0]), "A", "p2_feeders.csv"),
        ("OH trunk route length (OH-T1)", float(km[[i for i in km.index if i.startswith("OH-T")]].sum()), "m", "span_schedule.csv"),
        ("OH branch route length (OH-B1)", float(km[[i for i in km.index if i.startswith("OH-B")]].sum()), "m", "span_schedule.csv"),
        ("Trunk share of OH route length", float(km[[i for i in km.index if i.startswith("OH-T")]].sum() / km.sum()), "-", "derived"),
        ("Poles (trunk + branch, shared tap)", len(poles), "ea", "pole_schedule.csv"),
        ("Max design span", b["overhead"]["max_span_m"], "m", "design_basis.overhead"),
        ("Guys (screening)", int(poles.n_guys.sum()), "ea", "pole_schedule.csv"),
        ("Residential padmounts", int((txs.category == "Residential padmount").sum()), "ea", "transformer_schedule.csv"),
        ("UG cable route (all)", float(ugs.route_length_m.sum()), "m", "ug_cable_schedule.csv"),
        ("Homes at build-out", homes, "ea", "design_basis.subdivisions"),
        ("Development peak demand at build-out (S2, P_dev_import)", float(devb.loc["S2"].P_dev_import_MW), "MW", "p2_development_balance.csv"),
        ("F-14 route length (assumed)", econ["feeder"]["route_length_km"]["base"], "km", econ["feeder"]["route_basis"]),
        ("BESS as designed (ALT-B)", f"{b['der']['BESS']['p_MW']} MW / {b['der']['BESS']['e_MWh']} MWh", "", "design_basis.der.BESS"),
    ]
    asset_summary = [("Poles", len(poles), f"{poles.pole_id.iloc[0]}..{poles.pole_id.iloc[-1]}", "pole_schedule.csv", "UDP-E-004, E-014"),
                     ("Spans", len(spans), f"{spans.span_id.iloc[0]}..", "span_schedule.csv", "UDP-E-004, E-008"),
                     ("Transformers", len(txs), ", ".join(sorted(set(txs.serves))), "transformer_schedule.csv", "UDP-E-001, E-009..E-011"),
                     ("UG cables", len(ugs), ", ".join(ugs.cable_id), "ug_cable_schedule.csv", "UDP-E-009"),
                     ("Switching / protection", len(eqs), ", ".join(eqs.equip_id), "equipment_schedule.csv", "UDP-E-001, E-012")]
    ci, cf = caps["base"]["common_initial"], caps["base"]["common_future"]
    py_totals = {"ALT-A": ci + cf, "ALT-A2": ci + cf + caps["base"]["ALT-A2"], "ALT-B": ci + cf + caps["base"]["ALT-B"], "ALT-C": ci + cf + caps["base"]["ALT-C"]}
    fz = feas.set_index("strategy")
    rec_text = _recommendation(st, feas, decision, mc, be, res, econ)
    ctx = {"lib": eng.lib, "priced": pr, "basis": b, "econ": econ, "root": CFG.ROOT, "design_values": design_values,
           "asset_summary": asset_summary, "poles": poles, "py_totals": py_totals, "references": REFERENCES,
           "st": st, "fc": fc, "req": req, "capex_base": caps["base"], "cand_capex": cand, "feas": feas, "decision": decision,
           "tornado": tor, "two_way": tw, "growth_be": gbe, "breakevens": be, "mc": mc, "mcda_scores": S_, "mcda_raw": R_,
           "shape": shape, "validation": val, "limit12": CFG.planning_limit_A(b, "F-12"), "k": k,
           "recommendation_text": rec_text, "need_calendar": need + y0}
    XL.mkdir(parents=True, exist_ok=True)
    W.wb1(ctx, XL / "UDP_Engineering_Cost_Estimate.xlsx")
    tot = ctx["wb1_totals"]
    cmap = [{"label": "Common capital year 0 (common + allowance)", "wb1": [["07 Common CAPEX", f"C{tot['COMMON_INITIAL'][2]}"], ["07 Common CAPEX", f"C{tot['COMMON_INITIAL'][3]}"]]},
            {"label": "Common capital phase 2", "wb1": [["07 Common CAPEX", f"C{tot['COMMON_FUTURE'][1]}"]]},
            {"label": "ALT-A2 increment", "wb1": [["08 ALT-A CAPEX", f"C{tot['ALT-A2'][1]}"]]},
            {"label": "ALT-C incremental", "wb1": [["10 ALT-C CAPEX", f"C{tot['ALT-C'][1]}"]]}]
    W.wb2(ctx, XL / "UDP_Lifecycle_Economic_Analysis.xlsx")
    for i, it in enumerate(cmap):
        it["wb2"] = ["02 CAPEX Inputs", f"B{6 + i}"]
    for (p, e), rr in ctx["cand_rows"].items():
        r2 = ctx["cand_cap_rows"][(p, e)]
        cmap += [{"label": f"BESS {p:g}/{e:g} total", "wb1": [["09 ALT-B CAPEX", f"N{rr}"]], "wb2": ["02 CAPEX Inputs", f"D{r2}"]},
                 {"label": f"BESS {p:g}/{e:g} equipment", "wb1": [["09 ALT-B CAPEX", f"O{rr}"]], "wb2": ["02 CAPEX Inputs", f"E{r2}"]},
                 {"label": f"BESS {p:g}/{e:g} power capital", "wb1": [["09 ALT-B CAPEX", f"D{rr}"]], "wb2": ["02 CAPEX Inputs", f"F{r2}"]}]
    (XL / "wb_cellmap.json").write_text(json.dumps({"note": "WB1 -> WB2 value map used by scripts/sync_workbooks.py", "map": cmap}, indent=1))
    W.wb3(ctx, XL / "UDP_Project_Planning.xlsx")
    (OUT / "recommendation.txt").write_text("\n\n".join(rec_text) + "\n")
    expect = _expectations(ctx, st, decision, sched, cand)
    CFG.dump_json(expect, OUT / "excel_expected_values.json")
    # ---- layered workbook validation (Layer 1 always; Layer 2 LibreOffice; Layer 3 = native Excel report, if present)
    from . import xlvalidate as XV
    struct = {}
    native_exp = {}
    for fn, checks in expect.items():
        req = [(sh, c) for sh, c, _, _ in checks]
        struct[fn] = XV.structural(XL / fn, req)
        native_exp[fn] = {"defined_names": struct[fn]["defined_names"], "required_formula_cells": req,
                          "checks": [{"sheet": sh, "cell": c, "expected": v, "label": lb} for sh, c, v, lb in checks]}
    native_exp["UDP_Project_Planning.xlsx"]["gantt"] = {"sheet": "03 Gantt", **{k_: v for k_, v in ctx["gantt"].items()}}
    CFG.dump_json({"note": "Expected values for scripts/validate_excel_native.ps1 (desktop Excel via COM).", "workbooks": native_exp},
                  OUT / "excel_native_expectations.json")
    PR.step("Layer 1 structural: " + ", ".join(f"{k_}: {v['status']} ({v['formulas']} formulas, {v['n_issues']} issues)" for k_, v in struct.items()), force=True)
    if xlcheck and not os.environ.get("UDP_SKIP_XLCHECK"):
        PR.step("Layer 2: recalculating workbooks with LibreOffice and comparing with Python", force=True)
        from . import xlcheck as XC
        rep = XC.check_all(expect)
    else:
        rep = {"overall": "SKIPPED", "reason": "disabled (UDP_SKIP_XLCHECK or --no-xlcheck)", "workbooks": {}}
    CFG.dump_json(rep, OUT / "excel_validation.json")
    PR.step(f"Layer 2 LibreOffice: {rep['overall']} " + ", ".join(f"{k_}: {v['status']}" for k_, v in rep["workbooks"].items()), force=True)
    comb = XV.combine(struct, rep, OUT / "excel_native_validation.json")
    CFG.dump_json(comb, OUT / "workbook_validation.json")
    PR.step(f"Workbook validation summary: {comb['summary']}", force=True)
    if comb["summary"]["structural"] == "FAIL":
        raise RuntimeError("Workbook structural validation FAILED - see outputs/econ/workbook_validation.json")
    PR.step(f"preferred: {decision['preferred']} - {decision['reason']}", force=True)
    PR.step(f"economics completed in {time.perf_counter() - t0:.1f} s", force=True)
    return res


def _expectations(ctx, st, decision, sched, cand):
    t = ctx["py_totals"]
    e1 = [("12 Summary", f"I{6 + i}", t[k], f"WB1 total base {k}") for i, k in enumerate(["ALT-A", "ALT-A2", "ALT-B", "ALT-C"])]
    e1.append(("12 Summary", "B11", "RECONCILED", "WB1 reconciliation flag"))
    e2 = []
    for key, (sname, c0, cl) in ctx["cf_sheets"].items():
        e2.append((sname, "B17", st[key]["PV"], f"PV {key}"))
    e2.append(("09 LCC Comparison", ctx["lcc_cells"]["pref"], decision["preferred"], "preferred strategy"))
    e2.append(("09 LCC Comparison", ctx["lcc_cells"]["check"], "RECONCILED", "WB2 reconciliation flag"))
    e2.append(("04 Load Forecast", f"E{6 + len(ctx['fc']) + 1}", float(st["ALT-C"]["need_year"]), "need year"))
    for (p, e), rr in ctx["cand_sum_rows"].items():
        e2.append(("06 BESS Design Space", f"D{rr}", float(st[f"STAGED BESS {p:g}/{e:g}"]["bess_last_year"]), f"last BESS year {p:g}/{e:g}"))
    r0, rl = ctx["sched_rows"]
    e3 = [("02 Schedule", f"C{rl + 2}", float(sched.EF.max()), "project duration (weeks)"),
          ("02 Schedule", f"C{rl + 4}", "RECONCILED", "CPM reconciliation flag"),
          ("06 RACI", ctx["raci_check"], "OK", "exactly one Accountable per activity"),
          ("14 Cost-Schedule Control", ctx["bac_cells"]["bac"], float(ctx["capex_base"]["common_initial"] + ctx["capex_base"]["ALT-C"]), "project control budget (BAC)"),
          ("14 Cost-Schedule Control", ctx["bac_cells"]["check"], "BRIDGE OK", "WB1 -> BAC cost bridge"),
          ("03 Gantt", "B3", f"Timeline OK: {int(sched.EF.max())} of {ctx['gantt']['horizon_weeks']} weeks shown", "Gantt horizon / overflow flag")]
    return {"UDP_Engineering_Cost_Estimate.xlsx": e1, "UDP_Lifecycle_Economic_Analysis.xlsx": e2, "UDP_Project_Planning.xlsx": e3}


def _recommendation(st, feas, decision, mc, be, res, econ):
    fz = feas.set_index("strategy")
    y0 = econ["financial"]["analysis_start_year"]
    need = res["need_year"]
    pref = decision["preferred"]
    bsk, bsv = A.best_staged(st)
    lines = [
        f"1. F-12 cannot accommodate Cedar Ridge to build-out: with the development on F-12 the head current exceeds the assumed planning limit "
        f"({res['planning_limit_A']:.1f} A) from analysis year {need} ({need + y0}); ALT-A and ALT-A2 FAIL mandatory gate G1 (the constraint is the F-12 head section, "
        f"so a larger trunk conductor does not help). They are the cheapest options but are not eligible.",
        f"2. Feasible strategies: ALT-C (new F-14) passes every mandatory gate with dependencies to confirm (TS feeder position, route/consents). "
        f"BESS-based strategies only DEFER the feeder: with one 0.5 MW PCS block out, 1 MW / 4 MWh covers {st['STAGED BESS 1/4']['deferral_years']} year(s); "
        f"the largest deferral in the candidate set is {max(v['deferral_years'] for k, v in st.items() if k.startswith('STAGED'))} years. "
        f"All BESS strategies are CONDITIONALLY feasible (a complete BESS outage on a peak day leaves F-12 above the planning limit).",
        f"3. Lifecycle cost (PV, real 2026 CAD, {econ['financial']['real_discount_rate']:.1%}, {econ['financial']['study_period_years']} yr): ALT-C "
        f"${st['ALT-C']['PV'] / 1e6:.2f}M; best staged option {bsk} ${bsv['PV'] / 1e6:.2f}M "
        f"(difference {100 * (bsv['PV'] - st['ALT-C']['PV']) / st['ALT-C']['PV']:+.1f}%). "
        f"Monte Carlo on cost uncertainty: P(ALT-C cheaper) = {mc['P_ALTC_lower_than_best_staged']:.0%}. The two are economically indistinguishable at this estimate maturity.",
        f"4. PREFERRED: {pref}. Reason: {decision['reason']}.",
        f"5. Break-even: the staged option stays cheaper only while BESS capital is below ~{be[0][1]:.2f} x the base estimate or the F-14 cost exceeds ~{be[1][1]:.2f} x its base "
        f"(see 11 Break-even). The decision is therefore sensitive to the F-14 route length, the TS feeder-position cost and BESS prices - these are the first items to firm up."
        if be[0][1] and be[1][1] else "5. Break-even values: see sheet 11.",
        "6. Next steps: confirm TS feeder-position availability and cost with the host utility (gate condition D1); survey the F-14 route (D2); replace US-derived unit costs with "
        "host-utility unit costs; keep a staged BESS option as a fallback if the F-14 in-service date cannot meet the need year.",
        "All values are preliminary and educational for a hypothetical project; they are not a quotation, a funding recommendation or an engineering approval.",
    ]
    return lines


def _figures(fc, st, feas, tor, gbe, mc, b, econ, FIG, need):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, muted, grid = "#1f2937", "#6b7280", "#e5e7eb"
    c1, c2, c3, warn = "#1d4ed8", "#0f766e", "#7c3aed", "#b91c1c"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": muted, "axes.labelcolor": ink, "xtick.color": muted, "ytick.color": muted})
    y0 = econ["financial"]["analysis_start_year"]
    lim = CFG.planning_limit_A(b, "F-12")
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.plot(fc.year + y0, fc.F12_F12_I_head_A, color=c1, lw=2, label="F-12, development on F-12 (ALT-A / ALT-B base)")
    ax.plot(fc.year + y0, fc.ALTC_F12_I_head_A, color=c2, lw=2, label="F-12, ALT-C (existing load only)")
    ax.plot(fc.year + y0, fc.ALTC_F14_I_head_A, color=c3, lw=2, label="F-14, ALT-C (Cedar Ridge)")
    ax.axhline(lim, color=warn, lw=1.2, ls="--")
    ax.text(fc.year.min() + y0, lim + 4, f"Assumed planning limit {lim:.1f} A", color=warn, fontsize=8)
    ax.axvline(need + y0, color=muted, lw=0.8, ls=":")
    ax.text(need + y0 + 0.2, 60, f"need year {need + y0}", color=muted, fontsize=8)
    ax.set_xlabel("Year"); ax.set_ylabel("Feeder-head current (A)")
    ax.grid(color=grid, lw=0.6); ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.set_title("Load forecast vs planning limit (solved power flow; HYPOTHETICAL)", fontsize=10, color=ink)
    fig.tight_layout(); fig.savefig(FIG / "p3_fig01_load_forecast.png", dpi=150); plt.close(fig)

    fz = feas.set_index("strategy")
    ks = list(st.keys())
    pv = [st[k]["PV"] / 1e6 for k in ks]
    col = [warn if fz.loc[k, "status"] == "INFEASIBLE" else (c3 if fz.loc[k, "status"].startswith("COND") else c2) for k in ks]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.barh(ks, pv, color=col, height=0.6)
    for i, v in enumerate(pv):
        ax.text(v + 0.2, i, f"{v:.1f}  {fz.loc[ks[i], 'status'].split(' (')[0].lower()}", va="center", fontsize=7.5, color=ink)
    ax.invert_yaxis(); ax.set_xlabel("PV of lifecycle cost, $M (real 2026 CAD)")
    ax.grid(axis="x", color=grid, lw=0.6); ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("Lifecycle cost by strategy - infeasible strategies are not eligible", fontsize=10, color=ink)
    ax.set_xlim(0, max(pv) * 1.35)
    fig.tight_layout(); fig.savefig(FIG / "p3_fig02_lcc.png", dpi=150); plt.close(fig)

    t = tor.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    base = t.base.iloc[0] / 1e6
    for i, r in enumerate(t.itertuples()):
        lo, hi = r.metric_at_low / 1e6, r.metric_at_high / 1e6
        ax.barh(i, lo - base, left=base, color=c1, height=0.6)
        ax.barh(i, hi - base, left=base, color=c3, height=0.6)
    ax.set_yticks(range(len(t))); ax.set_yticklabels(t.parameter, fontsize=7.5)
    ax.axvline(0, color=warn, lw=1); ax.axvline(base, color=ink, lw=0.8, ls=":")
    ax.set_xlabel("Delta PV = best staged BESS - ALT-C ($M);  > 0: ALT-C cheaper")
    ax.text(0.99, 0.02, "blue = low input, purple = high input", transform=ax.transAxes, ha="right", fontsize=7, color=muted)
    ax.grid(axis="x", color=grid, lw=0.6); ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("Tornado - what drives the ALT-C vs staged-BESS comparison", fontsize=10, color=ink)
    fig.tight_layout(); fig.savefig(FIG / "p3_fig03_tornado.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    pal = ["#111827", c1, c2, c3, "#d97706", "#475569"]
    T = econ["financial"]["study_period_years"]
    for i, (k, g) in enumerate(gbe.groupby("strategy", sort=False)):
        ax.plot(100 * g.growth, g.feeder_needed_year + y0, marker="o", ms=3, lw=2.2 if "ALT-C" in k else 1.4,
                ls="--" if "ALT-C" in k else "-", color=pal[i % len(pal)], label=k.replace("STAGED ", "staged "))
    ax.axhline(T + 1 + y0, color=muted, lw=0.8, ls=":")
    ax.text(0.05, T + 1 + y0 - 1.2, "beyond study period", color=muted, fontsize=7.5)
    ax.axvline(100 * b["growth"]["existing_annual"], color=muted, ls=":", lw=0.8)
    ax.text(0.99, 0.02, "Lines coincide where the N-1 POWER gate governs (e.g. 1.5/4 = 1.5/6, 2/4 = 2/8)", transform=ax.transAxes,
            ha="right", fontsize=7, color=muted)
    ax.set_xlabel("Existing-load growth (%/yr) - linearised sensitivity"); ax.set_ylabel("Year F-14 must be in service")
    ax.grid(color=grid, lw=0.6); ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=7.5, ncol=2)
    ax.set_title("When F-14 is needed: no BESS vs each BESS size (PCS N-1 gate)", fontsize=10, color=ink)
    fig.tight_layout(); fig.savefig(FIG / "p3_fig04_bess_deferral.png", dpi=150); plt.close(fig)

    if mc:
        df = mc["samples_csv"] / 1e6
        bs = [k for k in df.columns if k.startswith("STAGED") and st[k]["feasible_at_need"]]
        best = df[bs].min(axis=1)
        fig, ax = plt.subplots(figsize=(8, 3.8))
        ax.hist(df["ALT-C"], bins=60, color=c2, alpha=0.7, label="ALT-C")
        ax.hist(best, bins=60, color=c3, alpha=0.55, label="best staged BESS (per draw)")
        ax.set_xlabel("PV of lifecycle cost ($M)"); ax.set_ylabel("draws")
        ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
        ax.set_title(f"Monte Carlo (n={mc['n']}, seed {mc['seed']}): P(ALT-C cheaper) = {mc['P_ALTC_lower_than_best_staged']:.0%}", fontsize=10, color=ink)
        fig.tight_layout(); fig.savefig(FIG / "p3_fig05_monte_carlo.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-xlcheck", action="store_true")
    a = ap.parse_args()
    main(verbose=True, xlcheck=not a.no_xlcheck)
