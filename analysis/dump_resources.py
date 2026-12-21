#!/usr/bin/env python3
"""Extract all type 100 resources to disk and summarize."""
import struct, sys, os
exec(open(os.path.join(os.path.dirname(__file__), 'pe_resources.py')).read().split("# Extract RT_STRING")[0])
outdir = os.path.join(os.path.dirname(__file__), 'rsrc100')
os.makedirs(outdir, exist_ok=True)
for path, rva, sz in resources:
    if str(path[0]) == '100':
        off = rva2off(rva)
        data = b[off:off+sz]
        name = str(path[1])
        open(os.path.join(outdir, name), 'wb').write(data)
        head = data[:16]
        printable = sum(1 for c in data[:200] if 32 <= c < 127)
        print('%-12s %8d print200=%3d head=%s' % (name, sz, printable, head))
