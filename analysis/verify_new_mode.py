#!/usr/bin/env python3
"""Tests for the status-04 New mode reset on VWK501 and VWK503."""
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


check("New mode action is registered", "new_mode" in vw.MODS and
      vw.MODS["new_mode"].get("arg") == "none")

for label, name in (("VWK501", "test501.bin"), ("VWK503", "test503_golf.bin")):
    path = P("analysis", name)
    b = vw.load_dump(path)
    fam = vw.detect_family(b)
    old = bytes(b)
    old_km = vw.odometer_km(b, fam)[0]
    old_key_copies = vw.immo_key_copies(b, fam)
    service_off, service_len = vw.LAYOUTS[fam]["fields"]["service"]
    service_before = old[service_off:service_off + service_len]

    vw.apply_one_mod(b, fam, "new_mode")
    diag = vw.immo_diagnosis(b, fam)
    key_copies = vw.immo_key_copies(b, fam)
    id_off, id_len = vw.LAYOUTS[fam]["fields"]["immo_id"]

    check(f"{label} new mode starts from a nonzero odometer", old_km > 0)
    check(f"{label} sets odometer to 0 km", vw.odometer_km(b, fam)[0] == 0)
    check(f"{label} sets status 04 and key count 0",
          diag["status"] == b"\x04" * 3 and
          diag["keycount"] == b"\x00" * 3)
    check(f"{label} clears both key banks",
          diag["keys_bank1"] == 0 and diag["keys_bank2"] == 0 and
          b[vw.LAYOUTS[fam]["fields"]["keys"][0]:
            vw.LAYOUTS[fam]["fields"]["keys"][0] + 64] == b"\xff" * 64)
    check(f"{label} clears both VIN copies",
          vw.vins(b, fam) == ("XXXXXXXXXXXXXXXXX", "XXXXXXXXXXXXXXXXX"))
    check(f"{label} sets immobilizer ID to VWZ7Z0 + FF in all copies",
          b[id_off:id_off + id_len] == (b"VWZ7Z0" + b"\xff" * 8) * 3)
    check(f"{label} zeroes the WFS key and preserves its 8th byte",
          all(copy[:7] == b"\x00" * 7 and copy[7] == old_copy[7]
              for copy, old_copy in zip(key_copies, old_key_copies)))
    check(f"{label} resets all SKC copies to 1000",
          vw.skc_copies(b, fam) == [1000, 1000, 1000])
    check(f"{label} sets the New mode bytes 0x000-0x01E",
          b[:0x1F] == b"\x09" + b"\x00" * 0x1E)
    check(f"{label} preserves the service record",
          bytes(b[service_off:service_off + service_len]) == service_before)
    check(f"{label} preserves a valid family and checksum",
          vw.detect_family(b) == fam and vw.checksum_status(b, fam)[2])

    again = bytearray(b)
    vw.apply_one_mod(again, fam, "new_mode")
    check(f"{label} New mode is idempotent", again == b)

print(f"\nRESULT pass={passed} fail={failed}")
raise SystemExit(0 if failed == 0 else 1)
