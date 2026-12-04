"""Standalone launcher script that works both inside the Lexo repo and as a copied folder."""

from __future__ import annotations

import sys
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent
_PARENT_DIR = _PKG_DIR.parent
if str(_PARENT_DIR) not in sys.path:
    sys.path.insert(0, str(_PARENT_DIR))

from lexo_proofreader.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
