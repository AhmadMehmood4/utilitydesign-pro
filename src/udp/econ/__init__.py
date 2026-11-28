"""Phase 3 engineering economics and project planning (udp.econ).

Single source of truth: data/inputs/design_basis.json (engineering) +
data/inputs/economics.json (financial / estimating assumptions) +
data/references/cost_database.csv (unit-cost library).  Engineering results are
READ from the stage-1 outputs (outputs/tables, outputs/schedules); a unit-cost or
financial change re-runs only this package (python -m udp.build --only econ).
"""
