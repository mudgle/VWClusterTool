#!/usr/bin/env python3
"""Tests for the hayperek VW501MH Led FullSweep patches (92A3/00A4/10A4).

These are the three variants from
https://hayperek.pl/pl_pl/2024/12/07/vw501mh-led-fullsweep-patch/ (LGPL v3,
credits Bodie).  They are 386/370/386-byte blocks at VWK501 offset 0x4F4,
with five ROM-patch records and a 0x7F trailer (a superset mask, as shipped
by DDE too).  These tests check the embedded blocks, DDE-resource identity,
parser validation, applications to two compatible dumps, a synthetic 00A4
target, and the refusal cases.  They do not bench-test car behavior.
"""
import importlib.util
import os
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

PATCHES = {
    "92A3": vw.VW501_FULLSWEEP_92A3,
    "00A4": vw.VW501_FULLSWEEP_00A4,
    "10A4": vw.VW501_FULLSWEEP_10A4,
}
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


# --- embedded blocks, hex-file equality, DDE identity, parser checks --------
EXPECTED = {
    "92A3": {"total": 386, "code": 358, "data": 22, "dde": [("STR29", False)]},
    "00A4": {"total": 370, "code": 342, "data": 22,
             "dde": [("STR11", True), ("STR26", False)]},
    "10A4": {"total": 386, "code": 358, "data": 22, "dde": [("STR30", False)]},
}
for rid, patch in PATCHES.items():
    hex_file = Path(P("analysis", f"vw501mh_led_fullsweep_{rid}.hex"))
    check(f"{rid} constant equals the extracted hex file",
          patch == bytes.fromhex("".join(hex_file.read_text().split())))
    info = vw.parse_patch_bytes(patch, "VWK501")
    exp = EXPECTED[rid]
    check(f"{rid} parses valid with matching ROM ID / sizes / records",
          info.get("valid") and info.get("trailer_ok") and
          not info.get("trailer_exact") and info.get("rom_id") == rid and
          info.get("total") == exp["total"] and
          info.get("code_len") == exp["code"] and
          info.get("data_len") == exp["data"] and
          len(info.get("patches", [])) == 5 and
          info.get("always_flag") is False)
    check(f"{rid} code contains [patch and [hayperek] markers",
          b"[patch" in info["code"] and b"[hayperek]" in info["code"])
    for resource, exact in exp["dde"]:
        data = dde_resource(resource)
        if exact:
            check(f"{rid} equals DDE {resource}",
                  data == patch)
        else:
            check(f"{rid} equals the start of DDE {resource}",
                  data[:len(patch)] == patch)


# --- successful applications -------------------------------------------------
BASE_10A4 = P("1J0920",
              "1J0920826AX_KOMBI_WEGFAHRSP_VDO_V13_WVWZZZ1JZ3B003885_____VWZ6Z0B0077483.bin")
BASE_92A3 = P("3b0920",
              "3B0920827A__KOMBI_WEGFAHRSP_VDO_V05_WVWZZZ3BZ2E250388_____VWZ7Z0A4303458.bin")
BASE_88A6 = P("3b0920",
              "3B0920807A__KOMBI_WEGFAHRSP_VDO_V06_WVWZZZ3BZ2E275593_____VWZ7Z0A4420547.bin")

for rid, path in [("10A4", BASE_10A4), ("92A3", BASE_92A3)]:
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    base_p = vw.parse_patch(b, fam)
    check(f"base for {rid} has the matching factory patch",
          base_p.get("valid") and base_p.get("rom_id") == rid)
    check(f"base for {rid} is not already the full-sweep patch",
          vw.known_patch_label(b, fam, base_p) is None)
    vw.apply_one_mod(b, fam, "full_sweep_501")
    p = vw.parse_patch(b, fam)
    ok = (bytes(b[0x4F4:0x4F4 + len(PATCHES[rid])]) == PATCHES[rid] and
          p.get("valid") and p.get("rom_id") == rid and
          p.get("trailer_ok") and not p.get("trailer_exact") and
          vw.checksum_status(b, fam)[2])
    check(f"full_sweep_501 applies the {rid} block", ok)
    label = vw.known_patch_label(b, fam, p)
    check(f"known-patch label for {rid}", label is not None and rid in label)

# Build a synthetic 00A4 target from the 10A4 dump and the DDE 00A4 factory patch.
b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
fac = dde_resource("STR36")
fac_info = vw.parse_patch_bytes(fac, "VWK501")
fac_block = fac[:int(fac_info["total"])]
b[0x4F4:0x4F4 + len(fac_block)] = fac_block
check("synthetic target has an existing 00A4 factory patch",
      vw.parse_patch(b, fam).get("rom_id") == "00A4")
vw.apply_one_mod(b, fam, "full_sweep_501")
p = vw.parse_patch(b, fam)
check("full_sweep_501 selects the 00A4 block on a 00A4 target",
      bytes(b[0x4F4:0x4F4 + len(PATCHES["00A4"])]) == PATCHES["00A4"] and
      p.get("valid") and p.get("rom_id") == "00A4" and
      vw.checksum_status(b, fam)[2] and
      vw.known_patch_label(b, fam, p) is not None and
      "00A4" in vw.known_patch_label(b, fam, p))

# --- refusal cases -----------------------------------------------------------
b = vw.load_dump(P("analysis", "test503_golf.bin"))
fam = vw.detect_family(b)
check("full_sweep_501 refuses VWK503",
      raises(vw.apply_one_mod, b, fam, "full_sweep_501"))

b = vw.load_dump(BASE_88A6)
fam = vw.detect_family(b)
check("full_sweep_501 refuses an unsupported ROM ID (88A6)",
      raises(vw.apply_one_mod, b, fam, "full_sweep_501"))

b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
b[0x4F4:] = b"\x00" * (len(b) - 0x4F4)
check("full_sweep_501 refuses a target with no existing factory patch",
      raises(vw.apply_one_mod, b, fam, "full_sweep_501"))

b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
b[0x1F5] = 0x11  # no board computer / Lowline
check("full_sweep_501 refuses a Lowline/no-display cluster",
      raises(vw.apply_one_mod, b, fam, "full_sweep_501"))

b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
check("full_sweep_501 refuses off/revert", raises(vw.apply_one_mod, b, fam, "full_sweep_501=off"))

b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
check("apply_patch_block refuses a wrong expected ROM ID",
      raises(vw.apply_patch_block, b, fam, PATCHES["10A4"], "92A3", True))

b = vw.load_dump(BASE_10A4)
fam = vw.detect_family(b)
b[0x4F4:] = b"\x00" * (len(b) - 0x4F4)
msg = vw.apply_patch_block(b, fam, PATCHES["10A4"], expected_rom="10A4",
                           require_existing=False, check_display=False)
p = vw.parse_patch(b, fam)
check("apply_patch_block accepts a no-patch target with expected ROM 10A4",
      "replaced no patch" in msg and p.get("valid") and p.get("rom_id") == "10A4")

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
