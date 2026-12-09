"""Console runner: register the configured hotkeys and launch programs until the exit hotkey or Ctrl+C."""
import os
import threading
import time

from ._config import CONFIG_PATH, Binding, check, launch, load
from ._hotkeys import REGISTERED, HotkeyListener, normalize_hotkey


def _table(rows: list[tuple[str, ...]]) -> str:
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return '\n'.join('  ' + '  '.join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows)


def run(path: str = CONFIG_PATH) -> int:
    """Listen for the bindings in `path` (defaults.ini if it doesn't exist); blocks until the exit hotkey or Ctrl+C.

    Returns 0 after a normal stop, 1 if no hotkey could be registered (e.g. another runner already holds them).
    """
    bindings, settings = load(path)
    problems = check(bindings, settings)
    active: list[Binding] = [b for b, p in zip(bindings, problems) if b.enabled and not p]
    hotkeys = [b.hotkey for b in active]
    exit_key = ''
    if settings.exit_hotkey:
        try:
            exit_key = normalize_hotkey(settings.exit_hotkey)
        except ValueError as e:
            print(f'Exit hotkey ignored: {e}')
    stop = threading.Event()

    def on_hotkey(i: int):
        if i == len(active):
            stop.set()
            return
        b = active[i]
        try:
            launch(b)
            print(f'{time.strftime("%H:%M:%S")}  {b.hotkey}  {b.name}')
        except Exception as e:
            print(f'{time.strftime("%H:%M:%S")}  {b.hotkey}  {b.name}: FAILED - {e}')

    listener = HotkeyListener(on_hotkey, on_error=lambda e: print(f'Error: {e}'))
    statuses = listener.start(hotkeys + ([exit_key] if exit_key else []))

    print(f'Hotkey Launcher - config: {path}' + ('' if os.path.isfile(path) else ' (not created yet: using defaults)'))
    rows = [('Hotkey', 'Name', 'Target', 'Status')]
    st = iter(statuses)
    for b, p in zip(bindings, problems):
        status = p or ('disabled' if not b.enabled else next(st))
        rows.append((b.hotkey or '-', b.name, b.target, status))
    print(_table(rows))
    ok = sum(s == REGISTERED for s in statuses[:len(active)])
    if not ok:
        listener.stop()
        print('No hotkey registered - is the Hotkey Launcher already running?' if active else
              'No binding is on - turn some on in the UI, or set enabled = yes in the file.')
        return 1
    exit_ok = exit_key and statuses[-1] == REGISTERED
    print(f'Listening for {ok} hotkey(s). Stop: ' + (f'{exit_key} or ' if exit_ok else '') + 'Ctrl+C.')
    if exit_key and not exit_ok:
        print(f'  (exit hotkey {exit_key}: {statuses[-1]})')
    try:
        while not stop.wait(0.5):      # short waits so Ctrl+C gets through
            pass
    except KeyboardInterrupt:
        pass
    listener.stop()
    print('Stopped.')
    return 0
