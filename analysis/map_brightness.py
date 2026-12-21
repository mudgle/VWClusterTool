import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ddauto import run_case, diff_bytes

src = sys.argv[1]
combo = int(sys.argv[2])
for idx in range(11):
    out = run_case(src, 'map_%d_%d' % (combo, idx), combos=[(combo, idx)])
    a = open(src, 'rb').read(); b = open(out, 'rb').read()
    d = diff_bytes(a, b)
    print('IDX %d -> %s' % (idx, ['0x%03X:%02X>%02X' % x for x in d]), flush=True)
