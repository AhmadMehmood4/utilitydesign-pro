# Estimate basis and economic methodology - Phase 3 (Rev C)

**HYPOTHETICAL PROJECT - PRELIMINARY CONCEPTUAL ESTIMATE - EDUCATIONAL.** Not a quotation, not a bid, not a funding recommendation. No supplier, contractor or utility was contacted; no quotation was obtained.

## 1. Purpose, scope and maturity
* **Purpose:** compare the capital and lifecycle cost of technically feasible ways to supply Cedar Ridge (ALT-A, ALT-A2, ALT-B and BESS sub-alternatives, ALT-C) and support the choice of a preferred alternative.
* **Scope:** utility distribution works for the development (OH trunk/branch, risers, switchgear, padmount transformers, UG cable, civil allowance), the incremental works of each alternative, separately priced labour, indirects and contingency.
* **Maturity:** conceptual / screening. Quantities come from a preliminary design model; unit costs come from public benchmarks (mostly US utility planning estimators) converted to CAD, plus illustrative allowances. **No AACE estimate class is claimed.**
* **Base date / currency / location:** 2026-Q4, Canadian dollars, real terms; hypothetical site in southern Ontario (GTA/York Region).
* **HST:** excluded - Ontario HST is assumed recoverable through input tax credits by a registered utility (assumption, not tax advice).

## 2. Quantities (traceable)
`04 BOM` in WB1 / `outputs/econ/bom_priced.csv`. Every row carries the quantity source (`material_takeoff.csv`, `pole_schedule.csv`, `span_schedule.csv`, `transformer_schedule.csv`, `ug_cable_schedule.csv`, `equipment_schedule.csv`, design basis key), asset IDs, drawing numbers and an allocation:
COMMON, FUTURE (N4, phase 2), ALLOWANCE (civil), ALT-A2, ALT-B (BESS, parameterised by size), ALT-C, TEMPORARY, OPTIONAL (not priced), EXCLUDED (not priced). An inclusion/exclusion matrix by strategy is on `04 BOM`.

### Double-counting rules
| Rule | Content |
|---|---|
| DC-01 | OH line = installed structures (poles × POLE-HONI) + per-km remainder (OH-LINE-NEW − 22.2 poles/km × POLE-HONI base). Poles, conductor, framing, insulators, crossarms, guys, anchors and grounds from the takeoff are MEMO rows. This lets a pole-count change (max span 45 → 38 m: 53 → 61 poles) change the cost. The decomposition is an **assumption**. |
| DC-02 | Riser equipment priced per riser; the riser pole is also an OH structure (small, conservative overlap). |
| DC-03 | Labour priced separately only for commissioning, tie-in and temporary switching - all other labour is inside installed rates. |
| DC-04 | BESS site adders kept low because NREL power/BOS costs already include part of that scope. |
| DC-05 | Indirect percentages apply only to items whose source rate excludes overheads/EPC (`includes_overheads = N`). |
| DC-06 | DER-owner assets (PV-1, TX-PV, PV share of REC-DER) excluded; a BESS interconnection recloser is carried in ALT-B only. |

## 3. Unit-cost library (CAD, base date)
Source data: `data/references/cost_database.csv` (ID, unit, low/base/high, source currency and year, URL, location, whether installation/labour/shipping/overheads are included, confidence, limitations, classification). CAD values are produced by formulas (WB1 `03 Unit Cost Library`):
`CAD = source × unit conversion × FX (USD only) × (1 + escalation)^(2026 − source year)`.

| Item | Unit | Low | Base | High | Classification | Source year/currency |
|---|---|---:|---:|---:|---|---|
| OH-LINE-NEW (all-in 3-ph OH line) | km | 977,214 | 1,258,950 | 1,302,363 | adjusted international | 2026 USD (low = CMP 2022) |
| POLE-HONI (installed structure) | ea | 11,477 | 20,663 | 20,663 | verified public | 2024 CAD |
| OH-SW-GANG | ea | 86,497 | 86,497 | 86,497 | historical benchmark | 2022 USD |
| RECLOSER | ea | 202,609 | 213,088 | 223,568 | adjusted international | 2026 USD |
| PMS-SWGR | ea | 209,595 | 370,285 | 530,974 | adjusted international | 2026 USD |
| TX-3PH-PAD (75-2,500 kVA, interpolated by kVA) | ea | 41,919 | 125,757 | 209,595 | adjusted international | 2026 USD |
| TX-1PH-PAD (incl. minipad) | ea | 13,973 | 27,946 | 41,919 | adjusted international | 2026 USD |
| RISER-3PH | ea | 55,892 | 57,289 | 58,687 | adjusted international | 2026 USD |
| UG-CABLE-DUCT | km | 600,083 | 690,095 | 780,107 | adjusted international | 2026 USD |
| UG-1PH-FACTOR | factor | 0.45 | 0.60 | 0.80 | illustrative allowance | - |
| CIV-TRENCH | m | 150 | 250 | 400 | illustrative allowance | - |
| FDR-POSITION | ea | 800,000 | 1,500,000 | 3,000,000 | illustrative allowance | - |
| PC-RELAY / PC-SETTINGS | ea | 94,360 / 35,385 | | | historical benchmark | 2022 USD |
| METERING-COMMS | lot | 50,000 | 120,000 | 250,000 | illustrative allowance | - |
| ROW-EASEMENT | km | 20,000 | 75,000 | 250,000 | illustrative allowance | - |
| BESS-ENERGY | kWh | 355 | 482 | 679 | adjusted international | 2024 USD |
| BESS-POWER | kW | 548 | 744 | 1,048 | adjusted international | 2024 USD |
| BESS-FIRE-CIVIL | × BESS equipment | 0.05 | 0.10 | 0.18 | illustrative allowance | - |
| LAB-LINE (wage) / LAB-LOADED | h | 30.6 / 67.3 | 46.4 / 102.0 | 63.9 / 140.5 | verified public wage × illustrative multiplier 2.2 | 2025 CAD |
| ENERGY-PRICE (loss valuation) | MWh | 57.51 | 127.91 | 160 | verified public (high illustrative) | 2026 CAD |
| OH-UPSIZE-PCT (ALT-A2) | factor | 0.05 | 0.10 | 0.18 | illustrative allowance | - |

**FX:** 1.3973 CAD/USD = 2025 annual average (Federal Reserve G.5A via FRED, series AEXCAUS); sensitivity 1.35-1.45.
**Escalation:** Statistics Canada's Electric Utility Construction Price Index table (18-10-0047) was last released in 2017, so it is not used; an **illustrative 3%/yr** index converts older source values to 2026. Sources dated 2026 are not escalated.
**BESS:** NREL 2025 update - 2024 energy cost $241/kWh and power cost $372/kW (utility-scale, 60 MW reference), × FX × escalation × an **illustrative small-system factor** (1.2 / 1.35 / 1.6) for a 1-2 MW distribution-sited system, × NREL's 2026 low/mid/high ratio (255/308/366). NREL's breakdown is only energy vs power; cells, BMS, enclosure, PCS and BOP are inside those two lines. MV transformer (TX-3PH-PAD at 1,500 kVA/MW), recloser, site adders (pad, fencing, fire-system interface, EMS/SCADA), commissioning labour and UG cable are separate lines. O&M = 4% of power-related capital per year (NREL; intended to fund augmentation); calendar life 15 years (NREL); replacement real cost change −2%/yr (illustrative); decommissioning 5% (illustrative).
**Dedicated feeder:** 8.0 km route **assumed** (design basis F-14 length; GIS geometry is schematic), structures at 22.2 per km, TS feeder-position **allowance** (illustrative; assumes a spare/expandable position - no new TS), relays/settings (CMP 2022), metering/SCADA and easements (illustrative), mid-route switch, tie-in/temporary switching labour.

## 4. Indirects and contingency
| Item | Base | Applied to |
|---|---:|---|
| Engineering & design | 8% | direct subtotal of items whose rate **excludes** overheads (DC-05) |
| PM / construction management | 5% | same |
| Owner's costs | 3% | same |
| Contingency | 15% / 25% / 40% (low/base/high) | direct + indirect of each allocation |

These percentages are **illustrative allowances**, not verified benchmarks.

## 5. Capital results (base, CAD 2026, excl. HST)
| | Low | Base | High |
|---|---:|---:|---:|
| Common, year 0 (incl. civil allowance) | 8.08 M | 13.96 M | 21.12 M |
| Common, phase 2 (N4) | 0.97 M | 1.85 M | 3.12 M |
| ALT-A2 increment | 0.09 M | 0.30 M | 0.63 M |
| ALT-B increment (1 MW / 4 MWh) | 2.97 M | 4.44 M | 7.32 M |
| ALT-C increment (F-14 + temporary) | 9.67 M | 17.64 M | 25.38 M |

Low/base/high totals are sums of item values (not statistical); Monte Carlo percentiles are in WB2 `12 Risk-Adjusted`.

## 6. Forecast and engineering inputs to the economics
`udp.econ.forecast` solves the pandapower model for every year 0-30 in the phase-1 and build-out development states (development on F-12, and ALT-C) and interpolates by the development ramp (phase 1 at year 0 → build-out at year 10). Existing load grows 1.5%/yr (design basis) and, as an assumption, continues at 1.5%/yr after year 10. Year-10 results reproduce Phase 2 (F-12 346.8 A; ALT-C F-12 253.5 A, F-14 89.8 A). Results are cached (`outputs/tables/p3_load_forecast.csv`, keyed by the relevant basis sections), so a cost or financial change never re-solves the network.

**BESS requirement per year** uses the hourly design-day shape from the Phase 2 quasi-static BESS simulation, scaled to each year's planning peak, and the solved sensitivity of head current to BESS output (20.03 A/MW from S2 vs S3). Gates: one PCS block (0.5 MW) out, nameplate energy ≥ requirement, recharge energy below the 85% charge ceiling. Validation against the hourly power-flow sizing grid (16 power/energy points at year 10): **16/16 agree**.

## 7. Lifecycle conventions
Real terms; real discount rate **4.3%** (OEB 2026 deemed WACC 6.40% nominal deflated by 2% inflation); sensitivity 2-10%. Year 0 = 2027, study period 30 years (25 tested). Cash flow in year t discounted by 1/(1+r)^t, so year-0 capital is undiscounted; workbooks use SUMPRODUCT with an explicit discount-factor column, never `NPV()` (which would treat year 0 as year 1). Capital is spent the year before the need year; O&M 1%/yr of capital (illustrative); residual value straight-line over 45 years (common) / 50 years (feeder); BESS retired when the feeder enters service, credited at 50% of remaining book value (illustrative, sensitivity 0-100%). Losses: peak loss kW from the forecast × 8760 × LLF (0.3 LF + 0.7 LF², LF 0.55) × $127.91/MWh. A nominal view (flows × (1+i)^t at (1+r)(1+i)−1) gives the identical PV (tested). No market revenue for the BESS in the base case; no IRR or payback is forced.

## 8. Python vs Excel roles and reconciliation
* **Python (`udp.econ`) is the single source of truth** for the deliverables: cost library, BOM, CAPEX, forecast, lifecycle, gates, decision, sensitivity, Monte Carlo, MCDA, schedule.
* **Excel** reproduces the deterministic chain with live formulas (WB1 library → BOM → CAPEX → summary; WB2 forecast → BESS gates → cash flows → PV/EAC → decision; WB3 CPM) so a reviewer can change an input and see the effect. One-way tornado, two-way tables, break-even and Monte Carlo are Python results written as values (they need the full model).
* **Reconciliation:** WB1 `12 Summary` and WB2 `09 LCC Comparison` carry Python values and a CHECK cell. After each build the workbooks are recalculated with LibreOffice (headless) and compared with Python (`outputs/econ/excel_validation.json`; tolerance 1×10⁻⁶ relative). Current result: **PASS** for all three workbooks, 0 formula errors.
* **Sync:** `python scripts/sync_workbooks.py` compares WB1 with WB2 `02 CAPEX Inputs`; `--write` copies WB1 values into WB2 (WB2 has no external links). Changes meant to persist belong in `cost_database.csv` / `economics.json`.

## 9. Exclusions
Land; financing/AFUDC; TS transformer capacity upgrades or a new TS; customer secondary services and customer-owned equipment; DER-owner assets; cost allocation / capital contribution under the Distribution System Code; HST; escalation to the year of expenditure in the real analysis; market revenue for the BESS.

## 10. Main uncertainties
F-14 route length and TS feeder-position cost; BESS prices at 1-2 MW scale; US-derived unit costs vs Ontario 27.6 kV practice; load growth; the assumed 50% planning limit. See WB2 `10 Sensitivity` and `docs/decision_memo.md`.
