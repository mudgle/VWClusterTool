#!/usr/bin/env python3
"""Tests for family/ROM-selected sweep-patch variants.

Checks the standard needle-sweep, LED sweep and LED FullSweep maps, the
availability helper used by the GUI, and applications on VWK501 10A4 / 92A3,
VWK503 00AE and a synthetic 88A6 half/full-FIS target.  It also verifies that
an unsupported ROM or a target with no valid factory patch is refused.
"""
import glob
import importlib.util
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


def P(*parts):
    return os.path.join(ROOT, *parts)


def load(path):
    b = vw.load_dump(path)
    return b, vw.detect_family(b)


def raises(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
        return False
    except Exception:
        return True


# --- map integrity ----------------------------------------------------------
check("standard map covers both families",
      set(vw.SWEEP_STANDARD) == {"VWK501", "VWK503"})
check("LED map covers both families",
      set(vw.SWEEP_LED) == {"VWK501", "VWK503"})
check("FullSweep map covers both families",
      set(vw.SWEEP_FULLSWEEP) == {"VWK501", "VWK503"})
for name, table in (("standard", vw.SWEEP_STANDARD),
                    ("LED", vw.SWEEP_LED),
                    ("FullSweep", vw.SWEEP_FULLSWEEP)):
    ok = True
    for fam, roms in table.items():
        for rom, data in roms.items():
            info = vw.parse_patch_bytes(data, fam)
            if not (info.get("valid") and info.get("rom_id") == rom and
                    len(data) >= int(info.get("total", 0))):
                ok = False
    check(f"all {name} blocks validate under their family/ROM ID", ok)
check("standard 00AE aliases the published block",
      vw.SWEEP_STANDARD["VWK503"]["00AE"] == vw.SWEEP503MH_00AE)
check("FullSweep 00AE aliases the published block",
      vw.SWEEP_FULLSWEEP["VWK503"]["00AE"] == vw.FULLSWEEP503MH_00AE)
check("VWK501 LED sweep and FullSweep both cover 92A3/00A4/10A4",
      {rom: len(vw.SWEEP_LED["VWK501"].get(rom, b""))
       for rom in ("92A3", "00A4", "10A4")} ==
      {"92A3": 386, "00A4": 370, "10A4": 386} and
      {rom: len(vw.SWEEP_FULLSWEEP["VWK501"].get(rom, b""))
       for rom in ("92A3", "00A4", "10A4")} ==
      {"92A3": 386, "00A4": 370, "10A4": 386})
check("VWK501 FullSweep also retains 00A7 and 88A6",
      {"00A7", "88A6"} <= set(vw.SWEEP_FULLSWEEP["VWK501"]))
check("88A6 FullSweep includes the extra two trailer bytes",
      len(vw.SWEEP_FULLSWEEP["VWK501"]["88A6"]) == 748 and
      vw.SWEEP_FULLSWEEP["VWK501"]["88A6"][-2:] == b"\xff\xff")

# --- family/ROM availability ------------------------------------------------
base10, fam10 = load(glob.glob(P("1J0920", "1J0920826AX*VDO_V13*.bin"))[0])
av10 = vw.sweep_availability(base10, fam10)
check("VWK501 10A4 has standard, LED and FullSweep variants",
      av10["standard"] and av10["led"] and av10["fullsweep"])
base92, fam92 = load(glob.glob(P("3b0920", "3B0920827A__*VDO_V05*.bin"))[0])
check("VWK501 92A3 has standard and FullSweep variants",
      vw.sweep_availability(base92, fam92)["standard"] and
      vw.sweep_availability(base92, fam92)["fullsweep"])
base00ae, fam00ae = load(P("analysis", "test503_golf.bin"))
check("VWK503 00AE has standard, LED and FullSweep variants",
      all((vw.sweep_availability(base00ae, fam00ae)[k]
           for k in ("standard", "led", "fullsweep"))))
base00b1, fam00b1 = load(P("analysis", "test503_passat.bin"))
check("VWK503 00B1 has no supported sweep variant",
      not any(vw.sweep_availability(base00b1, fam00b1)[k]
              for k in ("standard", "led", "fullsweep")))
base88, fam88 = load(glob.glob(P("3b0920", "3B0920807A*.bin"))[0])
check("VWK501 88A6 without a FIS display has no usable sweep",
      not any(vw.sweep_availability(base88, fam88)[k]
              for k in ("standard", "led", "fullsweep")))
base5703, fam5703 = load(glob.glob(P("3b0920", "3B0920926AX*.bin"))[0])
av5703 = vw.sweep_availability(base5703, fam5703)
check("VWK501 5703 has an invalid factory patch block",
      av5703["rom_id"] == "5703" and not av5703["patch_valid"])
check("VWK501 5703 has no enabled sweep variant",
      not av5703["standard"] and not av5703["led"] and not av5703["fullsweep"])

# --- family-specific mod availability --------------------------------------
check("current_mileage and seat_belt are VWK503-only",
      not vw.mod_family_supported("current_mileage", "VWK501") and
      not vw.mod_family_supported("seat_belt", "VWK501") and
      vw.mod_family_supported("current_mileage", "VWK503") and
      vw.mod_family_supported("seat_belt", "VWK503"))
check("full_sweep_501 remains a VWK501 legacy alias",
      vw.mod_family_supported("full_sweep_501", "VWK501") and
      not vw.mod_family_supported("full_sweep_501", "VWK503"))

# --- applications -----------------------------------------------------------
for label, base, fam, rom, base_off in (
        ("10A4", base10, fam10, "10A4", 0x4F4),
        ("92A3", base92, fam92, "92A3", 0x4F4),
        ("00AE", base00ae, fam00ae, "00AE", 0x4F6)):
    for mod, table in (("needle_sweep", vw.SWEEP_STANDARD),
                       ("full_sweep", vw.SWEEP_FULLSWEEP),
                       ("led_sweep", vw.SWEEP_LED)):
        if rom not in table.get(fam, {}):
            continue
        b = bytearray(base)
        vw.apply_one_mod(b, fam, mod)
        data = table[fam][rom]
        p = vw.parse_patch(b, fam)
        ok = (bytes(b[base_off:base_off + len(data)]) == data and
              p.get("valid") and p.get("rom_id") == rom and
              vw.checksum_status(b, fam)[2])
        check(f"{mod} selects the {fam} {rom} block", ok)

# The 88A6 block is 748 bytes although its header declares a 746-byte block;
# the reference layout writes both extra bytes.  Test with a synthetic FIS bit.
b = bytearray(base88)
dt = vw.LAYOUTS[fam88]["fields"]["display_type"][0]
b[dt] = (b[dt] & 0x0F) | 0x80
av = vw.sweep_availability(b, fam88)
check("synthetic VWK501 88A6 FIS target enables only FullSweep",
      av["patch_valid"] and av["fullsweep"] and
      not av["standard"] and not av["led"])
vw.apply_one_mod(b, fam88, "full_sweep")
data = vw.SWEEP_FULLSWEEP[fam88]["88A6"]
check("VWK501 88A6 FullSweep writes the full 748-byte range",
      bytes(b[0x4F4:0x4F4 + 748]) == data and
      vw.parse_patch(b, fam88).get("total") == 746 and
      vw.known_patch_label(b, fam88, vw.parse_patch(b, fam88)) is not None)

# A standard sweep must not be offered for 88A6, and a wrong ROM must fail.
b = bytearray(base88)
check("standard needle sweep refuses VWK501 88A6",
      raises(vw.apply_one_mod, b, fam88, "needle_sweep"))
b = bytearray(base5703)
check("needle sweep refuses VWK501 5703 without a valid patch",
      raises(vw.apply_one_mod, b, fam5703, "needle_sweep"))
b = bytearray(base00b1)
check("full sweep refuses VWK503 00B1",
      raises(vw.apply_one_mod, b, fam00b1, "full_sweep"))
b = bytearray(base00b1)
check("LED sweep refuses VWK503 00B1",
      raises(vw.apply_one_mod, b, fam00b1, "led_sweep"))
b = bytearray(base5703)
check("LED sweep refuses VWK501 5703 without a valid patch",
      raises(vw.apply_one_mod, b, fam5703, "led_sweep"))

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
