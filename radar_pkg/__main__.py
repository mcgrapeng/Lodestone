# -*- coding: utf-8 -*-
"""Entry point for `python -m radar_pkg` and the `lodestone` console script.

The CLI lives in radar.py as a script (its argparse is inline under
`if __name__ == "__main__"`), so this module runs that file with our argv.
One implementation, two spellings.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

_RADAR_PY = Path(__file__).resolve().parent.parent / "radar.py"


def main() -> None:
    sys.argv = [str(_RADAR_PY), *sys.argv[1:]]
    runpy.run_path(str(_RADAR_PY), run_name="__main__")


if __name__ == "__main__":
    main()
