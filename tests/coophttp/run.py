"""Run the exact same socket contract against the reusable callback driver."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "netpoll"))
from run import main as run_contract


if __name__ == "__main__":
    run_contract(ROOT / "examples" / "http_coop_callback.dp")
