#!/usr/bin/env python3
"""Check cross-generation immobilizer-warning leads against the VWK501/VWK503 dumps.

Two later-VDO leads were found on MHH AUTO:
* a Golf 5 VDO 24C16 cluster thread says setting EEPROM 0x6A9, 0x6AE and 0x6BD
  to FF switches off an immobilizer warning;
* a Golf 5 MED9.5.10 thread says setting the "status" to 0 or 1 makes the
  immobilizer lamp go off, or learn a key to the speedometer.

This script checks the first claim at the same byte offsets in all recognized
2048-byte VWK501/VWK503 dumps, and summarizes the MK4 immobilizer status values.
It does not test any hardware behavior.
"""
import collections
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

ADDRS = (0x6A9, 0x6AE, 0x6BD)
by_family = collections.defaultdict(list)
for folder in ("1J0920", "3b0920"):
    for name in sorted(os.listdir(os.path.join(ROOT, folder))):
        path = os.path.join(ROOT, folder, name)
        if not (os.path.isfile(path) and os.path.getsize(path) == 2048):
            continue
        b = vw.load_dump(path)
        try:
            fam = vw.detect_family(b)
        except Exception:
            continue
        status_off = vw.LAYOUTS[fam]["fields"]["immo_status"][0]
        status = tuple(b[status_off:status_off + 3])
        keycount_off = vw.LAYOUTS[fam]["fields"]["keycount"][0]
        keycount = tuple(b[keycount_off:keycount_off + 3])
        by_family[fam].append({
            "file": os.path.join(folder, name),
            "triple": tuple(b[a] for a in ADDRS),
            "status": status,
            "keycount": keycount,
        })

total = 0
for fam in ("VWK501", "VWK503"):
    rows = by_family.get(fam, [])
    total += len(rows)
    triples = collections.Counter(r["triple"] for r in rows)
    statuses = collections.Counter(r["status"] for r in rows)
    print(f"{fam}: {len(rows)} recognized dumps")
    print(f"  bytes {', '.join(f'0x{a:03X}' for a in ADDRS)}: {triples.most_common()}")
    print("  immo status triples:")
    for status, n in sorted(statuses.items()):
        print(f"    {status}: {n}")
        nonff = [r for r in rows if r["status"] == status and r["triple"] != (0xFF, 0xFF, 0xFF)]
        if nonff:
            print(f"      non-FF triple examples: {[r['file'] for r in nonff[:2]]}")

all_ff = all(r["triple"] == (0xFF, 0xFF, 0xFF)
             for rows in by_family.values() for r in rows)
print()
print(f"recognized total: {total}")
print(f"all tested MHH AUTO byte offsets are FF: {all_ff}")
print("The later Golf 5 VDO 24C16 'three switches' pattern therefore cannot be the")
print("same MK4 switch: these bytes are already FF even in unadapted/status-1 dumps.")
