"""The keep-fresh job's launcher: Windows Task Scheduler runs it with pythonw (no console window) and the
repo's Git folder, every 15 minutes (nh keepfresh on <repo>). No model: wk/keepfresh.py does the run."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wk import keepfresh  # noqa: E402

sys.exit(keepfresh.scheduled(sys.argv[1:]))
