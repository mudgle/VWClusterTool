#!/usr/bin/env python3
"""Entry point for the Editor-only GUI build variant.

The Apply mods workflow is embedded in the Editor tab; this launcher hides the
separate Apply mods tab while keeping the rest of the GUI unchanged.
"""
import sys

import vwcluster_gui


if __name__ == "__main__":
    raise SystemExit(vwcluster_gui.main(["--editor-only", *sys.argv[1:]]))
