# Decision memo - Cedar Ridge 27.6 kV supply (HYPOTHETICAL, PRELIMINARY)

**Question.** Can existing feeder F-12 accommodate Cedar Ridge to build-out? If not, which technically feasible investment gives the best long-term outcome?

**Answer.** No. With Cedar Ridge on F-12 the head current exceeds the assumed planning limit (329.5 A = 50% of the 659 A conductor ampacity) from **2035** (analysis year 8) and reaches 346.8 A (105.3%) at build-out. The preferred alternative is **ALT-C, a new dedicated feeder F-14**, in service before winter 2035.

## Decision rule (fixed before results were inspected)
1. Apply **mandatory gates** (G1 planning limit every year, G2 voltage, G3 equipment loading, G4 for BESS periods: limit met with one 0.5 MW PCS block out, enough energy and recharge headroom). Infeasible strategies are not eligible, however cheap.
2. Rank the rest by **PV of lifecycle cost**.
3. If the cheapest is only **conditionally** feasible and an unconditionally feasible strategy is within **5%** of its PV (inside estimate uncertainty), prefer the unconditionally feasible one.
Weighted MCDA is reported for transparency but does not override the rule.

## Results (base case, real 2026 CAD, 4.3%, 30 years)
| Strategy | Status | PV lifecycle cost |
|---|---|---:|
| No reinforcement / ALT-A | INFEASIBLE (G1 from 2035) | $18.18 M |
| ALT-A2 (477 trunk) | INFEASIBLE (constraint is the F-12 head) | $18.53 M |
| **ALT-C new F-14** | **FEASIBLE** - dependencies: TS position, route/consents | **$30.04 M** |
| Staged BESS 1/4 → F-14 2036 | conditionally feasible (1-yr deferral) | $31.68 M |
| Staged BESS 1.5/4 → F-14 2038 | conditionally feasible | $30.92 M |
| Staged BESS 1.5/6 → F-14 2038 | conditionally feasible | $31.66 M |
| Staged BESS 2/4 → F-14 2041 | conditionally feasible (6-yr deferral) | $29.81 M |
| Staged BESS 2/8 → F-14 2041 | conditionally feasible | $31.50 M |

* The original ALT-B (1 MW / 4 MWh) cannot carry the year-10 requirement (≈0.87 MW) with one PCS block out; alone it only defers the feeder about one year. Every BESS strategy still needs F-14 later.
* The cheapest gate-passing strategy, staged 2 MW / 4 MWh, is **0.8% cheaper** than ALT-C - well inside the estimate uncertainty. Monte Carlo on cost (5,000 draws, seed 20261126): P(ALT-C cheaper) = **52%**. It is **conditionally** feasible: a complete BESS outage on a peak day leaves F-12 above the planning limit (Phase 2 case B2: −13.0 A at year 10).
* Step 3 of the rule therefore selects **ALT-C**. With a 0% tie band the rule would select staged 2/4 - the memo states this openly; the choice rests on firm capacity, not on a cost difference.

## Why ALT-C
Firm capacity without dependence on one device; ~240 A (≈10.9 MW at 0.95 pf) spare on F-14 at year 10 and 93 A relieved on F-12; lower losses; F-14 can later relieve F-12's own background growth (F-12 reaches its limit around 2055 under continued 1.5%/yr growth). MCDA: ALT-C ranks first in the Balanced, Lowest-lifecycle-cost, Expansion, Minimal-disruption and Reliability profiles; staged 2/4 ranks first only in the Lowest-initial-cost profile.

## What could change the decision (break-even, full model)
* BESS capital above ~1.07 × base, or F-14 capital below ~0.94 × base → ALT-C becomes the cheaper option as well.
* Real discount rate above ~3.7% favours deferral slightly; route length, F-14/TS position cost and BESS prices are the top drivers (tornado).
* If the TS feeder position or the F-14 route cannot be secured in time for 2035, a staged 2 MW BESS is a credible bridge (keep it as the fallback).

## Conditions and next steps
D1 confirm spare/expandable TS feeder position and capacity (host utility); D2 survey the F-14 route and start municipal consent; replace US-derived unit costs with host-utility unit costs; obtain the LDC planning criterion (50% is assumed); P&C study for the F-12/F-14 tie.

*Educational analysis of a hypothetical project. Not an engineering approval, not a funding recommendation, no professional seal.*
