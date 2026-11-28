"""Background build runner:  python -m udp.app.runner <experiment-name>
Started by services.experiments.start_build in its own process so the UI stays responsive."""
import sys

from .services.experiments import run_build

if __name__ == "__main__":
    st = run_build(sys.argv[1])
    sys.exit(0 if st["state"] == "success" else 1)
