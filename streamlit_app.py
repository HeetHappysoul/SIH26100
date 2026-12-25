"""The public demo. Streamlit Community Cloud starts this file.

To use BidLens on your own computer, run: uv run python -m bidlens web
"""

import os
import sys
from pathlib import Path

# Set here, not in the host's settings, so a missed setting can't switch it off.
os.environ["BIDLENS_DEMO"] = "on"
sys.path.insert(0, str(Path(__file__).parent / "src"))

from bidlens.web.app import run_page  # noqa: E402

run_page()
