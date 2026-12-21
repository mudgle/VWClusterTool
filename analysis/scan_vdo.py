#!/usr/bin/env python3
"""Scan every 2048-byte dump with the layout detector (not filename/VIN based)."""
import os, collections, importlib.util, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec); spec.loader.exec_module(vw)

files = []
for folder in ("1J0920", "3b0920"):
    for name in sorted(os.listdir(os.path.join(ROOT, folder))):
        p = os.path.join(ROOT, folder, name)
        if os.path.isfile(p) and os.path.getsize(p) == 2048:
            files.append((folder, name, p))
print("2048-byte files:", len(files))
fam_count = collections.Counter(); status = collections.defaultdict(collections.Counter)
msg = collections.Counter(); adapted = collections.Counter(); keys = collections.defaultdict(collections.Counter)
non_vdo = []; vdo_unrecognized = []; recognized = 0
for folder, name, p in files:
    b = vw.load_dump(p)
    try:
        fam = vw.detect_family(b)
    except Exception:
        if "VDO" in name.upper():
            vdo_unrecognized.append(name)
        continue
    recognized += 1
    fam_count[fam] += 1
    if "VDO" not in name.upper():
        non_vdo.append((fam, name))
    d = vw.immo_diagnosis(b, fam)
    status[fam][d["status_low"]] += 1
    if d["message_off"]: msg[fam] += 1
    if d["adapted"]: adapted[fam] += 1
    keys[fam][(d["keys_bank1"], d["keys_bank2"], d["keycount"][0] & 0x0F)] += 1
print("recognized:", recognized, "by family:", dict(fam_count))
print("recognized files without VDO in name:", len(non_vdo))
for fam, name in non_vdo[:30]:
    print("  ", fam, name)
print("VDO-named files NOT recognized as VWK501/VWK503:", len(vdo_unrecognized))
for n in vdo_unrecognized[:20]:
    print("  ", n)
print("status low nibbles:")
for fam in fam_count:
    print("  ", fam, dict(sorted(status[fam].items())))
print("message flag:", dict(msg), "adapted heuristic:", dict(adapted))
print("key-count combinations:")
for fam in fam_count:
    print("  ", fam, dict(keys[fam]))
json.dump({"files": [name for _, name, _ in files]}, open(os.path.join(ROOT, "analysis", "scan_vdo.json"), "w"), indent=1)
