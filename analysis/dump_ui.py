#!/usr/bin/env python3
"""Dump DashDumpEdit main window controls and combo-box item lists."""
import ctypes, ctypes.wintypes as wt, time, sys, json, os

user32 = ctypes.windll.user32
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
CB_GETCOUNT = 0x0146
CB_GETLBTEXT = 0x0148
CB_GETLBTEXTLEN = 0x0149
CB_GETCURSEL = 0x0147
BM_GETCHECK = 0x00F0
WM_SETTEXT = 0x000C

def text(h, n=512):
    buf = ctypes.create_unicode_buffer(n)
    user32.GetWindowTextW(h, buf, n)
    return buf.value

def cls(h):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, buf, 256)
    return buf.value

def ctrlid(h):
    return user32.GetDlgCtrlID(h)

def rect(h):
    r = wt.RECT(); user32.GetWindowRect(h, ctypes.byref(r)); return (r.left, r.top, r.right, r.bottom)

def choose_main():
    res = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, l):
        if user32.IsWindowVisible(h) and cls(h) == 'obj_Form' and text(h).startswith('DashDumpEdit'):
            res.append(h)
        return True
    user32.EnumWindows(cb, 0)
    if not res:
        # hidden main window
        @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        def cb2(h, l):
            if cls(h) == 'obj_Form' and text(h).startswith('DashDumpEdit v3'):
                res.append(h)
            return True
        user32.EnumWindows(cb2, 0)
    return res[0] if res else None

def children(parent):
    out = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, l):
        out.append(h)
        return True
    user32.EnumChildWindows(parent, cb, 0)
    return out

def combo_items(h):
    n = user32.SendMessageW(h, CB_GETCOUNT, 0, 0)
    items = []
    for i in range(n):
        ln = user32.SendMessageW(h, CB_GETLBTEXTLEN, i, 0)
        buf = ctypes.create_unicode_buffer(max(1, ln + 2))
        user32.SendMessageW(h, CB_GETLBTEXT, i, ctypes.cast(buf, ctypes.c_void_p))
        items.append(buf.value)
    cur = user32.SendMessageW(h, CB_GETCURSEL, 0, 0)
    return n, cur, items

def main():
    m = choose_main()
    if not m:
        print('MAIN NOT FOUND'); return
    print('MAIN', hex(m), 'title=', text(m))
    rows = []
    for h in children(m):
        c = cls(h)
        row = dict(hwnd=hex(h), id=ctrlid(h), cls=c, en=bool(user32.IsWindowEnabled(h)),
                   rect=rect(h), text=text(h))
        if c.lower() == 'obj_combobox':
            row['items'] = combo_items(h)
        if c.lower() == 'obj_button':
            row['check'] = user32.SendMessageW(h, BM_GETCHECK, 0, 0)
        rows.append(row)
    json.dump(rows, open(os.path.join(os.path.dirname(__file__), 'ui_controls.json'), 'w'), indent=1)
    for r in sorted(rows, key=lambda r: r['id']):
        if r['cls'].lower() in ('obj_combobox',):
            print('%-6s id=%-6s %-12s %s items=%s' % (r['hwnd'], r['id'], r['cls'], r['text'], r.get('items')))
    print('total controls', len(rows))

if __name__ == '__main__':
    main()
