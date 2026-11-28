"""Schedule simulation: re-run the existing CPM (udp.econ.planning.cpm) with changed durations."""
from __future__ import annotations

import datetime as dt

import pandas as pd

from ...econ import planning as PL

START = dt.date(2027, 1, 4)     # same start date as WB3 02 Schedule
PHASES = {"1": "Initiation", "2": "Planning study", "3": "Surveys & approvals", "4": "Design", "5": "Procurement",
          "6": "Construction", "7": "Commissioning", "8": "Closeout"}


def simulate(durations: dict | None = None) -> pd.DataFrame:
    acts = []
    for a in PL.ACTIVITIES:
        a = list(a)
        if durations and a[0] in durations:
            d = durations[a[0]]
            if d < 0 or (a[7] == "milestone" and d != 0):
                raise ValueError(f"{a[0]}: invalid duration {d}")
            a[4] = int(d)
        acts.append(tuple(a))
    df = PL.cpm(acts)
    df["phase"] = df.wbs.str.split(".").str[0].map(PHASES)
    df["start_date"] = [START + dt.timedelta(weeks=int(w)) for w in df.ES]
    df["finish_date"] = [START + dt.timedelta(weeks=int(w)) for w in df.EF]
    return df


def summary(df: pd.DataFrame) -> dict:
    m3 = df.set_index("id").loc["M3"]
    return {"weeks": int(df.EF.max()), "f14_in_service_week": int(m3.ES), "f14_in_service_date": m3.start_date,
            "completion_date": START + dt.timedelta(weeks=int(df.EF.max())), "critical": df[df.critical].id.tolist()}
