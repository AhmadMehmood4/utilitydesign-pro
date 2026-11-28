# Interview demo guide (about 12 minutes)

This walkthrough is for presenting UtilityDesign Pro in a technical interview. Say clearly at the start that the project is **hypothetical and preliminary** and that nothing in it has been reviewed or approved by a professional engineer.

## Before the interview

Do these once, the day before:

```powershell
cd <repository>
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1      # once: venv, packages, tests
powershell -ExecutionPolicy Bypass -File scripts\launch_app.ps1         # opens http://localhost:8501
```

- Optional: in Excel, open `excel\UDP_Lifecycle_Economic_Analysis.xlsx` (09 LCC Comparison) and `excel\UDP_Project_Planning.xlsx` (03 Gantt).
- Optional: run `scripts\validate_excel_native.ps1` so the Validation page shows the native Excel result.
- If `experiments\span38\` is absent, create it beforehand: Design → max span 38 → Experiments → Full → Run. This takes about 2 min here; it took 6 min on the Phase 3 Windows machine.

## The story in one sentence
"A new 430-home community at the end of feeder F-12: can F-12 take it, and if not, which reinforcement is technically feasible and best over its life cycle? The workstation answers that question from one engineering engine, with every assumption visible."

## Script

| Time | Page | What to show | Point to make |
|---|---|---|---|
| 0:00 | 1 Overview | Metric tiles; feeder-head current bar chart | F-12 reaches 346.8 A, which is 105% of an **assumed** 329.5 A planning limit, first exceeded in 2035. Voltage is not binding. Every tile is read from generated outputs, not typed in. |
| 1:30 | 3 Electrical | Pick S0, S2, ALT-A2, ALT-C; head-current chart; voltage profile | ALT-A2 (a bigger trunk) does not change the head current: the constraint is the head section. ALT-C moves the load to a new feeder, F-14. |
| 3:00 | 2 GIS | Toggle layers; hover a pole; measure a span | Local grid, not real geography. Attributes come from the asset model. |
| 4:00 | 4 Mechanical | Sag profile for S-T001-T002; utilization chart; flagged structures | Catenary sag per weather case. The clearance limit is a PLACEHOLDER, and the load factors are PROXIES, labelled as such. |
| 5:00 | 7 Economics → Decision | Gates table; ranking; tie band | The cheapest options fail gate G1. A staged BESS has the lowest PV but is only *conditionally* feasible. ALT-C is within 0.8 %, inside the 5 % tie band, so it is preferred. |
| 6:30 | 8 Sensitivity → Re-run | Set the tie band to 0 % and re-run → STAGED BESS 2/4; set it back | The decision depends on a stated rule, and the app shows exactly when it flips. Break-even: the discount rate at which the preference changes. |
| 7:30 | 9 Planning | Edit A630 from 52 to 62 weeks | The KPIs change from 135 to 145 weeks, M3 from week 127 to 137, completion to 2029-10-15, WB3 float from 278 to 268 weeks. The Gantt shows the baseline dotted. Press **Restore baseline durations**. |
| 8:30 | 9 Planning → Cost & schedule control | Budget bridge; EVM with "no data" | $33.46 M capital cost vs $31.60 M control budget: the difference is the N4 phase-2 works, explicitly bridged. Missing progress data is shown as "no data", not as zero. |
| 9:30 | 5 Design → 6 Experiments | Show span38 (or create "demo-disc7": discount rate 7 %, Economics mode, Run) | The experiment is isolated: its own folder, a lock, a background process, and baseline files hashed before and after. A failed build is never offered as a result. |
| 10:30 | 4 Mechanical with result set = span38 | Span histogram overlay: 53 → 61 poles, maximum span 37.6 m | Same engine, different input; the baseline is untouched. |
| 11:00 | 11 Assumptions & validation | Validation status | Layer 1 PASS, Layer 2 PASS, native Excel UNVERIFIED unless the script has been run. "I report what I could verify." |
| 11:30 | 10 Deliverables | Generate report → download HTML | An 11-section summary generated now from the current outputs. |

## Likely questions

| Question | Answer |
|---|---|
| Why a 50 % planning limit? | It is an assumed N-1 transfer-capacity criterion, labelled as such. With the host utility's real criterion, the need year would be recalculated (Design → planning limit). |
| Is this CSA compliant? | No compliance is claimed. The CSA values that could not be verified are replaced by labelled proxies and placeholders. |
| What was wrong with the Phase 3 workbooks? | A defined name `R` (reserved in Excel), and CF fills without bgColor. See `PHASE3_CORRECTION_REPORT.md`. Both are now caught by a structural validator that LibreOffice alone would have missed. |
