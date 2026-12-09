# %% [markdown]
# # Hotkey Launcher
# System-wide keyboard shortcuts that open programs. Default bindings, all **off** until you tick **On**:
# **Ctrl+Alt+** A Notepad, C Calculator, D Command Prompt, P Paint, W Word, E Excel, M Character Map.
# Add your own: pick a preset or **Browse** for a
# program (exe, .lnk, .bat, .msc), or type a path, folder or URL; give it a hotkey such as `Ctrl+Alt+N` - type it,
# or click **⏺ Record** next to it and press the combo (Esc cancels).
#
# - **Save** writes `user_hotkeys.ini` in this tool's folder (git-ignored). Until then the defaults (`defaults.ini`) are shown.
# - **Start listening** makes the hotkeys work while this Jupyter kernel runs. To have them all the time, run
#   `python -m utils.tools.hotkey_launcher` in a console instead (or at logon with the Task Scheduler tool);
#   it reads the file when it starts, and stops on the exit hotkey or Ctrl+C.
# - A combo another program already owns (or the console runner, if it is running) shows as **taken**.
#
# Run this notebook, or from code: `from utils.tools.hotkey_launcher.hotkey_launcher import show_gui; display(show_gui())`

# %%
import html
import os
import traceback
from dataclasses import replace

from IPython.display import display

from utils.tools.hotkey_launcher import (CONFIG_PATH, REGISTERED, Binding, HotkeyListener, HotkeyRecorder, Settings,
                                         check, find_target, launch, load, normalize_hotkey, presets, save)

_GRAY, _GREEN, _ORANGE, _RED = '#888', '#2e7d32', '#e67e22', '#c0392b'
_COLS = ('On', 'Name', 'Hotkey', '', 'Target', 'Arguments', 'Start in', 'Status', '', '', '')
_GRID = ('26px minmax(110px,1fr) 130px 38px minmax(180px,2.5fr) minmax(80px,1fr) minmax(80px,1fr) '
         'minmax(150px,1.5fr) 38px 38px 38px')
_RECORD_S = 10             # how long Record waits for a combo
_FILETYPES = (('Programs and shortcuts', '*.exe *.lnk *.bat *.cmd *.msc'), ('All files', '*.*'))
_listening_gui = [None]    # the GUI whose listener runs in this kernel (a new one replaces it)


class HotkeyLauncherGUI:
    def __init__(self, config_path: str = CONFIG_PATH):
        from utils.standalone.widget_utils import LogPanel, Widgets
        self.w = w = Widgets()
        w.show_widget_on_create = False
        self.path = config_path
        self.bindings: list[Binding] = []
        self.settings = Settings()
        self._saved = None              # (bindings, settings) as last loaded / saved: tells unsaved edits apart
        self._live: list[Binding] = []  # copies of the bindings the listener registered, in start() order
        self._live_status: list[str] = []
        self._syncing = False
        self.listener = HotkeyListener(self._on_hotkey, on_error=lambda e: self.log(f'Error: {e}', _RED))
        self.recorder = HotkeyRecorder()
        self.logp = LogPanel(w, height_lines=8)
        self._build()
        self._run(self.reload)

    # ── layout ────────────────────────────────────────────────────────────────
    def _build(self):
        w = self.w
        self.header = w.HTML()
        self.table = w.GridBox(layout={'grid_template_columns': _GRID, 'grid_gap': '2px 6px', 'width': '100%',
                                       'align_items': 'center'})
        self._presets = presets()
        self.preset_dd = w.Dropdown(options=[('Blank row (Browse or type a target)', -1)]
                                    + [(f'{p.name}  ({p.target})', i) for i, p in enumerate(self._presets)],
                                    value=-1, width='330px')
        self.add_btn = w.Button(desc='Add', icon='plus', width='80px', cb=lambda _: self._run(self.add))
        self.exit_text = w.Text(desc='Console exit hotkey:', width='300px', style={'description_width': '140px'},
                                placeholder='empty = none', tooltip='Stops `python -m utils.tools.hotkey_launcher`',
                                cb=lambda ch: self._run(self._exit_changed, ch))
        self.save_btn = w.Button(desc='Save', icon='save', button_style='success', width='90px',
                                 cb=lambda _: self._run(self.save))
        self.reload_btn = w.Button(desc='Reload from file', icon='refresh', width='150px',
                                   tooltip='Throw away unsaved edits and read the file again',
                                   cb=lambda _: self._run(self.reload))
        self.listen_btn = w.Button(desc='Start listening', icon='keyboard-o', width='150px',
                                   cb=lambda _: self._run(self.toggle_listening))
        self.folder_btn = w.Button(desc='Open config folder', icon='folder-open', width='160px',
                                   cb=lambda _: self._run(self.open_folder))
        self.ui = w.VBox([
            self.header, self.table,
            w.HBox([self.preset_dd, self.add_btn]),
            w.HBox([self.save_btn, self.reload_btn, self.listen_btn, self.folder_btn, self.exit_text]),
            self.logp.widget,
        ])

    def _row(self, b: Binding) -> list:
        w = self.w

        def text(field, placeholder):
            return w.Text(value=getattr(b, field), placeholder=placeholder, width='100%',
                          cb=lambda ch: self._run(self._edit, b, field, ch))

        hk = text('hotkey', 'e.g. Ctrl+Alt+N')
        status = w.HTML()
        self._status_w[id(b)] = status
        self._hotkey_w[id(b)] = hk
        self._target_w[id(b)] = tgt = text('target', 'program, path, folder or URL')
        self._name_w[id(b)] = name = text('name', 'Name')
        rec = w.Button(icon='circle', width='36px', tooltip='Record: click, then press the combo (Esc cancels)')
        rec.on_click(lambda _: self._run(self.record, b, rec))
        return [
            w.Checkbox(value=b.enabled, width='26px', cb=lambda ch: self._run(self._edit, b, 'enabled', ch)),
            name, hk, rec, tgt, text('args', ''), text('start_in', ''), status,
            w.Button(icon='folder-open', width='36px', tooltip='Browse for a program',
                     cb=lambda _: self._run(self.browse, b)),
            w.Button(icon='play', width='36px', tooltip='Launch now', cb=lambda _: self._run(self.test, b)),
            w.Button(icon='trash', width='36px', tooltip='Remove (Save to keep the change)',
                     cb=lambda _: self._run(self.remove, b)),
        ]

    def _render(self):
        """Rebuild the table (after add / remove / reload)."""
        self.recorder.cancel()          # its row's widgets are about to be replaced
        self._status_w, self._hotkey_w, self._target_w, self._name_w = {}, {}, {}, {}
        cells = [self.w.HTML(f'<b>{html.escape(c)}</b>') for c in _COLS]
        for b in self.bindings:
            cells += self._row(b)
        if not self.bindings:
            cells += [self.w.HTML(f'<i style="color:{_GRAY}">(no bindings - add one below)</i>')] + \
                     [self.w.HTML() for _ in _COLS[1:]]
        self.table.children = cells
        self._sync(self.exit_text, 'value', self.settings.exit_hotkey)
        self.refresh()

    # ── helpers ───────────────────────────────────────────────────────────────
    def log(self, msg: str, color: str | None = None):
        self.logp.log(msg, color)

    def _run(self, fn, *args):
        try:
            fn(*args)
        except (ValueError, OSError, RuntimeError) as e:
            self.log(str(e), _RED)
        except Exception:
            self.log(traceback.format_exc(), _RED)

    def _sync(self, widget, attr, value):
        self._syncing = True
        try:
            setattr(widget, attr, value)
        finally:
            self._syncing = False

    def _snapshot(self):
        return [replace(b) for b in self.bindings], replace(self.settings)

    @property
    def unsaved(self) -> bool:
        return self._saved != self._snapshot()

    @property
    def listening(self) -> bool:
        return self.listener.running

    def _status(self, b: Binding, problem: str) -> tuple[str, str, str]:
        """(text, color, tooltip) for a row."""
        if problem:
            return problem, _RED, problem
        where = find_target(b.target)
        tip = f'{b.target} -> {where}' if where else f'{b.target}: not found on PATH / App Paths'
        if not b.enabled:
            return 'disabled', _GRAY, tip
        live = next((i for i, x in enumerate(self._live) if x.name == b.name), None) if self.listening else None
        if self.listening and live is None:
            return 'not listening - restart listening to add', _ORANGE, tip
        if live is not None:
            if self._live[live] != b:
                return 'changed - restart listening to apply', _ORANGE, tip
            s = self._live_status[live]
            if s != REGISTERED:
                return s, _RED, s
        if not where:
            return 'target not found', _ORANGE, tip
        return ('✔ active', _GREEN, tip) if live is not None else ('ok', _GRAY, tip)

    def refresh(self):
        """Statuses, header and button states (no rebuild)."""
        problems = check(self.bindings, self.settings)
        for b, p in zip(self.bindings, problems):
            text, color, tip = self._status(b, p)
            self._status_w[id(b)].value = (f'<span style="color:{color}" title="{html.escape(tip)}">'
                                           f'{html.escape(text)}</span>')
        exists = os.path.isfile(self.path)
        bad = sum(bool(p) for p in problems)
        parts = [f'Config: <code>{html.escape(self.path)}</code>'
                 + ('' if exists else f' <i style="color:{_GRAY}">(not created yet - showing the defaults)</i>')]
        if self.unsaved:
            parts.append(f'<b style="color:{_ORANGE}">unsaved changes</b>')
        if bad:
            parts.append(f'<span style="color:{_RED}">{bad} row(s) to fix before saving</span>')
        if self.listening:
            n = sum(s == REGISTERED for s in self._live_status)
            parts.append(f'<b style="color:{_GREEN}">listening: {n} hotkey(s) active in this kernel</b>')
        else:
            parts.append(f'<span style="color:{_GRAY}">not listening</span>')
        self.header.value = ' &nbsp;|&nbsp; '.join(parts)
        self.listen_btn.description = 'Stop listening' if self.listening else 'Start listening'
        self.listen_btn.button_style = 'warning' if self.listening else ''

    # ── edits ─────────────────────────────────────────────────────────────────
    def _edit(self, b: Binding, field: str, ch):
        if self._syncing:
            return
        value = ch['new']
        if field == 'hotkey':
            try:
                norm = normalize_hotkey(value)
                if norm != value:
                    self._sync(self._hotkey_w[id(b)], 'value', norm)
                value = norm
            except ValueError:
                pass                          # shown in the status column
        setattr(b, field, value)
        self.refresh()

    def _exit_changed(self, ch):
        if self._syncing:
            return
        self.settings.exit_hotkey = ch['new'].strip()
        if self.settings.exit_hotkey:
            try:
                norm = normalize_hotkey(self.settings.exit_hotkey)
                self.settings.exit_hotkey = norm
                self._sync(self.exit_text, 'value', norm)
            except ValueError as e:
                self.log(f'Exit hotkey: {e}', _RED)
        self.refresh()

    def _unique_name(self, name: str) -> str:
        names = {b.name.lower() for b in self.bindings}
        n, out = 2, name
        while out.lower() in names:
            out, n = f'{name} {n}', n + 1
        return out

    def add(self):
        i = self.preset_dd.value
        b = Binding('') if i == -1 else replace(self._presets[i])
        b.name = self._unique_name(b.name) if b.name else ''
        self.bindings.append(b)
        self._render()
        self.log(f'Added {b.name or "a blank row"}: give it a hotkey' + ('' if b.target else ' and a target')
                 + ', then Save.')

    def remove(self, b: Binding):
        self.bindings.remove(b)
        self._render()
        self.log(f'Removed {b.name or "(unnamed)"} (Save to keep the change).')

    def browse(self, b: Binding):
        from utils.standalone.ui_utils import UIUtils
        path = UIUtils().open_filedialog(filetypes=_FILETYPES)
        if not path:
            return
        path = os.path.normpath(path)
        b.target = path
        self._sync(self._target_w[id(b)], 'value', path)
        if not b.name:
            b.name = self._unique_name(os.path.splitext(os.path.basename(path))[0])
            self._sync(self._name_w[id(b)], 'value', b.name)
        self.refresh()

    def record(self, b: Binding, btn):
        """Record button: learn the row's hotkey from the next combo pressed (click again to cancel)."""
        if self.recorder.running:
            self.recorder.cancel()
            return
        hk = self._hotkey_w[id(b)]

        def on_done(hotkey, reason):         # on the recorder thread
            btn.icon, btn.button_style = 'circle', ''
            if hk is not self._hotkey_w.get(id(b)):
                return                       # the table was rebuilt meanwhile
            if hotkey:
                hk.value = hotkey            # -> _edit(): normalises and checks it
                self.log(f'{b.name or "Row"}: recorded {hotkey}.', _GREEN)
            else:
                self.log({'esc': 'Recording cancelled (Esc).', 'timeout': f'Nothing pressed in {_RECORD_S} s.',
                          'cancelled': 'Recording cancelled.'}.get(reason, reason))

        btn.icon, btn.button_style = 'stop', 'danger'
        self.recorder.start(on_done, timeout=_RECORD_S)
        self.log(f'{b.name or "Row"}: press the combo now, e.g. hold Ctrl+Alt and press a key '
                 f'(Esc cancels; {_RECORD_S} s). Keys go to no other program until then.')

    def test(self, b: Binding):
        launch(b)
        self.log(f'Launched {b.name or b.target}.', _GREEN)

    # ── file ──────────────────────────────────────────────────────────────────
    def reload(self):
        self.bindings, self.settings = load(self.path)
        self._saved = self._snapshot()
        self._render()
        self.log(f'Loaded {len(self.bindings)} binding(s)' + ('' if os.path.isfile(self.path) else ' (defaults)') + '.')

    def save(self):
        save(self.bindings, self.settings, self.path)
        self.bindings, self.settings = load(self.path)     # read back: what the console runner will see
        self._saved = self._snapshot()
        self._render()
        self.log(f'Saved {len(self.bindings)} binding(s) to {self.path}.', _GREEN)
        self.log('A console runner already running reads the file only when it starts: restart it to apply.')
        if self.listening:
            self.start()

    def open_folder(self):
        folder = os.path.dirname(os.path.abspath(self.path))
        if not os.path.isdir(folder):
            raise ValueError(f'{folder} does not exist yet - Save first.')
        os.startfile(folder)

    # ── listening ─────────────────────────────────────────────────────────────
    def _on_hotkey(self, i: int):
        b = self._live[i]
        try:
            launch(b)
            self.log(f'{b.hotkey}: {b.name}')
        except Exception as e:
            self.log(f'{b.hotkey}: {b.name} - {e}', _RED)

    def start(self):
        """(Re)start listening with the current rows (saved or not); rows with problems are skipped."""
        self.listener.stop()
        other = _listening_gui[0]
        if other is not None and other is not self and other.listening:
            other.stop()
            self.log('Stopped the listener of an earlier Hotkey Launcher UI in this kernel.')
        problems = check(self.bindings, self.settings)
        self._live = [replace(b) for b, p in zip(self.bindings, problems) if b.enabled and not p]
        self._live_status = self.listener.start([b.hotkey for b in self._live])
        _listening_gui[0] = self
        ok = [b.hotkey for b, s in zip(self._live, self._live_status) if s == REGISTERED]
        self.log(f'Listening: {len(ok)} of {len(self._live)} hotkey(s) active.', _GREEN if ok else _RED)
        for b, s in zip(self._live, self._live_status):
            if s != REGISTERED:
                self.log(f'  {b.hotkey} ({b.name}): {s}', _ORANGE)
        self.refresh()

    def stop(self):
        self.listener.stop()
        self._live, self._live_status = [], []
        self.log('Stopped listening.')
        self.refresh()

    def toggle_listening(self):
        self.stop() if self.listening else self.start()


def show_gui(config_path: str = CONFIG_PATH):
    """Build the Hotkey Launcher UI and return its top-level widget (for embedding, e.g. tools_launcher)."""
    return HotkeyLauncherGUI(config_path).ui


# %%
if __name__ == '__main__':
    display(show_gui())
