#!/usr/bin/env python3
"""Classify 2048-byte VDO dumps as VWK501/VWK503 and decode known fields."""
import os, re, json, hashlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ["1J0920", "3b0920"]

L501 = dict(keys=0x020, immo_key=0x072, keycount=0x08A, immo_status=0x08D,
            immo_id=0x0A2, skc=0x0CC, vin1=0x0D2, vin2=0x0E4,
            odo=0x0F5, cluster_id=0x398, access=0x436, patch=0x4F4)
L503 = dict(keys=0x070, immo_key=0x0B0, keycount=0x0C8, immo_status=0x0CB,
            immo_id=0x0E0, skc=0x10A, vin1=0x110, vin2=0x122,
            odo=0x133, cluster_id=0x3CC, access=0x056, patch=0x4F6)

def printable_ascii(b):
    return ''.join(chr(c) if 32 <= c < 127 else '.' for c in b)

def count_printable(b, lo=32, hi=126):
    return sum(1 for c in b if lo <= c <= hi)

def viable_vin(b, off):
    seg = b[off:off + 17]
    s = printable_ascii(seg)
    # VIN starts with W, has mostly alnum
    return count_printable(seg) >= 12 and (s.startswith('W') or s.startswith('X') or re.match(r'^[A-HJ-NPR-Z0-9]{17}$', s) is not None)

def viable_immo(b, off):
    seg = b[off:off + 14]
    s = printable_ascii(seg)
    return s.startswith('VWZ')

def decode_odo(b, off):
    # 7-byte checksum at off, then 8 x 16-bit little-endian counters at off+7
    words = [int.from_bytes(b[off + 7 + 2*i: off + 9 + 2*i], 'little') for i in range(8)]
    # km approx = max(0, 65535-min)*(?) ; known formula: value = (0xFFFF - min(word)) * 2? plus count of blocks
    # The odometer counts down: each block decremented in rotation. Reconstruct:
    # total = sum(0xFFFF - w for w in words) ? Let's compute raw stats.
    return words

def classify(b):
    # check both layouts
    vin501 = viable_vin(b, L501['vin1']) or viable_vin(b, L501['vin1'] - 0)  # VIN1 17 bytes at D2
    vin503 = viable_vin(b, L503['vin1'])
    immo501 = viable_immo(b, L501['immo_id'])
    immo503 = viable_immo(b, L503['immo_id'])
    # access level obfuscation valid? level = (0xE2 - b)/0x0F or (0xC0 - b)/0x0F
    def access_valid(b, off):
        ok = 0
        for k in range(16):
            if (0xE2 - k*0x0F) & 0xFF == b[off] or (0xC0 - k*0x0F) & 0xFF == b[off]:
                ok += 1
        return ok
    a501 = access_valid(b, L501['access'])
    a503 = access_valid(b, L503['access'])
    score501 = (2 if vin501 else 0) + (2 if immo501 else 0) + a501
    score503 = (2 if vin503 else 0) + (2 if immo503 else 0) + a503
    return score501, score503, dict(vin501=vin501, vin503=vin503, immo501=immo501,
                                    immo503=immo503, a501=a501, a503=a503)

def main():
    rows = []
    for folder in FOLDERS:
        d = os.path.join(ROOT, folder)
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if not os.path.isfile(p):
                continue
            b = open(p, 'rb').read()
            if len(b) != 2048:
                continue
            s501, s503, det = classify(b)
            fam = 'VWK501' if s501 > s503 and s501 >= 2 else ('VWK503' if s503 > s501 and s503 >= 2 else '?')
            if s501 == s503:
                fam = '?'
            r = dict(folder=folder, name=name, score501=s501, score503=s503, fam=fam,
                     sha=hashlib.sha256(b).hexdigest()[:12], **det)
            # extract plausible ASCII strings
            vins = []
            for off in range(0, 2048 - 17):
                seg = b[off:off+17]
                if re.match(rb'^[A-HJ-NPR-Z0-9]{17}$', seg) and seg.startswith(b'W'):
                    vins.append((hex(off), seg.decode()))
            r['vins'] = vins
            imms = []
            for off in range(0, 2048 - 14):
                seg = b[off:off+14]
                if seg.startswith(b'VWZ'):
                    imms.append((hex(off), printable_ascii(seg)))
            r['imms'] = imms
            rows.append(r)
    print('classified', len(rows))
    from collections import Counter
    print(Counter(r['fam'] for r in rows))
    print('\nVWK501 samples:')
    for r in rows:
        if r['fam'] == 'VWK501':
            print(f"  {r['sha']} {r['name'][:70]}")
    print('\nVWK503 samples:')
    for r in rows:
        if r['fam'] == 'VWK503':
            print(f"  {r['sha']} {r['name'][:70]}")
    print('\nAmbiguous:')
    for r in rows:
        if r['fam'] == '?':
            print(f"  {r['sha']} {r['name'][:70]}  s501={r['score501']} s503={r['score503']} det={ {k:v for k,v in r.items() if k in ('vin501','vin503','immo501','immo503','a501','a503')} }")
    json.dump(rows, open(os.path.join(ROOT, 'analysis', 'classified.json'), 'w'), indent=1)

if __name__ == '__main__':
    main()
