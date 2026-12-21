#!/usr/bin/env python3
"""Tests for the published VWK503MH 00AE needle-sweep patch support.

The patch is from Bodie/Graeme86's "sweep503mh" page and is byte-identical to
DashDumpEdit resources STR50/STR54/STR62/STR90/STR92.  These tests check the
embedded block, DDE-resource identity, parser validation, two successful
applications, and the refusal cases.  They do not bench-test car behavior.
"""
import importlib.util
import os
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

PATCH = vw.SWEEP503MH_00AE
passed = failed = 0


def P(*parts):
    return os.path.join(ROOT, *parts)


def check(name, cond):
    global passed, failed
    if cond:
        print(f"PASS  {name}")
        passed += 1
    else:
        print(f"FAIL  {name}")
        failed += 1


def raises(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
        return False
    except Exception:
        return True


def dde_resource(name):
    raw = Path(P("analysis", "rsrc100", name)).read_bytes().replace(b"\x00", b"")
    text = raw.decode("ascii", "ignore")
    return bytes.fromhex("".join(text.split()))


# --- embedded patch and DDE identity ----------------------------------------
graeme = bytes.fromhex("".join(Path(P("analysis", "sweep503mh_00AE.hex")).read_text().split()))
check("embedded patch equals Graeme hex file", PATCH == graeme and len(PATCH) == 452)
check("embedded patch equals DDE STR50", PATCH == dde_resource("STR50"))
check("embedded patch equals first 452 bytes of DDE STR54",
      PATCH == dde_resource("STR54")[:452])
check("DDE STR54 has 100 bytes of FF padding",
      len(dde_resource("STR54")) == 552 and set(dde_resource("STR54")[452:]) == {0xFF})

# --- parser validation -------------------------------------------------------
info = vw.parse_patch_bytes(PATCH, "VWK503")
check("patch parses and validates", info.get("valid") and info.get("trailer_ok"))
check("header / ROM ID / sizes / patch count",
      info["header"].hex(" ") == "56 1a a4 01 00 ae" and
      info["rom_id"] == "00AE" and info["code_len"] == 420 and
      info["data_len"] == 26 and info["total"] == 452 and
      len(info["patches"]) == 6 and info["always_flag"] is False)


# --- successful applications -------------------------------------------------
for name, path in [
    ("Midline test503_golf", P("analysis", "test503_golf.bin")),
    ("Highline 3B0920849C",
     P("3b0920",
       "3B0920849C__KOMBI_WEGFAHRSP_VDO_V04_WVWZZZ3BZ4E214278_____VWZ7Z0C8519877.bin")),
]:
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    vw.apply_one_mod(b, fam, "needle_sweep")
    p = vw.parse_patch(b, fam)
    ok = (bytes(b[0x4F6:0x4F6 + len(PATCH)]) == PATCH and p.get("valid") and
          p.get("rom_id") == "00AE" and p.get("code_len") == 420 and
          p.get("data_len") == 26 and len(p.get("patches", [])) == 6 and
          p.get("trailer_ok") and vw.checksum_status(b, fam)[2])
    check(f"needle_sweep applies to {name}", ok)
    label = vw.known_patch_label(b, fam, p)
    check(f"known-patch label for {name}", label is not None and "needle-sweep patch" in label)
    if name.startswith("Midline"):
        base = vw.load_dump(path)
        base_p = vw.parse_patch(base, fam)
        check("known-patch label is None on the unmodified base",
              vw.known_patch_label(base, fam, base_p) is None)

# --- refusal cases -----------------------------------------------------------
b = vw.load_dump(P("analysis", "test501.bin"))
fam = vw.detect_family(b)
check("needle_sweep refuses a VWK501 target without a valid factory patch",
      raises(vw.apply_one_mod, b, fam, "needle_sweep"))

b = vw.load_dump(P("analysis", "test503_passat.bin"))
fam = vw.detect_family(b)
check("needle_sweep refuses ROM ID 00B1", raises(vw.apply_one_mod, b, fam, "needle_sweep"))

b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
b[0x4F6:] = b"\x00" * (len(b) - 0x4F6)
check("needle_sweep refuses a target with no existing factory patch",
      raises(vw.apply_one_mod, b, fam, "needle_sweep"))

b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
b[0x222] = 0x11  # no board computer / Lowline
check("needle_sweep refuses a Lowline/no-display cluster",
      raises(vw.apply_one_mod, b, fam, "needle_sweep"))

b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
check("needle_sweep refuses off/revert", raises(vw.apply_one_mod, b, fam, "needle_sweep=off"))

b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
check("apply_patch_block refuses a wrong expected ROM ID",
      raises(vw.apply_patch_block, b, fam, PATCH, "00AB", True))

# A synthetic no-existing-patch target can be patched only when the ROM ID is
# supplied explicitly (the generic apply-patch --expect-rom path).
b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
b[0x4F6:] = b"\x00" * (len(b) - 0x4F6)
msg = vw.apply_patch_block(b, fam, PATCH, expected_rom="00AE",
                           require_existing=False, check_display=False)
p = vw.parse_patch(b, fam)
check("apply_patch_block accepts a no-patch target with expected ROM 00AE",
      "replaced no patch" in msg and p.get("valid") and p.get("rom_id") == "00AE")

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
