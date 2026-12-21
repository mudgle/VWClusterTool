#!/usr/bin/env python3
"""Parse PE resources: list types, extract RT_STRING, RCDATA, and search for target strings."""
import struct, sys, os, json

p = sys.argv[1] if len(sys.argv) > 1 else r'Dash_Dump_Edit\DashDumpEdit_v3.1.1.exe'
b = open(p, 'rb').read()
pe = struct.unpack_from('<I', b, 0x3c)[0]
nsec = struct.unpack_from('<H', b, pe + 6)[0]
optsz = struct.unpack_from('<H', b, pe + 20)[0]
opt = pe + 24
secs = []
sec = opt + optsz
for i in range(nsec):
    off = sec + i*40
    name = b[off:off+8].rstrip(b'\0').decode('latin1')
    vsz, va, rsz, ro = struct.unpack_from('<IIII', b, off+8)
    secs.append((name, va, vsz, ro, rsz))

def rva2off(rva):
    for name, va, vsz, ro, rsz in secs:
        if va <= rva < va + max(vsz, rsz):
            return ro + (rva - va)
    return None

def read_dir(off, base, path=''):
    # returns list of (type, name, lang, data_rva, size)
    out = []
    n_named, n_id = struct.unpack_from('<HH', b, off + 12)
    entries = []
    for i in range(n_named + n_id):
        name_field, data_field = struct.unpack_from('<II', b, off + 16 + i*8)
        if name_field & 0x80000000:
            noff = base + (name_field & 0x7FFFFFFF)
            ln = struct.unpack_from('<H', b, noff)[0]
            nm = b[noff+2:noff+2+ln*2].decode('utf-16le', 'replace')
        else:
            nm = name_field
        entries.append((nm, data_field))
    for nm, df in entries:
        if df & 0x80000000:
            out += read_dir(base + (df & 0x7FFFFFFF), base, path + [nm])
        else:
            dataoff = base + df
            drva, dsz, cp, res = struct.unpack_from('<IIII', b, dataoff)
            out.append((path + [nm], drva, dsz))
    return out

rsrc_idx = [i for i,s in enumerate(secs) if s[0] == '.rsrc'][0]
rsrc_rva = secs[rsrc_idx][1]
rsrc_off = rva2off(rsrc_rva)
base = rsrc_off
resources = read_dir(base, base, [])
print('RESOURCES', len(resources))
from collections import Counter
types = Counter(str(r[0][0]) for r in resources)
print('TYPES', dict(types))
for path, rva, sz in resources:
    if len(path) >= 2:
        typ = str(path[0])
        if typ == '10' or typ == 'STRINGS':  # RT_STRING
            pass

# Extract RT_STRING (type 6) resource blocks and find target text
targets = ['immobil', 'activated', 'Immo', 'immobilizer', 'MFA', 'odometer', 'Brightness']
print('\n--- RT_STRING entries containing targets ---')
for path, rva, sz in resources:
    typ = path[0]
    if typ in (6, '6'):
        blockid = path[1] if len(path) > 1 else None
        off = rva2off(rva)
        data = b[off:off+sz]
        pos = 0
        for i in range(16):
            if pos + 2 > len(data): break
            ln = struct.unpack_from('<H', data, pos)[0]
            pos += 2
            s = data[pos:pos+ln*2].decode('utf-16le', 'replace')
            pos += ln*2
            if s and any(t.lower() in s.lower() for t in targets):
                first_id = (int(blockid) - 1) * 16 if isinstance(blockid, int) else blockid
                print('  block=%s index=%d id?=%s  %r' % (blockid, i, first_id+i, s[:300]))

# Save RCDATA inventory
print('\n--- RCDATA entries (type 10) ---')
rc = []
for path, rva, sz in resources:
    if str(path[0]) in ('10',):
        rc.append((str(path[1]), sz, rva))
print('count', len(rc))
for nm, sz, rva in sorted(rc, key=lambda x: -x[1])[:40]:
    print('  name=%s size=%d rva=%x' % (nm, sz, rva))
