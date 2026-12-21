#!/usr/bin/env python3
"""PE import parser + string extraction for DashDumpEdit."""
import struct, sys, re, os, json

def load(p):
    b = open(p, 'rb').read()
    pe = struct.unpack_from('<I', b, 0x3c)[0]
    nsec = struct.unpack_from('<H', b, pe + 6)[0]
    optsz = struct.unpack_from('<H', b, pe + 20)[0]
    opt = pe + 24
    secs = []
    sec = opt + optsz
    for i in range(nsec):
        off = sec + i * 40
        name = b[off:off+8].rstrip(b'\0').decode('latin1')
        vsz, va, rsz, ro = struct.unpack_from('<IIII', b, off + 8)
        secs.append((name, va, vsz, ro, rsz))
    return b, pe, opt, secs

def rva2off(secs, rva):
    for name, va, vsz, ro, rsz in secs:
        if va <= rva < va + max(vsz, rsz):
            return ro + (rva - va)
    return None

def cstr(b, off):
    e = b.find(b'\0', off)
    if e < 0: e = len(b)
    return b[off:e].decode('latin1', 'replace')

def imports(b, pe, opt, secs):
    imp_rva, imp_sz = struct.unpack_from('<II', b, opt + 104)
    off = rva2off(secs, imp_rva)
    dlls = []
    i = 0
    while True:
        ent = off + i * 20
        oft, ts, fc, name_rva, ft = struct.unpack_from('<IIIII', b, ent)
        if oft == 0 and name_rva == 0 and ft == 0:
            break
        dll = cstr(b, rva2off(secs, name_rva))
        funcs = []
        t = rva2off(secs, oft if oft else ft)
        while True:
            val = struct.unpack_from('<I', b, t)[0]
            if val == 0: break
            if val & 0x80000000:
                funcs.append('#%d' % (val & 0xFFFF))
            else:
                fo = rva2off(secs, val)
                funcs.append(cstr(b, fo + 2))
            t += 4
        dlls.append((dll, funcs))
        i += 1
    return dlls

def find_strings(b, secs, minlen=5):
    out = []
    for name, va, vsz, ro, rsz in secs:
        data = b[ro:ro + rsz]
        # ascii
        for m in re.finditer(rb'[\x20-\x7e]{%d,}' % minlen, data):
            out.append((va + m.start(), 'A', m.group().decode('latin1')))
        # utf16
        i = 0
        while i + 1 < len(data):
            j = i
            chars = []
            while j + 1 < len(data):
                c = data[j] | (data[j+1] << 8)
                if 32 <= c < 127:
                    chars.append(chr(c)); j += 2
                elif c in (9, 10, 13):
                    chars.append(chr(c)); j += 2
                else:
                    break
            if len(chars) >= minlen:
                out.append((va + i, 'W', ''.join(chars)))
                i = j
            else:
                i += 2
    return out

if __name__ == '__main__':
    p = sys.argv[1]
    b, pe, opt, secs = load(p)
    print('SECTIONS', secs)
    for dll, funcs in imports(b, pe, opt, secs):
        print('\nIMPORT', dll, len(funcs))
        print('  ' + ', '.join(funcs[:400]))
    if len(sys.argv) > 2:
        strs = find_strings(b, secs, int(sys.argv[2]) if sys.argv[2].isdigit() else 5)
        print('\nSTRINGS', len(strs))
        with open(os.path.join(os.path.dirname(__file__), 'dashdumpedit_strings.txt'), 'w', encoding='utf-8') as f:
            for rva, typ, s in strs:
                f.write('%08x %s %s\n' % (rva, typ, s))
        print('written')
