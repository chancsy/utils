# Hotkey Launcher

System-wide keyboard shortcuts that open programs. Default bindings (same as the old `kb_shortcuts.py`), all
**off** until you turn them on (On in the UI, or `enabled = yes` in the file):

| Hotkey | Opens |
|---|---|
| Ctrl+Alt+A | Notepad |
| Ctrl+Alt+C | Calculator |
| Ctrl+Alt+D | Command Prompt (in your user folder) |
| Ctrl+Alt+P | Paint |
| Ctrl+Alt+W | Word |
| Ctrl+Alt+E | Excel |
| Ctrl+Alt+M | Character Map |

Add your own programs (exe, .lnk, .bat, .msc, folder or URL, with arguments and a start-in folder) and key combos.

```text
python -m utils.tools.hotkey_launcher [--config PATH]   # console: listens until Ctrl+Alt+F12 or Ctrl+C
```

```python
from utils.tools.hotkey_launcher.hotkey_launcher import show_gui
display(show_gui())                                      # or run hotkey_launcher.py as a notebook

from utils.tools import hotkey_launcher as hl            # no UI
bindings, settings = hl.load()                           # defaults.ini until user_hotkeys.ini exists
bindings.append(hl.Binding('Notepad++', 'Ctrl+Alt+N', r'%ProgramFiles%\Notepad++\notepad++.exe'))
hl.save(bindings, settings)                              # ValueError if hl.check() finds problems
```

To have the hotkeys all the time, start the console runner at logon, e.g. with the Task Scheduler tool
(`pythonw.exe -m utils.tools.hotkey_launcher` hides the console; stop it with the exit hotkey).

## Config file

`user_hotkeys.ini` in this folder, git-ignored, so each clone keeps its own. Until it exists, `defaults.ini`
(same format, in the repo) is used; the first Save writes `user_hotkeys.ini`, and from then on only it is read.
Edit it by hand or in the UI (Save rewrites it, so hand-written comments are dropped). To change the
defaults for every clone, edit `defaults.ini`.

```ini
[settings]
exit_hotkey = Ctrl+Alt+F12      ; stops the console runner; empty = none

[binding:Notepad]               ; one section per binding, in this order
hotkey = Ctrl+Alt+A
target = notepad.exe            ; name on PATH / App Paths, full path, .lnk, .msc, folder or URL
args =
start_in =
enabled = yes
```

`%VARIABLES%` in `target`, `args` and `start_in` are expanded when launching.

## Hotkeys

- **Record** (the button next to each Hotkey box): click it, then press the combo, e.g. hold Ctrl+Alt and press
  N; Esc (no modifiers) or clicking it again cancels, nothing pressed in 10 s gives up. While recording, a
  low-level keyboard hook swallows every key (also the modifier releases after the combo, up to 2 s), so the
  combo doesn't also reach the browser or open the Start menu. It hooks the keyboard of the PC running the
  Jupyter kernel: with a remote kernel, press the keys on that PC. Ctrl+Alt+Del and Win+L can't be recorded.
- Or type it: `Ctrl+Alt+A`, `ctrl + shift + f5`, `Win+;`: any order and case; saved as `Ctrl+Alt+Shift+Win+key`.
- Keys: letters, digits, punctuation (the key that types it on the current layout, unshifted), F1-F24, Space,
  Enter, Tab, Esc, Backspace, Home, End, PgUp, PgDn, Ins, Del, Left / Up / Right / Down, Pause, PrtSc, Num0-9,
  Num* Num+ Num- Num. Num/.
- At least one of Ctrl / Alt / Shift / Win, except F13-F24. The `+` key itself can't be named (it is the
  separator): use the key it is on (`Shift+=` on a US layout).
- Ctrl+Alt is AltGr on some keyboard layouts; a Ctrl+Alt hotkey then also blocks that AltGr character.

## Files

- `_hotkeys.py`: `parse_hotkey` / `format_hotkey` / `normalize_hotkey`, and `HotkeyListener`: its own thread
  registers each hotkey with `RegisterHotKey` (`MOD_NOREPEAT`) and runs a message loop; `WM_HOTKEY` calls
  `on_hotkey(index)`. `stop()` posts `WM_QUIT`; the thread unregisters its hotkeys. `HotkeyRecorder` /
  `record_hotkey()`: a `WH_KEYBOARD_LL` hook on its own thread that returns the next combo pressed.
- `defaults.ini`: the default bindings and exit hotkey.
- `_config.py`: `Binding`, `defaults()`, `presets()` (the defaults without hotkeys, then `EXTRA_PRESETS`), `load` / `save` (configparser, no interpolation, atomic
  write), `check` (one problem text per binding), `find_target`, `launch` (`os.startfile`).
- `_runner.py` / `__main__.py`: the console runner.
- `hotkey_launcher.py`: the UI (jupytext py:percent, paired to `_jupytext-sync-ipynb/`); `show_gui()` returns the widget.

## Behaviour

- **Taken:** `RegisterHotKey` fails when another program already owns the combo (also the console runner vs.
  the UI, or Windows' own Win+ combos). That binding shows as *taken by another program*; the others still work.
  The pressed combo is not passed on to the focused program.
- **Launch:** `os.startfile(target, 'open', args, start_in)` = ShellExecute, which finds names on PATH and in
  App Paths (Office: `winword.exe`, `excel.exe`, `outlook.exe`, `powerpnt.exe`), app execution aliases
  (`wt.exe`, `mspaint.exe`) and opens files, folders and URLs with their default program.
- **Checks** (status column, block Save): empty / duplicate name, empty target, bad hotkey, the same hotkey on
  two enabled bindings or on the exit hotkey. *Target not found* (not a path, not on PATH, not in App Paths)
  is only a warning.
- **UI listening** uses the rows as shown, saved or not; rows with problems are skipped. Edits while listening
  show *changed - restart listening to apply*; Save restarts listening. One listener per Jupyter kernel: starting
  a second UI's listener stops the first. A kernel restart frees the hotkeys.
- **Console runner** reads the file once at start: restart it after saving. Exits with code 1 when no hotkey
  could be registered (e.g. a runner is already running).

## Status

- Working: hotkey parsing, config load / save / check, target lookup, registering / unregistering, and
  "taken" detection between two listeners; the UI's logic run in a Jupyter kernel. Console runner with the
  default bindings on: Ctrl+Alt+A launched Notepad, Ctrl+Alt+F12 stopped it. Record (recorder and the UI
  button in a Jupyter kernel) with key presses injected by SendInput: Ctrl / Shift / Alt / Win combos, Esc,
  timeout, cancel, modifiers released after the key.
- Not yet tested: the other default hotkeys pressed for real, pressing hotkeys while the UI listens, Record
  with a real keyboard (incl. that the browser and Start menu don't react), Record while the UI is listening
  on the same combo, the Browse dialog, the UI's look in JupyterLab.
