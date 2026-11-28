# Engineering proposal (ILLUSTRATIVE) - Cedar Ridge 27.6 kV Distribution Extension

*Hypothetical project prepared as a portfolio exercise. It does not represent EME Utility Engineering LP or any utility, and contains no real commitments, fees or named staff.*

## 1. Understanding of the need
Cedar Ridge (430 homes in four subdivisions, a plaza, a school, an EV hub, 2 MW PV and a possible BESS) is to be supplied at 27.6 kV from the end of existing feeder F-12. Phase 2 studies show F-12 exceeds an assumed 50%-of-ampacity planning limit at build-out; Phase 3 shows the exceedance starts in 2035.

## 2. Scope of services (roles only)
| Stage | Activities | Deliverables |
|---|---|---|
| 1 Initiation | charter, data request, kick-off | charter, data register |
| 2 Planning study | model validation, load forecast, power flow / short circuit, BESS screening, alternatives, cost and lifecycle analysis | planning report, WB1-WB3, decision memo |
| 3 Surveys & approvals | F-14 route and topo survey, geotechnical, municipal consent / easements, TS position confirmation | survey base, consents |
| 4 Design | development OH/UG IFC, F-14 IFC, P&C design and settings, 60/90/IFC reviews | IFC packages, settings |
| 5 Procurement support | specifications, long-lead orders (padmounts ~60-75 wk, switchgear ~44 wk) | specifications, order schedule |
| 6-7 Construction support & commissioning | RFIs, site reviews, test plans, energization switching | commissioning records |
| 8 Closeout | as-builts, GIS update, lessons learned | closeout report |

## 3. Approach
Single source of truth (design basis → asset model → studies → GIS / CAD / schedules → estimate); mandatory gates before economics; transparent unit-cost library with classification of every source; Python ↔ Excel reconciliation; automated tests.

## 4. Schedule (conceptual)
135 weeks from initiation to closeout on the critical path (initiation → studies → decision gate → route survey → geotechnical → F-14 design → P&C → TS breaker procurement → TS position → commissioning → energization). Starting January 2027 this leaves margin before the 2035 need; see WB3 `02 Schedule` (latest start back-calculated from the in-service date).

## 5. Key assumptions and exclusions
See `docs/estimate_basis.md` and `docs/assumptions_register.csv`. The planning limit, F-14 route length, TS position availability and unit costs are assumptions to confirm with the host utility.

## 6. Risks
Top risks (WB3 `08 Risk Register`): TS feeder position (R-03), consents/easements (R-04), equipment lead times (R-05), unit-cost basis (R-06), load growth (R-01).
