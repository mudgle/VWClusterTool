#!/usr/bin/env python3
"""Implementation tests for the community-map fields/mods.

These tests check that our code writes the bytes documented by the public
"xxx 920 xxx" spreadsheet at the expected addresses/bits, and that the new
identify decoders read the documented strings/nibbles.  They do NOT verify the
hardware semantics of the sheet's claims; the sheet is community-maintained and
the new mods are not DDE- or bench-verified.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)


def P(*parts):
    return os.path.join(ROOT, *parts)


passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        print(f"PASS  {name}")
        passed += 1
    else:
        print(f"FAIL  {name}")
        failed += 1


# --- panel-number / software-version decoding --------------------------------
panel_cases = [
    ("test501", P("analysis", "test501.bin"), ("1J0920846C", "A4V08")),
    ("test503_golf", P("analysis", "test503_golf.bin"), ("1J0920927A", "A4V03")),
    ("test503_passat", P("analysis", "test503_passat.bin"), ("3B0920809C", "B5V03")),
    ("3B0920849C", P("3b0920", "3B0920849C__KOMBI_WEGFAHRSP_VDO_V04_WVWZZZ3BZ4E214278_____VWZ7Z0C8519877.bin"),
     ("3B0920849C", "B5V04")),
]
for name, path, expected in panel_cases:
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    check(f"{name} panel/version {expected!r}", vw.decode_panel(b, fam) == expected)


# --- display-type decoding ---------------------------------------------------
display_cases = [
    ("test501", P("analysis", "test501.bin"), (0x81, 8, 1)),
    ("test503_golf", P("analysis", "test503_golf.bin"), (0x41, 4, 1)),
    ("test503_passat", P("analysis", "test503_passat.bin"), (0x11, 1, 1)),
]
for name, path, expected in display_cases:
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    d = vw.decode_display_type(b, fam)
    check(f"{name} display type {expected}", (d["raw"], d["hi"], d["lo"]) == expected)


# --- community-map mods ------------------------------------------------------
mod_cases = [
    # name, source, mod, offset, expected byte
    ("501 display_type=none", P("analysis", "test501.bin"), "display_type=none", 0x1F5, 0x11),
    ("501 display_type=full:1", P("analysis", "test501.bin"), "display_type=full:1", 0x1F5, 0x81),
    ("501 clock=off", P("analysis", "test501.bin"), "clock=off", 0x1E6, 0xE3),
    ("501 can_source=0x82", P("analysis", "test501.bin"), "can_source=0x82", 0x065, 0x82),
    ("503 display_type=none", P("analysis", "test503_golf.bin"), "display_type=none", 0x222, 0x11),
    ("503 display_type=full:1", P("analysis", "test503_golf.bin"), "display_type=full:1", 0x222, 0x81),
    ("503 clock=off", P("analysis", "test503_golf.bin"), "clock=off", 0x218, 0xE3),
    ("503 can_source=0x81", P("analysis", "test503_golf.bin"), "can_source=0x81", 0x065, 0x81),
    ("501 can_source=0x83 both via CAN", P("analysis", "test501.bin"), "can_source=0x83", 0x065, 0x83),
]
for name, path, mod, off, expected in mod_cases:
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    vw.apply_one_mod(b, fam, mod)
    check(f"{name} -> 0x{expected:02X} at 0x{off:03X}", b[off] == expected)


# --- clock on/off roundtrip --------------------------------------------------
for name, path, off in [
    ("test501", P("analysis", "test501.bin"), 0x1E6),
    ("test503_golf", P("analysis", "test503_golf.bin"), 0x218),
]:
    b0 = vw.load_dump(path)
    fam = vw.detect_family(b0)
    b = bytearray(b0)
    vw.apply_one_mod(b, fam, "clock=off")
    off_ok = bool(b[off] & 0x02)
    vw.apply_one_mod(b, fam, "clock=on")
    on_ok = not (b[off] & 0x02)
    check(f"{name} clock off/on roundtrip", off_ok and on_ok and b == b0)


print()
print(f"RESULT pass={passed} fail={failed}")
sys.exit(1 if failed else 0)
