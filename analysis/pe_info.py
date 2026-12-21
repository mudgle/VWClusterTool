#!/usr/bin/env python3
"""Minimal PE inspection + string extraction (ASCII & UTF-16LE)."""
import struct, sys, os, re, json

def sections(b):
    pe = struct.unpack_from('<I', b, 0x3c)[0]
    machine, nsec, ts, _, _, optsz, ch = struct.unpack_from('<HHIIIHH', b, pe + 4)
    opt = pe + 24
    magic = struct.unpack_from('<H', b, opt)[0]
    out = []
    sec = opt + optsz
    for i in range(nsec):
        off = sec + i * 40
        name = b[off:off+8].rstrip(b'\0').decode('latin1')
        vsz, va, rsz, ro = struct.unpack_from('<IIII', b, off + 8)
        out.append(dict(name=name, vsz=vsz, va=va, rsz=rsz, ro=ro))
    return pe, machine, ts, opt, optsz, magic, out

def extract_strings(data, minlen=4, utf16=False):
    res = []
    if utf16:
        # UTF-16LE printable runs
        cur = []
        start = None
        i = 0
        while i + 1 < len(data):
            c = data[i] | (data[i+1] << 8)
            if 32 <= c < 127 or c in (9, 10, 13):
                if start is None:
                    start = i
                cur.append(chr(c))
                i += 2
            else:
                if len(cur) >= minlen:
                    res.append((start, ''.join(cur)))
                cur = []
                start = None
                i += 2 if not (32 <= c < 127) else 1
        if len(cur) >= minlen:
            res.append((start, ''.join(cur)))
    else:
        for m in re.finditer(rb'[\x20-\x7e]{%d,}' % minlen, data):
            res.append((m.start(), m.group().decode('latin1')))
    return res

if __name__ == '__main__':
    p = sys.argv[1]
    b = open(p, 'rb').read()
    pe, machine, ts, opt, optsz, magic, secs = sections(b)
    print('size', len(b), 'PE', hex(pe), 'machine', hex(machine), 'sections', len(secs))
    print('timestamp', ts, 'opt magic', hex(magic), 'subsystem', struct.unpack_from('<H', b, opt + 68)[0])
    print('import rva', [hex(x) for x in struct.unpack_from('<II', b, opt + 104)])
    print('CLR', [hex(x) for x in struct.unpack_from('<II', b, opt + 208)] if optsz >= 224 else 'no')
    for s in secs:
        print('  %-8s va=%06x vsz=%06x raw=%06x rsz=%06x' % (s['name'], s['va'], s['vsz'], s['ro'], s['rsz']))
