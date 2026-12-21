#!/usr/bin/env python3
"""Console entry point for the VW cluster tool.

Sets a black console background with light text on Windows and then runs the
normal command-line interface.
"""
import os
import sys

import vwcluster_tool as engine


def _set_black_console():
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        kernel32.SetConsoleTextAttribute(handle, 0x0007)  # black background, light gray text
        kernel32.SetConsoleTitleW("VW Cluster Tool")
    except Exception:
        pass


def main():
    _set_black_console()
    return engine.main()


if __name__ == "__main__":
    raise SystemExit(main())
