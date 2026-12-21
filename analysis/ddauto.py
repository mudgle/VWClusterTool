#!/usr/bin/env python3
"""Automate DashDumpEdit v3.1.1 (VCL/Win32) to reverse its EEPROM mods.

Usage:
  python ddauto.py list                  # list main window controls
  python ddauto.py lang                  # switch running instance to English and list
  python ddauto.py run <source.bin> <case> [spec.json]
      Launch a fresh instance, load source, apply mods from spec, run Start and report diff.
"""
import ctypes, ctypes.wintypes as wt, os, sys, time, subprocess, json, shutil, glob, hashlib

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

HWND = wt.HWND
UINT = wt.UINT
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
LRESULT = ctypes.c_ssize_t
DWORD = wt.DWORD

user32.SendMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.SendMessageW.restype = LRESULT
user32.SendMessageA.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.SendMessageA.restype = LRESULT
user32.PostMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.GetWindowTextW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsWindowEnabled.argtypes = [HWND]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.EnumChildWindows.argtypes = [HWND, ctypes.c_void_p, LPARAM]
user32.EnumWindows.argtypes = [ctypes.c_void_p, LPARAM]
user32.GetDlgCtrlID.argtypes = [HWND]

ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, HWND, LPARAM)

BM_CLICK = 0x00F5
BM_GETCHECK = 0x00F0
BM_SETCHECK = 0x00F1
CB_SETCURSEL = 0x014E
CB_GETCURSEL = 0x0147
CB_GETCOUNT = 0x0146
CB_GETLBTEXT = 0x0148
CB_GETLBTEXTLEN = 0x0149
WM_SETTEXT = 0x000C
WM_COMMAND = 0x0111
CBN_SELCHANGE = 1

EXE = r'C:\REA\ClusterRE\Dash_Dump_Edit\DashDumpEdit_v3.1.1.exe'
EXEDIR = os.path.dirname(EXE)
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def text(h):
    n = user32.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(h, buf, n + 2)
    return buf.value


def cls(h):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, buf, 256)
    return buf.value


def rect(h):
    r = wt.RECT(); user32.GetWindowRect(h, ctypes.byref(r)); return (r.left, r.top, r.right, r.bottom)


def visible(h):
    return bool(user32.IsWindowVisible(h))


def enabled(h):
    return bool(user32.IsWindowEnabled(h))


def ctrlid(h):
    return user32.GetDlgCtrlID(h)


def top_windows():
    out = []
    @ENUMPROC
    def cb(h, l):
        out.append(h); return True
    user32.EnumWindows(cb, 0)
    return out


def children(parent):
    out = []
    @ENUMPROC
    def cb(h, l):
        out.append(h); return True
    user32.EnumChildWindows(parent, cb, 0)
    return out


def find_main():
    cands = [h for h in top_windows() if cls(h) == 'obj_Form' and text(h).startswith('DashDumpEdit')]
    if not cands:
        return None
    cands.sort(key=lambda h: (0 if visible(h) else 1))
    return cands[0]


def find_child(parent, cid=None, klass=None):
    for h in children(parent):
        if cid is not None and ctrlid(h) != cid:
            continue
        if klass is not None and cls(h) != klass:
            continue
        return h
    return None


def wait_for(pred, timeout=15, interval=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(interval)
    return None


def set_check(h, state):
    cur = user32.SendMessageW(h, BM_GETCHECK, 0, 0)
    if cur != state:
        user32.SendMessageW(h, BM_CLICK, 0, 0)
        time.sleep(0.05)
    return user32.SendMessageW(h, BM_GETCHECK, 0, 0)


def set_combo(h, idx):
    parent = user32.GetParent(h)
    user32.SendMessageW(h, CB_SETCURSEL, idx, 0)
    cid = ctrlid(h)
    # CBN_SELCHANGE notification
    user32.SendMessageW(parent, WM_COMMAND, (CBN_SELCHANGE << 16) | (cid & 0xFFFF), h)
    time.sleep(0.05)
    return user32.SendMessageW(h, CB_GETCURSEL, 0, 0)


def set_edit_ansi(h, s):
    b = s.encode('mbcs', 'replace') + b'\0'
    buf = ctypes.create_string_buffer(b)
    return user32.SendMessageA(h, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)


def set_edit_wide(h, s):
    buf = ctypes.create_unicode_buffer(s)
    return user32.SendMessageW(h, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)


def set_language_english(main):
    combo = find_child(main, cid=32857)
    if not combo:
        return False
    set_combo(combo, 1)
    return True


def list_controls(main=None, show_combos=True):
    main = main or find_main()
    if not main:
        print('NO MAIN')
        return
    print('MAIN', hex(main), text(main))
    rows = []
    for h in children(main):
        row = {'hwnd': h, 'id': ctrlid(h), 'cls': cls(h), 'text': text(h),
               'enabled': enabled(h), 'rect': rect(h)}
        c = cls(h).lower()
        if c == 'obj_combobox' and show_combos:
            n = user32.SendMessageW(h, CB_GETCOUNT, 0, 0)
            items = []
            for i in range(n):
                n2 = user32.SendMessageW(h, CB_GETLBTEXT, i, 0)
                # use ANSI buffer and decode cp1251/cp1252
                buf = ctypes.create_string_buffer(512)
                user32.SendMessageA(h, CB_GETLBTEXT, i, ctypes.cast(buf, ctypes.c_void_p).value)
                items.append(buf.value.decode('cp1251', 'replace'))
            row['items'] = items
            row['cur'] = user32.SendMessageW(h, CB_GETCURSEL, 0, 0)
        if c == 'obj_button':
            row['check'] = user32.SendMessageW(h, BM_GETCHECK, 0, 0)
        rows.append(row)
    for r in sorted(rows, key=lambda r: r['id']):
        if r['cls'].lower() in ('obj_combobox', 'obj_edit', 'obj_button') and r['text']:
            extra = ''
            if 'items' in r:
                extra = ' cur=%s items=%s' % (r['cur'], r['items'])
            print('id=%-6d h=%-10s %-12s en=%d check=%s [%s]%s' % (
                r['id'], hex(r['hwnd']), r['cls'], r['enabled'], r.get('check', ''), r['text'], extra))
    return rows


def find_file_dialog():
    for h in top_windows():
        if cls(h) == '#32770' and visible(h) and find_child(h, cid=1148, klass='Edit'):
            return h
    return None


def load_file(main, path):
    dlg = find_file_dialog()
    if not dlg:
        srcbtn = find_child(main, cid=32791)
        if not srcbtn:
            raise RuntimeError('source button not found')
        user32.PostMessageW(srcbtn, BM_CLICK, 0, 0)
        dlg = wait_for(find_file_dialog, timeout=10)
    if not dlg:
        raise RuntimeError('open dialog not found')
    edit = find_child(dlg, cid=1148, klass='Edit')
    set_edit_wide(edit, path)
    time.sleep(0.2)
    openbtn = find_child(dlg, cid=1, klass='Button')
    user32.PostMessageW(openbtn, BM_CLICK, 0, 0)
    name = os.path.basename(path)
    ok = wait_for(lambda: name in text(main), timeout=10)
    if not ok:
        raise RuntimeError('file did not load: title=' + text(main))
    return True


def find_done_dialog():
    for h in top_windows():
        if cls(h) == '#32770' and visible(h) and text(h) == 'Done':
            return h
    return None


def dismiss_message(dlg):
    # click the OK button (id 2) or any default button
    btn = find_child(dlg, cid=2, klass='Button') or find_child(dlg, cid=1, klass='Button')
    if btn:
        user32.PostMessageW(btn, BM_CLICK, 0, 0)
        return True
    return False


def inspect_case(source, timeout=20):
    """Launch, load source, print controls with enabled/checked state, then terminate."""
    workdir = os.path.join(BASE, 'analysis', 'work', 'inspect')
    if os.path.isdir(workdir):
        shutil.rmtree(workdir)
    os.makedirs(workdir)
    src = os.path.join(workdir, 'test.bin')
    shutil.copyfile(source, src)
    proc = subprocess.Popen([EXE], cwd=EXEDIR)
    try:
        main = wait_for(find_main, timeout=timeout, interval=0.2)
        if not main:
            raise RuntimeError('main not found')
        user32.ShowWindow(main, 4)
        set_language_english(main)
        time.sleep(0.2)
        load_file(main, src)
        time.sleep(0.2)
        print('TITLE:', text(main).strip())
        for h in children(main):
            c = cls(h).lower()
            if c == 'obj_button':
                t = text(h)
                if t and ('vdo' in t.lower() or 'Transfer' in t or 'Immo' in t or 'Welcome' in t or 'mileage' in t.lower() or 'Disable' in t or 'Enable' in t):
                    print('BTN id=%-6d en=%d check=%d [%s]' % (ctrlid(h), enabled(h), user32.SendMessageW(h, BM_GETCHECK, 0, 0), t))
            elif c == 'obj_combobox':
                n = user32.SendMessageW(h, CB_GETCOUNT, 0, 0)
                if n:
                    plain = None
                    # read ansi item 0
                    buf = ctypes.create_unicode_buffer(512)
                    user32.GetWindowTextW(h, buf, 512)
                    print('CMB id=%-6d en=%d cur=%s n=%d text=[%s]' % (
                        ctrlid(h), enabled(h), user32.SendMessageW(h, CB_GETCURSEL, 0, 0), n, buf.value))
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def run_case(source, case, checks=None, combos=None, edits=None, select_lang=True, timeout=40):
    """Copy source to work/<case>/test.bin, apply mods, return (outpath, diffs)."""
    checks = checks or []
    combos = combos or []
    edits = edits or []
    workdir = os.path.join(BASE, 'analysis', 'work', case)
    if os.path.isdir(workdir):
        shutil.rmtree(workdir)
    os.makedirs(workdir)
    src = os.path.join(workdir, 'test.bin')
    shutil.copyfile(source, src)
    proc = subprocess.Popen([EXE], cwd=EXEDIR)
    try:
        main = wait_for(find_main, timeout=20, interval=0.2)
        if not main:
            raise RuntimeError('main window did not appear')
        user32.ShowWindow(main, 4)  # SW_SHOWNOACTIVATE
        if select_lang:
            set_language_english(main)
            time.sleep(0.3)
        load_file(main, src)
        time.sleep(0.4)
        print('TITLE:', text(main).strip())
        for cid, state in checks:
            h = find_child(main, cid=cid)
            if not h:
                raise RuntimeError('checkbox %d not found' % cid)
            if not enabled(h):
                print('WARN checkbox %d is disabled: %s' % (cid, text(h)))
            r = set_check(h, state)
            if r != state:
                print('WARN checkbox %d state is %s wanted %s' % (cid, r, state))
        for cid, idx in combos:
            h = find_child(main, cid=cid)
            if not h:
                raise RuntimeError('combo %d not found' % cid)
            if not enabled(h):
                print('WARN combo %d is disabled' % cid)
            set_combo(h, idx)
        for cid, s in edits:
            h = find_child(main, cid=cid)
            if not h:
                raise RuntimeError('edit %d not found' % cid)
            if not enabled(h):
                print('WARN edit %d is disabled' % cid)
            set_edit_ansi(h, s)
        start = find_child(main, cid=32768)
        user32.PostMessageW(start, BM_CLICK, 0, 0)
        outname = '!New_test.bin'
        outpath = os.path.join(workdir, outname)
        done = wait_for(lambda: find_done_dialog() or (os.path.exists(outpath) and os.path.getsize(outpath) > 0), timeout=timeout)
        if not done:
            raise RuntimeError('no Done/output after start; title=' + text(main))
        time.sleep(0.5)
        # dismiss Done if present
        dlg = find_done_dialog()
        if dlg:
            dismiss_message(dlg)
            time.sleep(0.3)
        # allow exit
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        return outpath
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def diff_bytes(a, b):
    return [(i, a[i], b[i]) for i in range(min(len(a), len(b))) if a[i] != b[i]]


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list':
        list_controls()
    elif cmd == 'lang':
        m = find_main(); print('main', hex(m) if m else None)
        if m:
            print('english set:', set_language_english(m))
            time.sleep(0.5)
            list_controls(m)
    elif cmd == 'inspect':
        inspect_case(sys.argv[2])
    elif cmd == 'run':
        source = sys.argv[2]
        case = sys.argv[3]
        spec = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {}
        out = run_case(source, case, checks=spec.get('checks'), combos=spec.get('combos'),
                       edits=spec.get('edits'), select_lang=spec.get('lang', True))
        a = open(source, 'rb').read()
        b = open(out, 'rb').read()
        print('OUT', out, 'size', len(b))
        d = diff_bytes(a, b)
        print('DIFFS', len(d))
        for i, x, y in d:
            print('  0x%04X: %02X -> %02X' % (i, x, y))
