#!/usr/bin/env python3
"""Inventory all PE resources, locate target strings, and dump resource containing them."""
import struct, sys, os, re
exec(open(os.path.join(os.path.dirname(__file__), 'pe_resources.py')).read().split("# Extract RT_STRING")[0])

# resources, b, rva2off are defined by executed prefix
print('--- all resource paths/sizes grouped ---')
from collections import defaultdict
g = defaultdict(list)
for path, rva, sz in resources:
    g[str(path[0])].append((path, rva, sz))
for typ, items in g.items():
    print('TYPE', typ, 'count', len(items), 'total', sum(x[2] for x in items))
    for path, rva, sz in sorted(items, key=lambda x: -x[2])[:12]:
        print('   ', path, 'size', sz, 'rva', hex(rva))

def search(data, needle):
    res = []
    for enc, nd in (('ascii', needle.encode('ascii')), ('utf16', needle.encode('utf-16le'))):
        start = 0
        while True:
            i = data.find(nd, start)
            if i < 0: break
            res.append((enc, i))
            start = i + 1
    return res

print('\n--- search target strings in each resource ---')
for target in ['immobil', 'Disable', 'Brightness', 'MFA', 'Welcome', 'Odometer', 'VWK501', 'needle']:
    hits = []
    for path, rva, sz in resources:
        off = rva2off(rva)
        if off is None: continue
        data = b[off:off+sz]
        for enc, pos in search(data, target):
            hits.append((target, path, enc, pos, sz))
    # summarize by resource path
    from collections import Counter
    c = Counter(str(h[1][0]) + ':' + str(h[1][1]) for h in hits)
    print('TARGET', target, 'hits', len(hits), 'top resources', c.most_common(8))

# dump type 100 small ones and identify languages (hex/strings)
print('\n--- type 100 contents snippet ---')
for path, rva, sz in g.get('100', [])[:40]:
    off = rva2off(rva)
    data = b[off:off+min(sz,64)]
    print(path, 'size', sz, 'head', data[:48])
