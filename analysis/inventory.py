#!/usr/bin/env python3
"""Inventory of cluster dumps: sizes, hashes, decoded metadata."""
import hashlib, os, sys, json, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ["1J0920", "3b0920"]

def sha(b):
    return hashlib.sha256(b).hexdigest()

rows = []
for folder in FOLDERS:
    d = os.path.join(ROOT, folder)
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if not os.path.isfile(p):
            continue
        b = open(p, "rb").read()
        r = {"folder": folder, "name": name, "size": len(b), "sha256": sha(b)[:16]}
        # device/family hints from filename
        r["family"] = "1J0" if folder == "1J0920" else "3B0"
        rows.append(r)

by_size = collections.Counter(r["size"] for r in rows)
print("SIZE COUNTS:", dict(sorted(by_size.items())))
print("TOTAL:", len(rows), "UNIQUE sha256(full):", len(set((open(os.path.join(ROOT,r['folder'],r['name']),'rb').read().__hash__()) for r in rows)))

# exact duplicate groups (full sha)
full = {}
for r in rows:
    b = open(os.path.join(ROOT, r["folder"], r["name"]), "rb").read()
    full.setdefault(hashlib.sha256(b).hexdigest(), []).append(r["folder"] + "/" + r["name"])
dups = {k: v for k, v in full.items() if len(v) > 1}
print("\nDUPLICATE GROUPS (identical content):", len(dups))
for k, v in dups.items():
    print("  ", k[:12], "->")
    for n in v:
        print("      ", n)

print("\nNON-2048 FILES:")
for r in sorted(rows, key=lambda x: (x["size"], x["folder"], x["name"])):
    if r["size"] != 2048:
        print(f"  {r['size']:5d}  {r['folder']}/{r['name']}")

with open(os.path.join(ROOT, "analysis", "inventory.json"), "w") as f:
    json.dump(rows, f, indent=1)
