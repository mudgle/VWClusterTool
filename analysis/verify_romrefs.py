#!/usr/bin/env python3
"""Tests for the `romrefs` concatenated-ROM reference scanner.

A synthetic 6-bank ROM is built with the version header at mapped 0x2100 and
known 16-bit little-endian RAM references in bank 0, bank 1 and bank 2.  The
scanner's file-offset -> mapped/physical address mapping and its output are
checked; no real cluster ROM is used.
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
    def __init__(self, path):
        self.path = path
    def __enter__(self):
        return self.path
    def __exit__(self, *exc):
        return False


with ExistingWorkdir(os.path.join(ROOT, "analysis", "work")) as d:
    p = os.path.join(d, "romrefs_test.bin")
    data = bytearray([0xEA]) * 0x2E000
    data[0x100:0x10A] = b"VWK503MH\x00\xAE"
    data[0x200:0x202] = b"\x00\x01"              # bank 0 -> mapped 0x02200
    data[0x6100:0x6102] = b"\xA6\x15"            # bank 1 -> mapped 0x18100
    data[0xE200:0xE202] = b"\xBE\x15"            # bank 2 -> mapped 0x28200
    open(p, "wb").write(data)

    rc, out, err = run(["romrefs", p])
    check("romrefs exits 0", rc == 0)
    check("detects 6 banks", "6 banks" in out)
    check("prints the 0x2100 block at mapped 0x2100",
          "header at mapped 0x2100" in out and "VWK503MH" in out and
          "raw=56 57 4b 35 30 33 4d 48 00 ae" in out)
    check("prints the VWK503MH marker at file 0x100",
          "marker VWK503MH: mapped 0x02100 (file 0x00100)" in out)
    check("finds the bank-0 key reference",
          "0x0100 Keys: 1 hit" in out and
          "mapped 0x02200 (file 0x00200; physical 0x02200, bank 0, offset 0x2200)" in out)
    check("finds the bank-1 immo-status reference",
          "0x15A6 KeyCount/ImmoStatus: 1 hit" in out and
          "mapped 0x18100 (file 0x06100; physical 0x08100, bank 1, offset 0x100)" in out)
    check("finds the bank-2 immo-id reference",
          "0x15BE ImmoId: 1 hit" in out and
          "mapped 0x28200 (file 0x0E200; physical 0x10200, bank 2, offset 0x200)" in out)
    check("prints the disassembly hint", "disassemble around the candidates" in out)

    rc, out, err = run(["romrefs", p, "--addr", "0x15A6"])
    check("--addr restricts the search",
          rc == 0 and "0x15A6 KeyCount/ImmoStatus: 1 hit" in out and
          "0x0100 Keys" not in out)

    short = os.path.join(d, "romrefs_short.bin")
    open(short, "wb").write(b"\xEA" * 0x1000)
    rc, out, err = run(["romrefs", short])
    check("a too-short image fails cleanly",
          rc == 2 and "shorter than the 24 KB bank-0 chunk" in err)

    odd = os.path.join(d, "romrefs_odd.bin")
    open(odd, "wb").write(b"\xEA" * 0x6000)  # only bank 0
    rc, out, err = run(["romrefs", odd])
    check("a bank-0-only image fails cleanly",
          rc == 2 and "expected 3-6 banks" in err)

    for name in ("romrefs_test.bin", "romrefs_short.bin", "romrefs_odd.bin"):
        path = os.path.join(d, name)
        if os.path.exists(path):
            os.unlink(path)

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
