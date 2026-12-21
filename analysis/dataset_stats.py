#!/usr/bin/env python3
"""Final dataset statistics for all 2048-byte dumps recognized as VWK501/VWK503."""
import os, collections, importlib.util
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec); spec.loader.exec_module(vw)

files = []
for folder in ("1J0920", "3b0920"):
    for name in sorted(os.listdir(os.path.join(ROOT, folder))):
        p = os.path.join(ROOT, folder, name)
        if os.path.isfile(p) and os.path.getsize(p) == 2048:
            files.append((folder, name, p))
fam_count = collections.Counter(); status = collections.defaultdict(collections.Counter)
msg = collections.Counter(); adapted = collections.Counter(); keys = collections.defaultdict(collections.Counter)
patch_valid = collections.defaultdict(collections.Counter); romids = collections.defaultdict(collections.Counter)
checksum = collections.Counter(); total = 0
for folder, name, p in files:
    b = vw.load_dump(p)
    try:
        fam = vw.detect_family(b)
    except Exception:
        continue
    total += 1
    fam_count[fam] += 1
    d = vw.immo_diagnosis(b, fam)
    status[fam][d["status_low"]] += 1
    if d["message_off"]: msg[fam] += 1
    if d["adapted"]: adapted[fam] += 1
    keys[fam][(d["keys_bank1"], d["keys_bank2"], d["keycount"][0] & 0x0F)] += 1
    pr = vw.parse_patch(b, fam)
    patch_valid[fam]["valid" if pr["valid"] else "invalid"] += 1
    if pr["valid"]: romids[fam][pr["rom_id"]] += 1
    checksum["ok" if vw.checksum_status(b, fam)[2] else "bad"] += 1

print("2048-byte files:", len(files))
print("recognized VWK501/VWK503:", total, dict(fam_count))
print("status low nibble per family:")
for fam in fam_count: print("  ", fam, dict(sorted(status[fam].items())))
print("message/beep flag:", dict(msg))
print("adapted heuristic:", dict(adapted))
print("key-count (bank1, bank2, keycount low) per family:")
for fam in fam_count: print("  ", fam, dict(keys[fam]))
print("patch valid/invalid and ROM IDs:")
for fam in fam_count:
    print("  ", fam, dict(patch_valid[fam]), dict(romids[fam]))
print("checksum:", dict(checksum))
