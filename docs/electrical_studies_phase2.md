# Electrical studies: ratings, limits, sign conventions and feeder results (Phase 2)

All values come from `python -m udp.build` (outputs/tables/p2_feeders.csv and p2_development_balance.csv). The site, the feeders and the TS are hypothetical.

## 1. Which current limit is which (audit item 2A)

| Quantity | Value used | What it is | Status |
|---|---|---|---|
| **Conductor ampacity** (477 kcmil ACSR Hawk) | 659 A | Thermal rating of the conductor at 75 °C conductor temperature, 25 °C ambient, 0.61 m/s wind, in sun (Southwire catalogue conditions). It is a physical rating under those weather conditions only. | Manufacturer data |
| **Circuit breaker continuous rating** (CB-F12) | not known | Nameplate continuous current of the TS feeder breaker. | **Not modelled.** It must come from the host LDC. Nothing in this project is a breaker rating. |
| **Protective device settings** | not determined | Relay pickup and time-dial settings, fuse sizes, recloser curves. | **Not determined.** No protection coordination has been performed (OI-06). |
| **Planning limit** | 329.5 A = 50% × 659 A | Utility normal-condition planning criterion. Rationale: under a first contingency, a two-feeder loop with a normally-open tie lets the adjacent feeder pick up this feeder's load without exceeding conductor ampacity. | **ASSUMED (ASM-S05).** Configurable in `feeders.F-12.planning` (`pct_of_conductor_ampacity` or `fixed_A`). |
| **Emergency limit** | 659 A (100% of ampacity) | Short-term contingency loading. | **ASSUMED (ASM-S06).** Reported only. |
| **Operating current** | e.g. 346.8 A (S2) | The power-flow result at the TS end of the feeder for the stated scenario. | Calculated |

The S2 finding is: **F-12 operating current 346.8 A exceeds the assumed planning limit of 329.5 A by 17.3 A (105.3%)**. That is a planning-criterion exceedance. It is **not** a breaker overload, and it is **not** a conductor thermal overload: the current is 52.6% of ampacity.

## 2. Sign conventions (audit item 2B)

| Quantity | Location | + means | − means |
|---|---|---|---|
| `P_head_MW`, `Q_head_Mvar` | Feeder head at the TS breaker | TS → feeder | Feeder exports toward the TS bus |
| `P_dev_import_MW` | SP (Cedar Ridge connection to F-12) | Cedar Ridge imports from F-12 / F-14 | **Cedar Ridge is a net exporter** into the feeder |
| `P_source_MW` | Upstream source (TS equivalent) | Transmission supplies the TS bus | Net export to transmission |
| `pv_generation_MW` | PV-1 | Generation | – |
| `bess_discharge_MW` | BESS-1 | Discharging | Charging |
| `dev_load_MW` | All Cedar Ridge loads | Consumption | – |

Light-load solar case S4 (all loads at 30%, PV 2 MW):

| Item | Value |
|---|---|
| PV generation | +2.00 MW |
| Local Cedar Ridge load | 0.79 MW |
| Power at SP (`P_dev_import_MW`) | **−1.19 MW: Cedar Ridge exports into F-12** |
| F-12 head at the TS (`P_head_MW`) | **+1.81 MW: F-12 still imports from the TS** (its existing load absorbs the export) |
| Upstream source | +1.81 MW (no export to transmission) |

Phase 1's "reverse flow 1.21 MW" was the SP value. "Reverse flow" therefore applies only to the trunk segment SP–J1 and the DER branch. It does not apply to the F-12 head or the TS. The voltage rise at J4 caused by the PV is about 0.004 pu.

## 3. ALT-C dedicated feeder: each feeder reported separately (audit item 2C)

| Quantity (build-out peak, year 10) | F-12 | F-14 |
|---|---|---|
| Current at TS [A] | 253.5 | 89.8 |
| P [MW] | 11.69 | 4.16 |
| Q [Mvar] | 4.00 | 1.37 |
| S [MVA] | 12.36 | 4.38 |
| Loading [% of 329.5 A assumed planning limit] | 76.9 | 27.2 |
| Remaining capacity [A] / [MVA at 27.6 kV] | 76.0 / 3.63 | 239.7 / 11.46 |
| Minimum bus voltage [pu] | 1.002 | 1.007 |
| Losses [kW] | 88.2 | 50.5 |

Source power = 11.69 + 4.16 = 15.85 MW. That sum is the only place the two feeders are combined.

## 4. All scenarios: F-12 head

| Scenario | I [A] | % of 329.5 A | Vmin [pu] | Losses [kW] |
|---|---|---|---|---|
| S0 existing only | 218.0 | 66.2 | 1.005 | 65 |
| S1 phase 1 peak | 277.5 | 84.2 | 0.996 | 143 |
| S2 / ALT-A build-out | 346.8 | 105.3 | 0.988 | 232 |
| ALT-A2 (477 trunk) | 346.8 | 105.3 | 0.989 | 231 |
| S3 / ALT-B (1 MW flat discharge at peak) | 326.8 | 99.2 | 0.990 | 207 |
| ALT-C (F-12 only) | 253.5 | 76.9 | 1.002 | 88 |
| S4 light load + PV | 45.5 | 13.8 | 1.016 | 24 |

Three-phase fault levels (IEC 60909, maximum): TS 14.0 kA, SP 4.12 kA, J4 3.57 kA, N2 load centre 3.42 kA. They are the same in ALT-A and ALT-C, because F-14 has the same impedance as F-12.
