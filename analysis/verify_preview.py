#!/usr/bin/env python3
"""Tests for non-writing apply previews, conflict detection and mod probing.

These are engine-level tests for the data used by the GUI's Preview button,
its conflict prompt and its dynamic palette gating.  No hardware claim is made.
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


def check(name, cond):
    global passed, failed
    if cond:
        print(f"PASS  {name}")
        passed += 1
    else:
        print(f"FAIL  {name}")
        failed += 1


passed = failed = 0

# --- preview basics ----------------------------------------------------------
path501 = P("analysis", "test501.bin")
path503p = P("analysis", "test503_passat.bin")
b501 = vw.load_dump(path501)
fam501 = vw.detect_family(b501)
original = bytes(b501)

p = vw.simulate_apply(b501, fam501, ["can_source=0x83"], [], False)
check("preview does not mutate its input", bytes(b501) == original)
check("can_source=0x83 preview changes 0x65 0x80 -> 0x83",
      len(p["steps"]) == 1 and p["steps"][0]["changes"] == [(0x65, 0x80, 0x83)])
expected = bytearray(b501)
vw.apply_one_mod(expected, fam501, "can_source=0x83")
check("preview final equals direct sequential apply", p["final"] == bytes(expected))
check("preview changed list matches final diff",
      p["changed"] == [(i, original[i], p["final"][i])
                       for i in range(len(original)) if original[i] != p["final"][i]])

# --- conflict and set-byte handling -----------------------------------------
p = vw.simulate_apply(
    b501, fam501, ["can_source=0x83", "speed_signal_can=off"], [], False)
check("same-address mods are reported as a conflict",
      any(c["address"] == 0x65 and c["earlier"] == "can_source=0x83" and
          c["later"] == "speed_signal_can=off" for c in p["conflicts"]))
check("later mod wins in final image", p["final"][0x65] == 0x82)
check("conflicting mods produce one final changed byte",
      p["changed"] == [(0x65, 0x80, 0x82)])

p = vw.simulate_apply(
    b501, fam501, ["can_source=0x83"], ["0x65=0x82"], False)
check("set-byte conflict with a mod is reported",
      any(c["address"] == 0x65 and c["later"] == "set-byte 0x65=0x82"
          for c in p["conflicts"]))
check("set-byte final value is present", p["final"][0x65] == 0x82)

# --- checksum preview --------------------------------------------------------
p = vw.simulate_apply(b501, fam501, [], ["0x220=0x00"], False)
check("checksum warning appears when a protected byte changes",
      bool(p["warnings"]) and not p["checksum"]["ok"])
p = vw.simulate_apply(b501, fam501, [], ["0x220=0x00"], True)
check("checksum fix step is shown",
      any(s["kind"] == "checksum" for s in p["steps"]))
check("checksum is valid after fix", p["checksum"]["ok"])

# --- errors and strict raw-value validation ---------------------------------
try:
    vw.simulate_apply(b501, fam501, [], ["0x65"], False)
    bad_set = False
except vw.ClusterError:
    bad_set = True
check("malformed set-byte is rejected", bad_set)

for modstr, name in (("can_source=0x84", "can_source=0x84"),
                     ("outside_temp=0x02", "outside_temp=0x02")):
    trial = bytearray(b501)
    try:
        vw.apply_one_mod(trial, fam501, modstr)
        rejected = False
    except vw.ModError:
        rejected = True
    check(name + " undocumented raw value is rejected", rejected)

# --- mod probes used by dynamic palette gating ------------------------------
p = vw.probe_mod_values(b501, fam501, "can_source", ["0x80", "0x81", "0x82", "0x83"])
check("probe finds a changing can_source candidate", p["available"] and p["changed"])
check("probe does not mutate its input", bytes(b501) == original)

p = vw.probe_mod_values(b501, fam501, "service_interval",
                        ["365:15000:15000:3000", "730:30000:50000:3000"])
check("probe finds a changing service-interval candidate", p["available"])

b503p = vw.load_dump(path503p)
fam503p = vw.detect_family(b503p)
p = vw.probe_mod_values(b503p, fam503p, "mfa_language",
                        ["0", "1", "2", "3", "4", "5", "6", "7", "8"])
check("MFA language is unavailable without MFA", not p["available"] and
      "MFA" in p["reason"])
p = vw.probe_mod_values(b503p, fam503p, "mfa_brightness",
                        [str(i) for i in range(1, 11)])
check("MFA brightness is unavailable with the wrong field pattern", not p["available"])
p = vw.probe_mod_values(b503p, fam503p, "welcome", ["on", "off"])
check("welcome is unavailable without its supported field", not p["available"])
p = vw.probe_mod_values(b503p, fam503p, "seat_belt", ["basic", "us", "euro"])
check("VWK503 seat-belt probe finds a working candidate", p["available"])

print()
print(f"RESULT pass={passed} fail={failed}")
sys.exit(1 if failed else 0)
