# Overhead mechanical methods and limitations (Phase 2)

Source: `src/udp/mechanics.py`, `src/udp/sag_tension.py`, `src/udp/poles.py`. Outputs: `outputs/tables/p2_tension_sections.csv`, `p2_span_results.csv`, `p2_pole_results.csv`.

## Quantities: definitions

| Term | Symbol | Meaning in this project |
|---|---|---|
| Horizontal tension | H | Horizontal component of conductor tension. It is constant along a span and, under the ruling-span assumption, equal in every span of a tension section. |
| Total (support) tension | T | T = H + w·(y_support − y_lowpoint), the maximum along the span. It is checked against % RBS. |
| Transverse force | F_t | Horizontal force perpendicular to the line at a pole: the angle resultant 2H·sin(θ/2) per wire, plus wind on half of each adjacent span. |
| Longitudinal force | F_l | Horizontal force along the line: unbalanced tension (the full H per wire at a dead-end; about 0 at a tangent pole under the ruling-span method). |
| Vertical load | V | Conductor (and ice) weight over the weight span. Equipment weight is not included. |
| Ground-line bending moment | M | Σ F·h for the conductors, plus wind on the pole. Factored per the PROXY load factors. Transverse and longitudinal components are combined as a vector. |
| Assumed pole resistance | φM_cap | 0.65 × f_b·C³/(32π²), using the ASSUMED ground-line circumference and fibre stress. |

## Method
1. **Tension sections**: each line is split at dead-end and large-angle structures. Ruling span RS = √(ΣL³/ΣL).
2. **Stringing tension**: the largest horizontal tension at 15 °C that keeps every limit satisfied at RS: heavy-loaded ≤ 60% RBS, everyday ≤ 20%, and −40 °C ≤ 33.3%. Cold governs on these short spans. The phase conductor and the neutral are designed separately.
3. **Change of state**: catenary unstressed-length matching, cross-checked against the parabolic cubic (agreement within 1%, tested).
4. **Individual spans**: an inclined catenary for each span, using that section's H, the span's own length, and the actual support elevations (ground + attachment height). Clearance is the minimum over the span of conductor elevation minus ground elevation, for both phase and neutral, taking the worst of the 75 °C and ice-only cases.
5. **Pole loads**: each wire pulls toward the adjacent pole with force H. Wind acts on half of each adjacent span. Moments are summed at the attachment heights. A guy is required where the factored unguyed moment exceeds the assumed capacity, or at strain structures. Guy tension = factored tension moment ÷ guy attachment height ÷ sin(β). Number of guys = ⌈T_guy / (0.9 × RBS)⌉.

## Distinguishing span-level from line-wide values
`p2_span_results.csv` holds **individual-span** values (sag, clearance, support tension). H is a **section** value (ruling-span method). The column `calc_basis` states this for every span.

## Limitations (do not remove from any deliverable)
- Linear final modulus only. There is no creep, no separate aluminium and steel behaviour, no initial/final distinction, and no high-temperature knee point. A design-grade sag-tension calculation needs manufacturer stress-strain data (PLS-CADD or SAG10).
- The ruling-span method assumes free-swinging suspension. Pin and post insulators restrain longitudinal movement, so tensions in individual spans can differ.
- The loading case, load factors and strength factors are NESC-based PROXIES. CSA C22.3 No. 1 values were not available and were not verified.
- Wind is applied perpendicular to the line (worst case for transverse load). No wind-direction sweep, no oblique wind, no conductor blowout or swing-angle checks.
- No P-delta or non-linear pole analysis, no buckling check under guy compression, no foundation, anchor or soil assessment, and no crossarm, insulator or hardware strength checks.
- Terrain is flat in the baseline (no survey data). The synthetic terrain sensitivity shows that a 3 m embankment cuts the neutral clearance margin from 3.36 m to 0.80 m.
- Results are **screening values**. No statement of structural adequacy or code compliance is made.
