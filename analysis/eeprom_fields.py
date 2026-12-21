#!/usr/bin/env python3
"""Decode known VWK501/VWK503 EEPROM fields across all 2048-byte VDO dumps."""
import os, re, json, hashlib, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ["1J0920", "3b0920"]

L501 = dict(keys=0x020, immo_key=0x072, keycount=0x08A, immo_status=0x08D,
            immo_id=0x0A2, skc=0x0CC, vin1=0x0D2, vin2=0x0E4,
            odo=0x0F5, cluster_id=0x398, access=0x436, patch=0x4F4)
L503 = dict(keys=0x070, immo_key=0x0B0, keycount=0x0C8, immo_status=0x0CB,
            immo_id=0x0E0, skc=0x10A, vin1=0x110, vin2=0x122,
            odo=0x133, cluster_id=0x3CC, access=0x056, patch=0x4F6)

def hexs(b):
    return ' '.join('%02X' % x for x in b)

def asc(b):
    return ''.join(chr(x) if 32 <= x < 127 else '.' for x in b)

def get_vin(b, off):
    return b[off:off+17]

def valid_vin(seg):
    return bool(re.match(rb'^[A-HJ-NPR-Z0-9]{17}$', seg)) and seg.startswith(b'W')

def get_immo(b, off):
    return b[off:off+42]

def access_level(b, off):
    b1 = b[off]
    for k in range(16):
        if ((0xE2 - k*0x0F) & 0xFF) == b1:
            return k
    return None

def odo_decode(b, off):
    # 7-byte checksum + 8 LE16 words.  Each 2km tick decrements one word in rotation.
    # Reconstructed value (in 2km units) = sum(0xFFFF - word) for the first "full" blocks plus partial.
    words = [int.from_bytes(b[off+7+2*i:off+9+2*i], 'little') for i in range(8)]
    return words

def main():
    rows = []
    for folder in FOLDERS:
        d = os.path.join(ROOT, folder)
        for name in sorted(os.listdir(d)):
            if 'VDO' not in name.upper():
                continue
            p = os.path.join(d, name)
            b = open(p, 'rb').read()
            if len(b) != 2048:
                continue
            # choose family by VIN/immo layout
            if valid_vin(get_vin(b, L501['vin1'])) and get_immo(b, L501['immo_id']).startswith(b'VWZ'):
                fam, L = 'VWK501', L501
            elif valid_vin(get_vin(b, L503['vin1'])) and get_immo(b, L503['immo_id']).startswith(b'VWZ'):
                fam, L = 'VWK503', L503
            else:
                fam, L = '?', L501
            r = dict(folder=folder, name=name, fam=fam, sha=hashlib.sha256(b).hexdigest()[:12])
            r['vin'] = asc(get_vin(b, L['vin1']))
            r['vin2'] = asc(get_vin(b, L['vin2']))
            r['immo'] = asc(get_immo(b, L['immo_id'])[:20])
            r['keycount'] = hexs(b[L['keycount']:L['keycount']+3])
            r['immstat'] = hexs(b[L['immo_status']:L['immo_status']+3])
            r['skc'] = hexs(b[L['skc']:L['skc']+2])
            r['access'] = access_level(b, L['access'])
            r['access_bytes'] = hexs(b[L['access']:L['access']+2] if fam=='VWK501' else b[L['access']:L['access']+6])
            r['clid'] = hexs(b[L['cluster_id']:L['cluster_id']+2])
            r['odo'] = hexs(b[L['odo']:L['odo']+23])
            r['patchhead'] = hexs(b[L['patch']:L['patch']+6])
            r['keys_head'] = hexs(b[L['keys']:L['keys']+8])
            rows.append(r)
    rows.sort(key=lambda r: (r['fam'], r['folder'], r['name']))
    for fam in ('VWK501', 'VWK503'):
        print('\n===', fam, '===')
        for r in rows:
            if r['fam'] != fam: continue
            print('%s %s' % (r['sha'], r['name'][:58]))
            print('    VIN=%s  immo=%s' % (r['vin'], r['immo']))
            print('    keycount=%s immstat=%s skc=%s access=%s(%s) clid=%s' % (r['keycount'], r['immstat'], r['skc'], r['access'], r['access_bytes'], r['clid']))
            print('    odo=%s' % r['odo'])
            print('    patch=%s' % r['patchhead'])
    # stats
    for fam in ('VWK501','VWK503'):
        sub=[r for r in rows if r['fam']==fam]
        print('\nSTATS', fam, 'n=',len(sub))
        print('  immstat:', dict(collections.Counter(r['immstat'] for r in sub)))
        print('  keycount:', dict(collections.Counter(r['keycount'] for r in sub)))
        print('  access:', dict(collections.Counter(r['access'] for r in sub)))
        print('  patches non-FF:', sum(1 for r in sub if r['patchhead']!='FF FF FF FF FF FF'))
        for r in sub:
            if r['patchhead']!='FF FF FF FF FF FF':
                print('    PATCH', r['patchhead'], r['name'][:60])
    json.dump(rows, open(os.path.join(ROOT,'analysis','eeprom_fields.json'),'w'), indent=1)

if __name__ == '__main__':
    main()
