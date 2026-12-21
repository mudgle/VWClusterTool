#!/usr/bin/env python3
"""Catalog the valid EEPROM memory-patch blocks in DashDumpEdit's type-100 resources.

DDE stores the needle-sweep/factory patches as hex-encoded strings in the
RT_STRING resources.  This script decodes each resource, validates the patch
block with the same checks as our tool, and writes a readable summary and a
JSON file.  It does not modify the DDE EXE or the resource files.
"""
import importlib.util
import json
import os
import re
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

RSRC_DIR = Path(ROOT) / "analysis" / "rsrc100"
GRAEME_HEX = Path(ROOT) / "analysis" / "sweep503mh_00AE.hex"
HAYPER_HEX = Path(ROOT) / "analysis" / "fullsweep503mh_00AE.hex"
VW501_HEX = {
    "92A3": Path(ROOT) / "analysis" / "vw501mh_led_fullsweep_92A3.hex",
    "00A4": Path(ROOT) / "analysis" / "vw501mh_led_fullsweep_00A4.hex",
    "10A4": Path(ROOT) / "analysis" / "vw501mh_led_fullsweep_10A4.hex",
}
OUT_TXT = Path(ROOT) / "analysis" / "dde_patch_resources.txt"
OUT_JSON = Path(ROOT) / "analysis" / "dde_patch_resources.json"


def leading_patch_bytes(raw: bytes) -> bytes:
    text = raw.replace(b"\x00", b"").decode("ascii", "ignore")
    m = re.match(r"[0-9A-Fa-f\s]+", text)
    if not m:
        return b""
    h = "".join(m.group(0).split())
    if len(h) % 2 or not h:
        return b""
    try:
        return bytes.fromhex(h)
    except ValueError:
        return b""


def signature(info: dict) -> tuple:
    return (info["rom_id"], info["header"].hex(" "), info["code_len"],
            info["data_len"], info["total"], info["always_flag"],
            info["trailer_value"], len(info["patches"]))


def main() -> int:
    if not RSRC_DIR.is_dir():
        print(f"missing resource directory: {RSRC_DIR}")
        return 1
    graeme = b""
    if GRAEME_HEX.exists():
        graeme = bytes.fromhex("".join(GRAEME_HEX.read_text().split()))
    hayperek = b""
    if HAYPER_HEX.exists():
        hayperek = bytes.fromhex("".join(HAYPER_HEX.read_text().split()))
    vw501 = {}
    for rid, path in VW501_HEX.items():
        if path.exists():
            vw501[rid] = bytes.fromhex("".join(path.read_text().split()))

    rows = []
    for f in sorted(RSRC_DIR.iterdir(), key=lambda p: p.name):
        if not f.is_file():
            continue
        raw = f.read_bytes()
        data = leading_patch_bytes(raw)
        if len(data) < 6:
            continue
        info = vw.parse_patch_bytes(data, "VWK503")
        if not info.get("valid"):
            continue
        total = int(info["total"])
        rows.append({
            "resource": f.name,
            "decoded_length": len(data),
            "header": info["header"].hex(" ").upper(),
            "rom_id": info["rom_id"],
            "code_len": info["code_len"],
            "data_len": info["data_len"],
            "total": total,
            "always_flag": bool(info["always_flag"]),
            "trailer": info["trailer"].hex(" ").upper(),
            "trailer_value": info["trailer_value"],
            "patch_count": len(info["patches"]),
            "rom_patches": [[f"0x{a:06X}", f"0x{v:02X}"] for a, v in info["patches"]],
            "matches_graeme": bool(graeme and total == len(graeme) and
                                   data[:total] == graeme),
            "matches_hayperek": bool(hayperek and total == len(hayperek) and
                                     data[:total] == hayperek),
            "matches_vw501": sorted(rid for rid, p in vw501.items()
                                    if total == len(p) and data[:total] == p),
        })
        if rows[-1]["matches_graeme"]:
            rows[-1]["known_patch"] = "Graeme86/Bodie sweep503mh"
        elif rows[-1]["matches_hayperek"]:
            rows[-1]["known_patch"] = "hayperek VWK503MH Led FullSweep"
        elif rows[-1]["matches_vw501"]:
            rows[-1]["known_patch"] = (
                "hayperek VW501MH Led FullSweep (" +
                ",".join(rows[-1]["matches_vw501"]) + ")")
        else:
            rows[-1]["known_patch"] = ""

    groups = {}
    for row in rows:
        key = (row["rom_id"], row["header"], row["code_len"], row["data_len"],
               row["total"], row["always_flag"], row["trailer_value"],
               row["patch_count"])
        g = groups.setdefault(key, {
            "rom_id": row["rom_id"],
            "header": row["header"],
            "code_len": row["code_len"],
            "data_len": row["data_len"],
            "total": row["total"],
            "always_flag": row["always_flag"],
            "trailer": row["trailer"],
            "trailer_value": row["trailer_value"],
            "patch_count": row["patch_count"],
            "rom_patches": row["rom_patches"],
            "resources": [],
            "decoded_lengths": [],
            "matches_graeme": row["matches_graeme"],
            "matches_hayperek": row["matches_hayperek"],
            "matches_vw501": row["matches_vw501"],
            "known_patch": row["known_patch"],
        })
        g["resources"].append(row["resource"])
        g["decoded_lengths"].append(row["decoded_length"])
        g["matches_graeme"] = g["matches_graeme"] or row["matches_graeme"]
        g["matches_hayperek"] = g["matches_hayperek"] or row["matches_hayperek"]
        g["matches_vw501"] = sorted(set(g["matches_vw501"]) | set(row["matches_vw501"]))
        if row["known_patch"]:
            g["known_patch"] = row["known_patch"]

    output = {
        "source": "DashDumpEdit v3.1.1 type-100 RT_STRING resources",
        "valid_patch_resources": len(rows),
        "unique_patch_groups": len(groups),
        "graeme_patch_resources": [r["resource"] for r in rows
                                   if r["matches_graeme"]],
        "hayperek_patch_resources": [r["resource"] for r in rows
                                     if r["matches_hayperek"]],
        "vw501_full_sweep_resources": {
            rid: [r["resource"] for r in rows if rid in r["matches_vw501"]]
            for rid in sorted(vw501)
        },
        "groups": list(groups.values()),
        "resources": rows,
    }
    OUT_JSON.write_text(json.dumps(output, indent=2), encoding="utf-8")

    lines = []
    lines.append("DashDumpEdit v3.1.1 patch-resource catalog")
    lines.append("==========================================")
    lines.append(f"Valid hex patch resources: {len(rows)}")
    lines.append(f"Unique patch signatures:  {len(groups)}")
    if graeme:
        matches = [r["resource"] for r in rows if r["matches_graeme"]]
        lines.append(f"Resources byte-identical to the Graeme/Bodie 00AE sweep patch: {', '.join(matches)}")
    if hayperek:
        matches = [r["resource"] for r in rows if r["matches_hayperek"]]
        lines.append(f"Resources byte-identical to the hayperek 00AE Led FullSweep patch: {', '.join(matches)}")
    for rid in sorted(vw501):
        matches = [r["resource"] for r in rows if rid in r["matches_vw501"]]
        lines.append(f"Resources with the hayperek VW501MH {rid} Led FullSweep block: {', '.join(matches)}")
    lines.append("")
    lines.append("Groups (ROM ID, header, code/data/total, always, trailer, patches):")
    for g in sorted(groups.values(), key=lambda x: (x["rom_id"], x["total"], x["header"])):
        lines.append(
            f"  ROM {g['rom_id']}  header {g['header']}  "
            f"code={g['code_len']} data={g['data_len']} total={g['total']}  "
            f"always={g['always_flag']}  trailer={g['trailer_value']} "
            f"({g['patch_count']} patches)  "
            f"resources={','.join(g['resources'])}  "
            f"graeme={g['matches_graeme']} hayperek={g['matches_hayperek']}  "
            f"vw501={','.join(g['matches_vw501']) or '-'}  "
            f"known={g['known_patch'] or '-'}")
    lines.append("")
    lines.append("Per-resource details:")
    for r in rows:
        lines.append(
            f"  {r['resource']:<7} decoded={r['decoded_length']:<4} "
            f"total={r['total']:<4} ROM={r['rom_id']} header={r['header']} "
            f"code={r['code_len']} data={r['data_len']} "
            f"always={r['always_flag']} trailer={r['trailer']} "
            f"patches={r['patch_count']} graeme={r['matches_graeme']} "
            f"hayperek={r['matches_hayperek']} vw501={','.join(r['matches_vw501']) or '-'} "
            f"known={r['known_patch'] or '-'}")
    OUT_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT_TXT} and {OUT_JSON}")
    print(f"valid resources={len(rows)} unique groups={len(groups)}")
    if graeme:
        print("Graeme patch duplicates: " +
              ", ".join(r["resource"] for r in rows if r["matches_graeme"]))
    if hayperek:
        print("hayperek patch duplicates: " +
              ", ".join(r["resource"] for r in rows if r["matches_hayperek"]))
    for rid in sorted(vw501):
        print(f"VW501 {rid} full-sweep resources: " +
              ", ".join(r["resource"] for r in rows if rid in r["matches_vw501"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
