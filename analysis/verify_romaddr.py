#!/usr/bin/env python3
"""Tests for the `romaddr` physical/mapped ROM address translator.

The patch-module data block uses physical ROM addresses; kw1281test DumpMem
uses mapped addresses.  The mapping is derived from the vwcluster README's
DumpMem bank sequence and PatchModule.md (whose last table rows appear to
contain typos/omissions).
"""
import contextlib
import importlib.util
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        print(f"PASS  {name}")
        passed += 1
    else:
        print(f"FAIL  {name}")
        failed += 1


def run(args):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = vw.main(args)
    return rc, out.getvalue(), err.getvalue()


# Physical -> mapped, from the published patch hooks and the bank windows.
for phys, mapped, bank, off in (
    (0x016686, 0x2E686, 2, 0x6686),
    (0x01452A, 0x2C52A, 2, 0x452A),
    (0x005749, 0x005749, 0, 0x5749),
    (0x018000, 0x38000, 3, 0x0),
    (0x028000, 0x58000, 5, 0x0),
    (0x007FFF, 0x07FFF, 0, 0x7FFF),
    (0x008000, 0x18000, 1, 0x0),
    (0x02FFFF, 0x5FFFF, 5, 0x7FFF),
):
    rc, out, err = run(["romaddr", "--mode", "physical", f"0x{phys:X}"])
    check(f"physical 0x{phys:05X} -> mapped 0x{mapped:05X}",
          rc == 0 and f"0x{phys:05X} as physical -> 0x{mapped:05X}" in out and
          f"bank {bank}" in out and f"offset 0x{off:X}" in out)

# Mapped -> physical, including the bank-0 window and the 0x8000 upper halves.
for mapped, phys, bank, off in (
    (0x2E686, 0x016686, 2, 0x6686),
    (0x58000, 0x028000, 5, 0x0),
    (0x18000, 0x008000, 1, 0x0),
    (0x07FFF, 0x007FFF, 0, 0x7FFF),
):
    rc, out, err = run(["romaddr", "--mode", "mapped", f"0x{mapped:X}"])
    check(f"mapped 0x{mapped:05X} -> physical 0x{phys:05X}",
          rc == 0 and f"0x{mapped:05X} as mapped -> 0x{phys:05X}" in out and
          f"bank {bank}" in out and f"offset 0x{off:X}" in out)

for label, args in (
    ("mapped 0x08000 is not a mapped ROM address",
     ["romaddr", "--mode", "mapped", "0x08000"]),
    ("mapped 0x20000 is not a mapped ROM address",
     ["romaddr", "--mode", "mapped", "0x20000"]),
    ("physical 0x30000 is not a physical ROM address",
     ["romaddr", "--mode", "physical", "0x30000"]),
):
    rc, out, err = run(args)
    check(label, rc == 0 and "not a" in out and "ROM address" in out)

# Auto mode shows both interpretations where both are valid.
rc, out, err = run(["romaddr", "0x005749"])
check("auto mode shows both interpretations for a bank-0 address",
      rc == 0 and out.count("as physical") == 1 and out.count("as mapped") == 1)

# Mode restricts the output to one direction.
rc, out, err = run(["romaddr", "--mode", "physical", "0x016686"])
check("--mode physical suppresses the mapped interpretation",
      rc == 0 and "as physical" in out and "as mapped" not in out)
rc, out, err = run(["romaddr", "--mode", "mapped", "0x2E686"])
check("--mode mapped suppresses the physical interpretation",
      rc == 0 and "as mapped" in out and "as physical" not in out)

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
