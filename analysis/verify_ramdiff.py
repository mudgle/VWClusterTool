#!/usr/bin/env python3
"""Tests for the `ramdiff` command.

The tool compares two RAM/register dumps (normally kw1281test `DumpMem 0
0x2000`) and annotates the known VWK501MH 01.10 RAM fields.  These tests use
synthetic images; they verify the comparison/annotation code, not car
behavior.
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


class ExistingWorkdir:
    """Use the existing analysis/work directory; new dirs are sandbox-denied."""
    def __init__(self, path):
        self.path = path
    def __enter__(self):
        return self.path
    def __exit__(self, *exc):
        return False


with ExistingWorkdir(os.path.join(ROOT, "analysis", "work")) as d:
    pa = os.path.join(d, "led_on.bin")
    pb = os.path.join(d, "led_off.bin")
    pc = os.path.join(d, "short.bin")
    a = bytearray(0x2000)
    b = bytearray(a)
    for i in range(len(a)):
        a[i] = (i * 7 + 3) & 0xFF
    for off, old in ((0x0100, 0xA5), (0x0500, 0x00), (0x15A6, 0x06), (0x1801, 0x04)):
        a[off] = old
    b[:] = a
    b[0x0100] = 0x5A
    b[0x0500] = 0x01
    b[0x15A6] = 0x16
    b[0x1801] = 0x00
    open(pa, "wb").write(a)
    open(pb, "wb").write(b)
    open(pc, "wb").write(a[:0x1000])

    rc, out, err = run(["ramdiff", pa, pb])
    check("ramdiff exits 0", rc == 0)
    check("reports 4 changed bytes", "changed: 4" in out)
    check("reports 1 register-space change", "register-space changes (0x1800-0x1FFF): 1" in out)
    check("annotates the changed key byte", "0x0100:" in out and "[Keys]" in out)
    check("annotates the changed immo-status byte",
          "0x15A6:" in out and "[KeyCount/ImmoStatus]" in out)
    check("reports the register bit note",
          "0x1801: 0x04 -> 0x00 (bit 2 cleared)" in out)
    check("reports the other-RAM bit note",
          "0x0500: 0x00 -> 0x01 (bit 0 set)" in out)
    check("summarizes known field hits",
          "0x0100-0x013F Keys: 1" in out and
          "0x15A6-0x15AB KeyCount/ImmoStatus: 1" in out)
    check("does not claim the register bit is proof",
          "This is not proof" in out)

    rc, out, err = run(["ramdiff", pa, pa])
    check("identical files report no differences",
          rc == 0 and "no differences" in out)

    rc, out, err = run(["ramdiff", pa, pc])
    check("different lengths are rejected",
          rc == 2 and "differ in length" in err)

    rc, out, err = run(["ramdiff", pa, os.path.join(d, "missing.bin")])
    check("a missing file fails cleanly", rc != 0)

    many = bytearray(a)
    for i in range(10):
        many[0x1810 + i] = (a[0x1810 + i] + 1) & 0xFF
    pd = os.path.join(d, "many.bin")
    open(pd, "wb").write(many)
    rc, out, err = run(["ramdiff", pa, pd, "--max", "2"])
    check("--max limits the register-space listing",
          rc == 0 and "register-space changes (0x1800-0x1FFF): 10" in out and
          "8 more" in out)

    for name in ("led_on.bin", "led_off.bin", "short.bin", "many.bin"):
        p = os.path.join(d, name)
        if os.path.exists(p):
            os.unlink(p)

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
