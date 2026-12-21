#!/usr/bin/env python3
"""Run a batch of DashDumpEdit mod cases defined in a JSON list and print EEPROM diffs."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ddauto import run_case, diff_bytes

batch = json.load(open(sys.argv[1]))
for c in batch:
    src = c['source']
    try:
        out = run_case(src, c['case'], checks=c.get('checks'), combos=c.get('combos'),
                       edits=c.get('edits'))
        a = open(src, 'rb').read(); b = open(out, 'rb').read()
        d = diff_bytes(a, b)
        print('CASE %-20s DIFFS %d' % (c['case'], len(d)), flush=True)
        for i, x, y in d:
            print('   0x%04X: %02X -> %02X' % (i, x, y), flush=True)
    except Exception as e:
        print('CASE %-20s ERROR %s' % (c['case'], e), flush=True)
