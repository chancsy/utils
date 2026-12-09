"""System-wide hotkeys with the Win32 RegisterHotKey API (ctypes, no extra packages).

    parse_hotkey('Ctrl+Alt+A')       # -> (mods, vk); ValueError with a readable message on bad input
    format_hotkey(mods, vk)          # -> 'Ctrl+Alt+A' (canonical spelling: Ctrl, Alt, Shift, Win, key)
    lst = HotkeyListener(on_hotkey)  # on_hotkey(index) runs on the listener thread
    lst.start(['Ctrl+Alt+A', 'Ctrl+Alt+C'])   # -> ['registered', 'taken by another program']
    lst.stop()

RegisterHotKey fails when another program (or another listener, in this or another process) already owns
the combo, so a clash is reported instead of both firing. The key press is not passed on to the focused app.
Windows keeps some Win+ combos for itself; those come back as taken.
"""
import ctypes
import sys
import threading
from ctypes import wintypes
from typing import Callable

if sys.platform != 'win32':
    raise ImportError('hotkey_launcher is Windows only')

_user32 = ctypes.WinDLL('user32', use_last_error=True)
_kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
_ole32 = ctypes.WinDLL('ole32')

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT, PM_NOREMOVE = 0x0312, 0x0012, 0x0000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

REGISTERED = 'registered'
TAKEN = 'taken by another program'

_user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.UnregisterHotKey.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_user32.GetMessageW.restype = wintypes.BOOL
_user32.PeekMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                 wintypes.UINT)
_user32.PeekMessageW.restype = wintypes.BOOL
_user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
_user32.VkKeyScanW.restype = ctypes.c_short
_user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
_user32.MapVirtualKeyW.restype = wintypes.UINT
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD
_ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
_ole32.CoUninitialize.argtypes = ()

_MODS = {'ctrl': MOD_CONTROL, 'control': MOD_CONTROL, 'alt': MOD_ALT, 'shift': MOD_SHIFT,
         'win': MOD_WIN, 'windows': MOD_WIN}
_MOD_ORDER = ((MOD_CONTROL, 'Ctrl'), (MOD_ALT, 'Alt'), (MOD_SHIFT, 'Shift'), (MOD_WIN, 'Win'))

# named keys: canonical name -> vk; aliases below
_NAMED = {
    'Space': 0x20, 'Enter': 0x0D, 'Tab': 0x09, 'Esc': 0x1B, 'Backspace': 0x08,
    'Home': 0x24, 'End': 0x23, 'PgUp': 0x21, 'PgDn': 0x22, 'Ins': 0x2D, 'Del': 0x2E,
    'Left': 0x25, 'Up': 0x26, 'Right': 0x27, 'Down': 0x28, 'Pause': 0x13, 'PrtSc': 0x2C,
    **{f'F{n}': 0x70 + n - 1 for n in range(1, 25)},
    **{f'Num{n}': 0x60 + n for n in range(10)},
    'Num*': 0x6A, 'Num+': 0x6B, 'Num-': 0x6D, 'Num.': 0x6E, 'Num/': 0x6F,
}
_ALIASES = {'return': 'Enter', 'escape': 'Esc', 'pageup': 'PgUp', 'pagedown': 'PgDn', 'insert': 'Ins',
            'delete': 'Del', 'printscreen': 'PrtSc', 'break': 'Pause', 'bksp': 'Backspace',
            **{f'numpad{n}': f'Num{n}' for n in range(10)}}
_BY_LOWER = {k.lower(): k for k in _NAMED} | _ALIASES
_NAME_OF_VK = {vk: name for name, vk in _NAMED.items()}
_NO_MOD_NEEDED = {0x70 + n - 1 for n in range(13, 25)}      # F13-F24: no real keyboard uses them for anything


def _key_vk(token: str) -> int:
    if len(token) == 1:
        c = token.upper()
        if 'A' <= c <= 'Z' or '0' <= c <= '9':
            return ord(c)
        r = _user32.VkKeyScanW(token)        # punctuation: the key that types it on the current keyboard layout
        if r == -1:
            raise ValueError(f'no key types {token!r} on this keyboard layout')
        if (r >> 8) & 0xFF:
            raise ValueError(f'{token!r} needs Shift (or AltGr) on this keyboard layout - '
                             f'name the unshifted key and add Shift+')
        return r & 0xFF
    name = _BY_LOWER.get(token.lower())
    if name is None:
        raise ValueError(f'unknown key {token!r} (letters, digits, punctuation, F1-F24, Space, Enter, Tab, Esc, '
                         f'Backspace, Home, End, PgUp, PgDn, Ins, Del, Left/Up/Right/Down, Pause, PrtSc, Num0-9)')
    return _NAMED[name]


def parse_hotkey(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+A' -> (MOD_CONTROL | MOD_ALT, ord('A')). Case and spaces don't matter; modifiers in any order.

    Exactly one non-modifier key; at least one modifier unless the key is F13-F24. The '+' key itself can't be
    named (it is the separator): use the key it is on, e.g. Shift+= on a US layout.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError('empty hotkey')
    raw = text.replace(' ', '')
    if raw.endswith('+') and not raw.lower().endswith('num+'):
        raise ValueError(f"{text!r}: '+' can't be a key (it separates the keys); use the key it is on")
    tokens = raw.split('+')
    if raw.lower().endswith('num+'):      # 'Ctrl+Num+' -> [..., 'Num', ''] -> [..., 'Num+']
        tokens = tokens[:-2] + ['Num+']
    if '' in tokens:
        raise ValueError(f'{text!r}: empty part between "+" signs')
    mods, key = 0, None
    for t in tokens:
        m = _MODS.get(t.lower())
        if m is not None:
            if mods & m:
                raise ValueError(f'{text!r}: {t} given twice')
            mods |= m
        elif key is not None:
            raise ValueError(f'{text!r}: more than one key ({key} and {t}); use one key plus modifiers')
        else:
            key = t
    if key is None:
        raise ValueError(f'{text!r}: no key, only modifiers')
    vk = _key_vk(key)
    if not mods and vk not in _NO_MOD_NEEDED:
        raise ValueError(f'{text!r}: add at least one of Ctrl / Alt / Shift / Win '
                         f'(a bare key would stop working in every other program)')
    return mods, vk


def format_hotkey(mods: int, vk: int) -> str:
    """(mods, vk) -> canonical text, e.g. 'Ctrl+Alt+A'."""
    parts = [name for bit, name in _MOD_ORDER if mods & bit]
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        key = chr(vk)
    elif vk in _NAME_OF_VK:
        key = _NAME_OF_VK[vk]
    else:
        ch = _user32.MapVirtualKeyW(vk, 2) & 0xFFFF       # MAPVK_VK_TO_CHAR
        key = chr(ch) if ch else f'VK_{vk:02X}'
    return '+'.join(parts + [key])


def normalize_hotkey(text: str) -> str:
    """Canonical spelling of `text` ('ctrl + alt + a' -> 'Ctrl+Alt+A'); ValueError if invalid."""
    return format_hotkey(*parse_hotkey(text))


# ── recording: learn a combo from real key presses ────────────────────────────
WH_KEYBOARD_LL, HC_ACTION = 13, 0
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
VK_ESCAPE = 0x1B
# left / right (what a low-level hook reports) and generic modifier keys
_MOD_VK = {0xA2: MOD_CONTROL, 0xA3: MOD_CONTROL, 0x11: MOD_CONTROL,
           0xA4: MOD_ALT, 0xA5: MOD_ALT, 0x12: MOD_ALT,
           0xA0: MOD_SHIFT, 0xA1: MOD_SHIFT, 0x10: MOD_SHIFT,
           0x5B: MOD_WIN, 0x5C: MOD_WIN}
_RELEASE_WAIT_S = 2.0      # after the key: how long to keep swallowing until the modifiers are let go


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [('vkCode', wintypes.DWORD), ('scanCode', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


_LRESULT = ctypes.c_ssize_t
_HOOKPROC = ctypes.WINFUNCTYPE(_LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_user32.SetWindowsHookExW.argtypes = (ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_user32.CallNextHookEx.restype = _LRESULT
_user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.PostQuitMessage.argtypes = (ctypes.c_int,)
_kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class HotkeyRecorder:
    """Learn a hotkey from real key presses: the next key pressed with the modifiers held, e.g. 'Ctrl+Alt+N'.

        rec = HotkeyRecorder()
        rec.start(lambda hotkey, reason: ...)   # hotkey: str, or None (reason 'esc' / 'timeout' / 'cancelled')
        rec.cancel()

    A low-level keyboard hook (on its own thread) sees every key press on this PC - the PC that runs the
    Python / Jupyter kernel - and swallows them while recording, so the combo doesn't also reach the focused
    program (e.g. the browser). After the key it keeps swallowing until the modifiers are let go (at most
    2 s), so no stray Alt / Win release opens a menu. Esc without modifiers cancels. Windows handles
    Ctrl+Alt+Del and Win+L before any hook: those can't be recorded. A bare key is returned as is
    (parse_hotkey() then rejects it).
    """

    def __init__(self):
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._reason = ''

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, on_done: Callable[[str | None, str], None], timeout: float = 10.0):
        """Start recording; on_done(hotkey, reason) runs on the recorder thread when it ends.

        reason: 'recorded' (hotkey set), 'esc', 'timeout' or 'cancelled' (hotkey None). RuntimeError if running.
        """
        if self.running:
            raise RuntimeError('already recording - cancel() first')
        ready = threading.Event()
        err = []
        self._thread = threading.Thread(target=self._loop, args=(on_done, timeout, ready, err),
                                        name='HotkeyRecorder', daemon=True)
        self._thread.start()
        if not ready.wait(5.0):
            raise RuntimeError('hotkey recorder thread did not start')
        if err:
            raise err[0]

    def cancel(self):
        """Stop recording (on_done gets reason 'cancelled'); no-op if not running."""
        if self.running:
            self._post_quit('cancelled')

    def _post_quit(self, reason: str):
        self._reason = self._reason or reason
        _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def _loop(self, on_done, timeout: float, ready: threading.Event, err: list):
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)   # create this thread's message queue
        self._tid = _kernel32.GetCurrentThreadId()
        self._reason = ''
        held: set[int] = set()
        result: list[str | None] = [None]
        timers: list[threading.Timer] = []

        def finish_after(seconds: float, reason: str):
            t = threading.Timer(seconds, self._post_quit, args=(reason,))
            t.daemon = True
            t.start()
            timers.append(t)

        def proc(n_code, w_param, l_param):
            if n_code != HC_ACTION:
                return _user32.CallNextHookEx(None, n_code, w_param, l_param)
            try:
                vk = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents.vkCode
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if vk in _MOD_VK:
                    (held.add if down else held.discard)(vk)
                elif down and not self._reason:
                    mods = 0
                    for v in held:
                        mods |= _MOD_VK[v]
                    if vk == VK_ESCAPE and not mods:
                        self._reason = 'esc'
                    else:
                        result[0], self._reason = format_hotkey(mods, vk), 'recorded'
                    finish_after(_RELEASE_WAIT_S, self._reason)
                if self._reason and not held:
                    _user32.PostQuitMessage(0)
            except Exception:              # never let an exception escape into Windows' hook chain
                pass
            return 1                       # swallow: the key doesn't reach any program

        callback = _HOOKPROC(proc)         # keep a reference for as long as the hook is installed
        hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, callback, _kernel32.GetModuleHandleW(None), 0)
        if not hook:
            err.append(ctypes.WinError(ctypes.get_last_error()))
            ready.set()
            return
        finish_after(timeout, 'timeout')
        ready.set()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass                       # the hook procedure is called from inside GetMessageW
        finally:
            _user32.UnhookWindowsHookEx(hook)
            for t in timers:
                t.cancel()
        reason = self._reason or 'cancelled'
        hotkey = result[0] if reason == 'recorded' else None
        try:
            on_done(hotkey, reason)
        except Exception:
            pass


def record_hotkey(timeout: float = 10.0) -> str | None:
    """Block until a combo is pressed (see HotkeyRecorder); its text, or None on Esc / timeout."""
    done = threading.Event()
    out: list[str | None] = [None]

    def on_done(hotkey, _reason):
        out[0] = hotkey
        done.set()

    rec = HotkeyRecorder()
    rec.start(on_done, timeout)
    try:
        done.wait()
    except KeyboardInterrupt:
        rec.cancel()
        raise
    return out[0]


class HotkeyListener:
    """Registers hotkeys on its own thread and calls on_hotkey(index) when one is pressed.

    on_hotkey runs on the listener thread, one press at a time; keep it short (launching a program is fine).
    COM is initialised on that thread, as ShellExecute (os.startfile) recommends.
    """

    def __init__(self, on_hotkey: Callable[[int], None], on_error: Callable[[BaseException], None] | None = None):
        self.on_hotkey, self.on_error = on_hotkey, on_error
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._statuses: list[str] = []

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def statuses(self) -> list[str]:
        """Per hotkey given to start(): REGISTERED, TAKEN, or an error message."""
        return list(self._statuses)

    def start(self, hotkeys: list[str], timeout: float = 5.0) -> list[str]:
        """Register `hotkeys` (texts) and start listening; returns one status per hotkey (see `statuses`).

        A hotkey that fails (taken, invalid) is skipped; the others still work. The thread keeps running even
        if none registered - call stop(). Raises RuntimeError if already running.
        """
        if self.running:
            raise RuntimeError('already listening - stop() first')
        parsed = []
        for h in hotkeys:
            try:
                parsed.append(parse_hotkey(h))
            except ValueError as e:
                parsed.append(str(e))
        ready = threading.Event()
        self._statuses = []
        self._thread = threading.Thread(target=self._loop, args=(parsed, ready), name='HotkeyListener', daemon=True)
        self._thread.start()
        if not ready.wait(timeout):
            raise RuntimeError('hotkey listener thread did not start')
        return self.statuses

    def stop(self, timeout: float = 5.0):
        """Unregister all hotkeys and end the listener thread (no-op if not running)."""
        if not self.running:
            return
        _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        self._thread.join(timeout)
        self._thread = None

    def _loop(self, parsed: list, ready: threading.Event):
        _ole32.CoInitializeEx(None, 0x2)              # COINIT_APARTMENTTHREADED
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)   # create this thread's message queue
        self._tid = _kernel32.GetCurrentThreadId()
        ids = []
        statuses = []
        for i, p in enumerate(parsed):
            if isinstance(p, str):
                statuses.append(p)
                continue
            hid = i + 1                                 # ids 1..N, one per hotkey position
            if _user32.RegisterHotKey(None, hid, p[0] | MOD_NOREPEAT, p[1]):
                ids.append(hid)
                statuses.append(REGISTERED)
            else:
                err = ctypes.get_last_error()
                statuses.append(TAKEN if err == ERROR_HOTKEY_ALREADY_REGISTERED else str(ctypes.WinError(err)))
        self._statuses = statuses
        ready.set()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.hWnd is None:
                    try:
                        self.on_hotkey(int(msg.wParam) - 1)
                    except BaseException as e:      # never let a callback end the loop
                        if self.on_error:
                            try:
                                self.on_error(e)
                            except BaseException:
                                pass
        finally:
            for hid in ids:
                _user32.UnregisterHotKey(None, hid)
            _ole32.CoUninitialize()
