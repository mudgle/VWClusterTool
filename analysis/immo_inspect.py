#!/usr/bin/env python3
"""Inspect unusual immo status dumps: key slots, immo key, IDs."""
import os, json, hashlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = json.load(open(os.path.join(ROOT,'analysis','eeprom_fields.json')))

def read(r): return open(os.path.join(ROOT, r['folder'], r['name']), 'rb').read()

def slots(keys, n=8):
    out=[]
    for i in range(n):
        seg=keys[i*8:i*8+8]
        out.append('FF' if seg == b'\xff'*8 else seg.hex())
    return out

def show(r, b):
    fam=r['fam']; off = dict(keys=0x020, immo_key=0x072, immo_id=0x0A2, skc=0x0CC, vin=0x0D2,
                             keycount=0x08A, immstat=0x08D) if fam=='VWK501' else dict(keys=0x070, immo_key=0x0B0, immo_id=0x0E0, skc=0x10A, vin=0x110, keycount=0x0C8, immstat=0x0CB)
    print('%-8s %s' % (fam, r['name']))
    print('   VIN=%s  immoID=%s' % (b[off['vin']:off['vin']+17].decode('latin1'), b[off['immo_id']:off['immo_id']+14].decode('latin1')))
    print('   skc=%s keycount=%s immstat=%s' % (b[off['skc']:off['skc']+2].hex(), b[off['keycount']:off['keycount']+3].hex(), b[off['immstat']:off['immstat']+3].hex()))
    print('   immoKey=' + b[off['immo_key']:off['immo_key']+24].hex())
    print('   key slots(8B)=', slots(b[off['keys']:off['keys']+64]))

print('=== unusual immo status dumps (VDO 2048) ===')
for r in rows:
    if r['fam'] in ('VWK501','VWK503') and r['immstat'] != '06 06 06':
        show(r, read(r))

print('\n=== VWK501 normal keycount/status examples ===')
seen=set()
for r in rows:
    if r['fam']=='VWK501' and r['immstat']=='06 06 06':
        kc=r['keycount']
        if kc in seen: continue
        seen.add(kc)
        show(r, read(r))
