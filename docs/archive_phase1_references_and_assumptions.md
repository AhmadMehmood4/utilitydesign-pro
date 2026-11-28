# References and Assumptions Register (Phase 1)

Status key: **V** = verified from an accessible public source · **P** = proxy/placeholder pending a paywalled standard · **A** = engineering assumption · **T** = typical manufacturer value, verify against data sheet.

## References consulted
| ID | Reference | Accessible? | Used for |
|---|---|---|---|
| REF-01 | IESO, Markham–Richmond Hill regional planning letter of support (2017): York Region supplied from 230 kV via TSs to 27.6 kV distribution | Yes (public PDF) | Choice of 27.6 kV (ASM-S01) |
| REF-02 | CSA C235:19 *Preferred voltage levels for AC systems up to 50 000 V* — sets steady-state ranges at point of connection | No (paywalled) | Voltage criteria (ASM-S04, ASM-V01) |
| REF-03 | Hydro-Québec, "Influencing factors of power quality" — reproduces CAN3-C235-83 limits, e.g. 110–125 V normal for a 120 V supply | Yes | ASM-V01 |
| REF-04 | CSA C22.3 No. 1 *Overhead systems* | No (paywalled) | Loading, clearances, strength factors — **not yet applied; proxies used** |
| REF-05 | ANSI C2 (NESC) Rule 250B Heavy loading district; Table 253-1 Grade B load factors; Rule 261 strength factors | Values widely published; standard itself paywalled | Proxy values ASM-M01, M05, P02 |
| REF-06 | ANSI O5.1 *Wood poles* — designated fiber stress (western red cedar 6000 psi) and class dimensions | Paywalled | ASM-P01 (circumference assumed) |
| REF-07 | IEC 60909 short-circuit method as implemented in pandapower | Method documented in pandapower docs | Fault study |
| REF-08 | O. Reg. 22/04 (Electrical Distribution Safety), OEB Distribution System Code, Ontario Electrical Safety Code | Public | Regulatory context only |
| REF-09 | York Region utility relocation design guideline (york.ca/media/80256) | Public | Context for concept B |

## Assumptions
| ID | Item | Value | Status |
|---|---|---|---|
| ASM-S01 | Primary voltage | 27.6 kV 3φ 4-wire multigrounded | V (REF-01) + calculation |
| ASM-S02 | Source equivalent | 1.02 pu, 14 kA 3φ, X/R 15 | A (hypothetical) |
| ASM-S04 | MV planning band | 0.95–1.05 pu | A (REF-02 inaccessible) |
| ASM-S05 | Feeder planning limit | 50 % of 477 ACSR ampacity = 330 A | A — utility-specific; sensitivity study required |
| ASM-V01 | Customer voltage, normal | 110–125 V (120 V base) | V (REF-03), confirm vs C235:19 |
| ASM-C01..04 | ACSR Raven/Pigeon/Linnet/Hawk data | see `src/udp/conductors.py` | T |
| ASM-C05 | 1/0 Al 28 kV TRXLPE cable | R 0.64, X 0.16 Ω/km, 180 nF/km, 190 A | T |
| ASM-N05 | Padmount transformer impedances | 5.0–5.75 % | T |
| ASM-L01 | Residential diversified demand | D(n) = 3.5 + 6.5/√n kW/home | A (illustrative) |
| ASM-L02 | Home EV | 7.2 kW, 25 % coincidence | A |
| ASM-L03 | Commercial | Plaza 600 kW pf 0.92, school 250 kW pf 0.92 | A |
| ASM-L04 | DCFC hub | 150 kW/charger, 0.85 coincidence, pf 0.98 | A |
| ASM-L05 | Existing F-12 growth | 1.5 %/yr, 10 yr | A |
| ASM-L06 | Hourly shapes | `data/inputs/profiles.json` | A (illustrative) |
| ASM-M01 | Loaded case | 12.7 mm ice, 190 Pa, −17.8 °C, k 4.38 N/m | P (NESC Heavy proxy) |
| ASM-M02 | Max operating temp for sag | 75 °C | A (ampacity basis) |
| ASM-M05 | Tension limits | 60 % RBS loaded; 20 % RBS bare 15 °C; 33.3 % RBS bare −40 °C | P / A |
| ASM-M07 | Min. ground clearance | 6.0 m | **P — placeholder** |
| ASM-P01 | Pole | 45 ft WRC, f_b 41.4 MPa, GL circumference 1.016 m | P / A |
| ASM-P02 | Load / strength factors | wind 2.5, tension 1.65, φ 0.65 | P (NESC Grade B proxy) |
| ASM-P06 | Structure classes | tangent ≤2°, small angle ≤15°, large angle ≤60° | A |
| ASM-G01 | Max span | 45 m | A |
| ASM-G02 | Phase spacing | 0.76 / 0.76 / 1.52 m | A |
