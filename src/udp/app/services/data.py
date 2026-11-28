"""Read-only access to generated engineering results for the baseline or an experiment.

The application never computes engineering results here; it reads what the engine wrote
(outputs/, gis/, cad/, excel/) for the selected output root.  A missing file raises
MissingOutput - no sample data is ever substituted.  Reads are cached by (path, mtime, size),
so a rebuilt file is re-read automatically (cache invalidation on change).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ... import config as CFG

ROOT = CFG.ROOT


class MissingOutput(FileNotFoundError):
    """An expected engineering output is not present for this result set."""


def _sig(p: Path):
    st = p.stat()
    return (str(p), st.st_mtime_ns, st.st_size)


@lru_cache(maxsize=256)
def _csv(sig):
    return pd.read_csv(sig[0])


@lru_cache(maxsize=64)
def _json(sig):
    return json.loads(Path(sig[0]).read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=32)
def _layer(sig, layer):
    import geopandas as gpd
    return gpd.read_file(sig[0], layer=layer)


@dataclass(frozen=True)
class ResultSet:
    """Outputs of one configuration: the baseline (root = repository) or experiments/<name>."""
    root: Path
    label: str = "Baseline"
    experiment: str | None = None

    # ---------------------------------------------------------------- generic
    def path(self, rel: str) -> Path:
        return self.root / rel

    def has(self, rel: str) -> bool:
        return self.path(rel).exists()

    def csv(self, rel: str) -> pd.DataFrame:
        p = self.path(rel)
        if not p.exists():
            raise MissingOutput(f"{self.label}: missing {rel}")
        return _csv(_sig(p)).copy()

    def json(self, rel: str) -> dict:
        p = self.path(rel)
        if not p.exists():
            raise MissingOutput(f"{self.label}: missing {rel}")
        return _json(_sig(p))

    def layer(self, name: str):
        p = self.path("gis/cedar_ridge_engineering.gpkg")
        if not p.exists():
            raise MissingOutput(f"{self.label}: missing gis/cedar_ridge_engineering.gpkg")
        return _layer(_sig(p), name).copy()

    def layers(self) -> list[str]:
        import pyogrio
        p = self.path("gis/cedar_ridge_engineering.gpkg")
        if not p.exists():
            raise MissingOutput(f"{self.label}: missing gis/cedar_ridge_engineering.gpkg")
        return [l[0] for l in pyogrio.list_layers(p)]

    # ---------------------------------------------------------------- configuration
    def basis(self) -> dict:
        """Design basis used to build this result set (normalised, validated)."""
        if self.experiment:
            p = self.root / "config" / "design_basis.json"
            legacy = ROOT / "experiments" / "configs" / f"{self.experiment}.json"   # Phase 3 CLI experiments
            if not p.exists() and legacy.exists():
                p = legacy
            if not p.exists():
                raise MissingOutput(f"{self.label}: missing config/design_basis.json")
            return CFG.load_basis(p)
        return CFG.load_basis(CFG.BASELINE_BASIS)

    def econ(self) -> dict:
        from ...econ import model as M
        if self.experiment and (self.root / "config" / "economics.json").exists():
            return M.econ_config(self.root / "config" / "economics.json")
        return M.econ_config(ROOT / "data" / "inputs" / "economics.json")

    # ---------------------------------------------------------------- engineering tables
    T = "outputs/tables/"
    S = "outputs/schedules/"
    E = "outputs/econ/"

    def feeders(self):
        return self.csv(self.T + "p2_feeders.csv")

    def buses(self):
        return self.csv(self.T + "p2_bus_results.csv")

    def branches(self):
        return self.csv(self.T + "p2_branch_results.csv")

    def transformers_pf(self):
        return self.csv(self.T + "p2_transformer_results.csv")

    def short_circuit(self):
        return self.csv(self.T + "p2_short_circuit.csv")

    def development(self):
        return self.csv(self.T + "p2_development_balance.csv")

    def forecast(self):
        return self.csv(self.T + "p3_load_forecast.csv")

    def spans(self):
        return self.csv(self.T + "p2_span_results.csv")

    def poles(self):
        return self.csv(self.T + "p2_pole_results.csv")

    def sections(self):
        return self.csv(self.T + "p2_tension_sections.csv")

    def schedule(self, name):
        return self.csv(self.S + f"{name}.csv")

    def econ_results(self):
        return self.json(self.E + "econ_results.json")

    def status(self) -> dict:
        """Build status of an experiment (baseline: 'baseline')."""
        if not self.experiment:
            return {"state": "baseline"}
        p = self.root / "status.json"
        return json.loads(p.read_text()) if p.exists() else {"state": "unknown"}


def baseline() -> ResultSet:
    return ResultSet(ROOT, "Baseline", None)


def for_experiment(name: str) -> ResultSet:
    from .experiments import exp_dir
    return ResultSet(exp_dir(name), f"Experiment '{name}'", name)


# ---------------------------------------------------------------- derived project metrics
def project_metrics(rs: ResultSet) -> dict:
    """Overview metrics computed from generated outputs + the design basis of the result set.
    Every value carries its source so the UI can show provenance."""
    b = rs.basis()
    f = rs.feeders()
    dev = rs.development().set_index("scenario_id")
    poles = rs.schedule("pole_schedule")
    spans = rs.schedule("span_schedule")
    tx = rs.schedule("transformer_schedule")
    ug = rs.schedule("ug_cable_schedule")
    er = rs.econ_results()
    lcc = er["lcc"]
    pref = er["decision"]["preferred"]
    cap = er["capex"]["base"]
    f12 = f[f.feeder == "F-12"].set_index("scenario_id")
    m = {
        "project_no": b["meta"].get("project_no", ""),
        "project_name": b.get("project", {}).get("name", "Cedar Ridge 27.6 kV Distribution Extension"),
        "revision": b["meta"].get("revision"),
        "v_kV": b["system"]["v_nominal_kV"],
        "preferred": pref,
        "n_poles": len(poles), "n_spans": len(spans),
        "homes": sum(s["homes"] for s in b["subdivisions"].values()),
        "oh_km": spans.length_m.sum() / 1000.0,
        "ug_km": ug.route_length_m.sum() / 1000.0,
        "tx_kVA": float(tx.kVA.sum()), "n_tx": len(tx),
        "dev_peak_MW": float(dev.loc["S2"].P_dev_import_MW),
        "pv_MW": b["der"]["PV"]["ac_MW"],
        "bess_MW": b["der"]["BESS"]["p_MW"], "bess_MWh": b["der"]["BESS"]["e_MWh"],
        "limit_A": float(f12.loc["S2"].planning_limit_A),
        "ampacity_A": float(f12.loc["S2"].ampacity_A) if "ampacity_A" in f12.columns else None,
        "f12_S0_A": float(f12.loc["S0"].I_head_A), "f12_S2_A": float(f12.loc["S2"].I_head_A),
        "f12_S2_pct": float(f12.loc["S2"].loading_pct_of_planning_limit),
        "f12_altc_A": float(f12.loc["ALT-C"].I_head_A),
        "f14_altc_A": float(f[(f.feeder == "F-14") & (f.scenario_id == "ALT-C")].I_head_A.iloc[0]),
        "vmin_S2": float(f12.loc["S2"].V_min_pu),
        "need_year": er["need_calendar_year"],
        "capex_pref_total": cap["common_initial"] + cap["common_future"] + cap.get(pref, 0.0) if pref in cap else None,
        "capex": cap,
        "pv_pref": lcc[pref]["PV"],
        "schedule_weeks": er["schedule_weeks"],
        "n_guys": int(poles.n_guys.sum()) if "n_guys" in poles else None,
    }
    return m
