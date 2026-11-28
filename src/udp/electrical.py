"""Distribution electrical calculations: load estimation, transformer sizing,
voltage drop and losses. Hand-calculation methods used to independently check
the pandapower power-flow results (see tests/test_validation_powerflow.py).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

SQRT3 = math.sqrt(3.0)

# Standard single-phase pole-mount distribution transformer ratings [kVA]
# (common North American ratings; utility-specific stock lists vary).
STD_1PH_POLEMOUNT_KVA = (25, 37.5, 50, 75, 100, 167)
STD_3PH_PADMOUNT_KVA = (150, 300, 500, 750, 1000, 1500, 2000, 2500)


def _check_pf(pf: float) -> None:
    if not 0 < pf <= 1:
        raise ValueError("power factor must be in (0, 1]")


def line_current_3ph(p_kw: float, v_ll_kv: float, pf: float) -> float:
    """I = P / (sqrt(3) * V_LL * pf)   [A]"""
    _check_pf(pf)
    if v_ll_kv <= 0:
        raise ValueError("voltage must be positive")
    if p_kw < 0:
        raise ValueError("p_kw must be non-negative (use sign convention upstream)")
    return p_kw / (SQRT3 * v_ll_kv * pf)


def voltage_drop_3ph(i_a: float, r_ohm_per_km: float, x_ohm_per_km: float,
                     length_km: float, pf: float, v_ll_kv: float) -> dict:
    """Approximate 3-phase voltage drop (lagging pf).

    dV_LN = I * (R cos(phi) + X sin(phi)) * L     [V, line-to-neutral]
    dV_LL = sqrt(3) * dV_LN
    Accurate to well under 0.1 % of nominal for typical distribution
    drops (< ~8 %), because it neglects the quadrature component.
    """
    _check_pf(pf)
    if length_km < 0 or i_a < 0:
        raise ValueError("length and current must be non-negative")
    sin_phi = math.sqrt(1 - pf ** 2)
    dv_ln = i_a * (r_ohm_per_km * pf + x_ohm_per_km * sin_phi) * length_km
    v_ln = v_ll_kv * 1000 / SQRT3
    return {"dv_ln_V": dv_ln, "dv_ll_V": SQRT3 * dv_ln, "dv_pct": 100 * dv_ln / v_ln}


def loss_3ph_kw(i_a: float, r_ohm_per_km: float, length_km: float) -> float:
    """P_loss = 3 I^2 R   [kW]"""
    return 3 * i_a ** 2 * r_ohm_per_km * length_km / 1000.0


def radial_feeder_drop(segments: list[dict], v_ll_kv: float, pf: float) -> list[dict]:
    """Cumulative voltage drop along a radial feeder.

    segments: ordered from source; each {'length_km','r','x','load_kw'} where
    load_kw is the load tapped at the FAR end of the segment.
    Current in each segment carries all downstream load (no losses added,
    so this is a slight under-estimate vs. a full power flow).
    """
    out, cum = [], 0.0
    loads = [s["load_kw"] for s in segments]
    for k, s in enumerate(segments):
        downstream = sum(loads[k:])
        i = line_current_3ph(downstream, v_ll_kv, pf)
        vd = voltage_drop_3ph(i, s["r"], s["x"], s["length_km"], pf, v_ll_kv)
        cum += vd["dv_pct"]
        out.append({"segment": k + 1, "I_A": i, "dv_pct": vd["dv_pct"], "cum_dv_pct": cum,
                    "loss_kW": loss_3ph_kw(i, s["r"], s["length_km"])})
    return out


# ---------------------------------------------------------------- loads ----
@dataclass(frozen=True)
class ResidentialDemandModel:
    """Diversified residential demand model (design assumption, see ASM-L01..L04).

    diversified kW per home falls as the number of homes on a transformer
    rises. Implemented as  D(n) = d_inf + (d_1 - d_inf) / n**beta ; a simple
    coincidence-curve form. Parameters are illustrative design assumptions
    for Ontario single-family homes with gas heating, NOT utility values.
    """
    d1_kw: float = 10.0      # single-home undiversified peak demand
    dinf_kw: float = 3.5     # diversified demand per home for large groups
    beta: float = 0.5
    ev_kw_per_home: float = 7.2   # Level 2 charger (30 A @ 240 V)
    ev_coincidence: float = 0.25  # fraction of EV chargers coincident at peak

    def per_home_kw(self, n: int, ev_penetration: float = 0.0) -> float:
        if n < 1:
            raise ValueError("n must be >= 1")
        if not 0 <= ev_penetration <= 1:
            raise ValueError("ev_penetration must be in [0, 1]")
        base = self.dinf_kw + (self.d1_kw - self.dinf_kw) / n ** self.beta
        return base + ev_penetration * self.ev_kw_per_home * self.ev_coincidence

    def group_kw(self, n: int, ev_penetration: float = 0.0) -> float:
        return n * self.per_home_kw(n, ev_penetration)


def size_transformer(load_kva: float, ratings=STD_1PH_POLEMOUNT_KVA,
                     max_loading: float = 1.0) -> dict:
    """Smallest standard rating with load_kva <= max_loading * rating."""
    if load_kva < 0:
        raise ValueError("load must be non-negative")
    if max_loading <= 0:
        raise ValueError("max_loading must be positive")
    for r in ratings:
        if load_kva <= max_loading * r:
            return {"rating_kVA": r, "loading_pct": 100 * load_kva / r, "ok": True}
    r = ratings[-1]
    return {"rating_kVA": r, "loading_pct": 100 * load_kva / r, "ok": False}


def homes_per_transformer(rating_kva: float, model: ResidentialDemandModel,
                          pf: float = 0.95, ev_penetration: float = 0.0,
                          max_loading: float = 1.0) -> int:
    """Largest number of homes a transformer can serve within max_loading."""
    n = 0
    while model.group_kw(n + 1, ev_penetration) / pf <= rating_kva * max_loading:
        n += 1
        if n > 500:
            break
    return n
