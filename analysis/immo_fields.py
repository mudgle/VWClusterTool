#!/usr/bin/env python3
"""Explore key area and key-count/immo-status encoding for VWK501/VWK503 dumps."""
import os, json, collections
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = json.load(open(os.path.join(ROOT,'analysis','eeprom_fields.json')))

def read(name, folder):
    return open(os.path.join(ROOT, folder, name), 'rb').read()

for fam, keyoff, kcoff, stoff, ikeyoff in (
    ('VWK501', 0x020, 0x08A, 0x08D, 0x072),
    ('VWK503', 0x070, 0x0C8, 0x0CB, 0x0B0),
):
    print('\n===', fam, '===')
    combos = collections.Counter()
    for r in rows:
        if r['fam'] != fam:
            continue
        b = read(r['name'], r['folder'])
        keys = b[keyoff:keyoff+64]
        # count non-FF bytes, and key slots by 8 and 16
        nonff = sum(1 for x in keys if x != 0xFF)
        slots8 = sum(1 for i in range(8) if keys[i*8:i*8+8] != b'\xff'*8)
        slots16 = sum(1 for i in range(4) if keys[i*16:i*16+16] != b'\xff'*16)
        kc = b[kcoff:kcoff+3]
        st = b[stoff:stoff+3]
        combos[(kc.hex(' '), st.hex(' '), nonff, slots8, slots16)] += 1
    for k, n in sorted(combos.items(), key=lambda x: -x[1]):
        print('  keycount/status/nonFF/slots8/slots16 =', k, ' n=', n)

# detailed key areas for normal and odd dumps
print('\n=== details of odd-status dumps ===')
for r in rows:
    if r['fam'] not in ('VWK501','VWK503'): continue
    if r['immstat'] not in ('06 06 06',):
        print('\n', r['fam'], r['sha'], r['name'])
        b = read(r['name'], r['folder'])
        if r['fam']=='VWK501':
            keyoff, kcoff, stoff, ikeyoff = 0x020,0x08A,0x08D,0x072
        else:
            keyoff, kcoff, stoff, ikeyoff = 0x070,0x0C8,0x0CB,0x0B0
        print('  keys:', b[keyoff:keyoff+64].hex(' '))
        print('  immokey:', b[ikeyoff:ikeyoff+24].hex(' '))
        print('  keycount:', b[kcoff:kcoff+3].hex(' '), 'immstatus:', b[stoff:stoff+3].hex(' '))
        print('  immoID:', b[(0x0A2 if r['fam']=='VWK501' else 0x0E0):(0x0A2+20 if r['fam']=='VWK501' else 0x0E0+20)])
