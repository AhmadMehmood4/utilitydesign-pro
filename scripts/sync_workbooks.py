"""Report / apply WB1 -> WB2 synchronisation.  Usage:  python scripts/sync_workbooks.py [--write]"""
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
runpy.run_module("udp.econ.sync", run_name="__main__")
