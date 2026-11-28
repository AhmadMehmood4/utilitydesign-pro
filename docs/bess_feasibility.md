# ALT-B battery (1 MW / 4 MWh) operational feasibility (audit item 2D)

**Conclusion:** the battery keeps the F-12 head current within the **assumed** 329.5 A planning limit on the design peak day, and on five consecutive design days. But the margin is thin (7.0 A, 2.1%). It fails if the battery is unavailable, if one power-conversion unit is out, or if the existing load grows 2%/yr instead of 1.5%. **Power rating, not energy, is the binding constraint.** On these results, ALT-B is not a robust stand-alone reinforcement. Phase 3 should cost it against ALT-C only together with a fallback (e.g. load transfer or EV load management) and a sensitivity on the planning limit. Economics are not assessed here.

Method: hourly quasi-static pandapower runs with the illustrative load shapes in `profiles.json` (`udp.bess`), at build-out (year 10). The battery discharges when the head current exceeds 97% of the limit (320 A). It charges only while the head current, including the charging load, stays below 85% of the limit (280 A). It can also absorb PV surplus. Round-trip efficiency is 88% (√η each way), and state of charge (SOC) is kept within 10–95%.

| Case | Description | Peak without BESS [A] | Peak with BESS [A] | Worst margin [A] | Hours over limit | Min SOC |
|---|---|---|---|---|---|---|
| B0 | Rated BESS, one design day | 342.5 | 322.5 | +7.0 | 0 | 40% |
| B1 | 5 consecutive design days | 342.5 | 322.5 | +7.0 | 0 of 120 | 40% |
| B2 | BESS unavailable on peak day | 342.5 | 342.5 | **−13.0** | **2** | – |
| B3 | Energy faded to 80% (3.2 MWh), 5 days | 342.5 | 322.5 | +7.0 | 0 | 26% |
| B4 | Power limited to 0.5 MW (one power-conversion unit out) | 342.5 | 332.4 | **−2.9** | **1** | 57% |
| B5 | Existing-load growth 2.0%/yr, 5 days | 355.7 | 335.6 | **−6.1** | **5** (1 per day) | 15% |
| B6 | Day starts at 50% SOC | 342.5 | 322.5 | +7.0 | 0 | 40% |

Observations:
- **Consecutive days:** the battery returns to 95% SOC overnight on every day (charging between about 22:00 and 03:00, under the 280 A ceiling), so five days look the same as one.
- **Charging during high demand:** this is prevented by the charge ceiling. On these profiles the battery never charges between 06:00 and 21:00 on winter days.
- **Energy fade:** even at 80% energy the minimum SOC is 26%. Energy is not limiting; 4 MWh is oversized for a 2-hour peak.
- **Power:** with 2%/yr growth, the battery discharges at its full 1 MW and the peak is still 6 A over the limit.
- **Sizing grid** (`p2_bess_sizing_grid.csv`, one design day): the smallest combinations that pass are 0.75 MW / 2 MWh (margin +2.1 A) and 1.0 MW / 2 MWh (+0.7 A). 1 MW / 1 MWh fails because it runs out of energy.
- **Static scenario S3** (flat 1 MW at the peak hour) gives 326.8 A, a 2.7 A margin. The hourly dispatch is slightly better (7.0 A) because it discharges in the shoulder hours as well.

Not modelled: battery thermal limits, calendar or cycle degradation over time, forced-outage statistics (B2 is deterministic), reactive power support, market or ICI dispatch conflicts, and economics (Phase 3).
