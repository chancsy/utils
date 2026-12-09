"""Hotkey Launcher - system-wide keyboard shortcuts that open programs (Windows, ctypes only).

Default bindings (defaults.ini), all off until turned on: Ctrl+Alt+ A Notepad, C Calculator, D Command Prompt,
P Paint, W Word, E Excel, M Character Map.
Add your own programs (exe path, .lnk, .msc, folder or URL, with arguments and a start-in folder) and key
combos in user_hotkeys.ini in this folder (git-ignored; defaults.ini until it exists) - by hand or in the UI.
Hotkeys go through Win32 RegisterHotKey: a combo another program already owns is reported as taken, not shared.

Run in a console (keeps running; exit hotkey Ctrl+Alt+F12 or Ctrl+C):
    python -m utils.tools.hotkey_launcher [--config PATH]
UI: hotkey_launcher.py (jupytext py:percent; run it in Jupyter, or call show_gui()) - edit, test, save, and
listen from the Jupyter kernel.

API:
    bindings, settings = load()          # from CONFIG_PATH, or defaults.ini if it doesn't exist yet
    check(bindings, settings)            # one problem text per binding ('' = fine)
    save(bindings, settings)             # ValueError if check() finds problems
    launch(Binding('Notepad', 'Ctrl+Alt+A', 'notepad.exe'))
    find_target('winword.exe')           # where it resolves (path / 'App Paths' / 'URL'), None if not found
    parse_hotkey('Ctrl+Alt+A'); normalize_hotkey('ctrl + alt + a')   # -> (mods, vk); 'Ctrl+Alt+A'
    lst = HotkeyListener(on_hotkey); lst.start(['Ctrl+Alt+A']); lst.stop()
    record_hotkey()                      # blocks until a combo is pressed -> 'Ctrl+Alt+N' (None: Esc / timeout)
    HotkeyRecorder().start(on_done)      # the same, non-blocking: on_done(hotkey, reason)
    run()                                # the console runner (blocks)
"""
from ._config import (CONFIG_DIR, CONFIG_PATH, DEFAULT_EXIT_HOTKEY, DEFAULTS_PATH, EXTRA_PRESETS, Binding, Settings,
                      check, defaults, find_target, launch, load, presets, save)
from ._hotkeys import (REGISTERED, TAKEN, HotkeyListener, HotkeyRecorder, format_hotkey, normalize_hotkey,
                       parse_hotkey, record_hotkey)
from ._runner import run
