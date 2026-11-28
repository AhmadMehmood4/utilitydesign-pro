"""UtilityDesign Pro - Phase 4 engineering workstation (Streamlit).

Layers:
  views/      user interface (one module per page, render(ctx) only - no engineering maths)
  services/   application services: result loading (data), design-input editing (editor),
              experiment management and background builds (experiments, runner), schedule
              simulation (schedule), economics re-evaluation (econ), report generation (report)
  udp.*       the existing engineering engine (single source of truth)
Launch:  streamlit run src/udp/app/main.py   (or scripts\\launch_app.ps1)
"""
