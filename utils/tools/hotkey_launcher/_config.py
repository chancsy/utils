"""Bindings (hotkey -> program), the INI files that hold them, and launching a target.

The user's file is user_hotkeys.ini in this folder (git-ignored: each clone keeps its own). Until it exists,
defaults.ini (next to it, in the repo) is used; the first save() writes user_hotkeys.ini. Both have this format:

    [settings]
    exit_hotkey = Ctrl+Alt+F12        ; stops the console runner; empty = no exit hotkey

    [binding:Notepad]                 ; one section per binding, in this order
    hotkey   = Ctrl+Alt+A
    target   = notepad.exe            ; exe on PATH / App Paths, full path, .lnk, .msc, folder or URL
    args     =                        ; command-line arguments (optional)
    start_in =                        ; working folder (optional)
    enabled  = yes

%VARIABLES% in target / args / start_in are expanded when launching. Comments in the file are not kept
when the UI saves it.
"""
import configparser
import os
import re
import shutil
import winreg
from dataclasses import dataclass, replace

from ._hotkeys import normalize_hotkey

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(CONFIG_DIR, 'user_hotkeys.ini')       # git-ignored
DEFAULTS_PATH = os.path.join(CONFIG_DIR, 'defaults.ini')
DEFAULT_EXIT_HOTKEY = 'Ctrl+Alt+F12'        # when a file has no [settings] exit_hotkey
_PREFIX = 'binding:'
_HEADER = """\
; Hotkey Launcher bindings (lib-utils utils/tools/hotkey_launcher). Edit here or in the UI.
; [binding:<name>]: hotkey (e.g. Ctrl+Alt+A), target (exe / path / .lnk / .msc / folder / URL),
; args, start_in, enabled (yes/no). %VARIABLES% are expanded. The console runner reads this file
; when it starts: restart it after editing. Comments are not kept when the UI saves.

"""


@dataclass
class Binding:
    name: str
    hotkey: str = ''          # e.g. 'Ctrl+Alt+A'; may be empty only when disabled
    target: str = ''
    args: str = ''
    start_in: str = ''
    enabled: bool = True


@dataclass
class Settings:
    exit_hotkey: str = DEFAULT_EXIT_HOTKEY


def _b(name, target, start_in=''):
    return Binding(name, '', target, start_in=start_in)


# offered by the UI's Add list after the defaults (no hotkey: the user picks one); see presets()
EXTRA_PRESETS: list[Binding] = [
    _b('File Explorer', 'explorer.exe'),
    _b('Task Manager', 'taskmgr.exe'),
    _b('PowerShell', 'powershell.exe', '%USERPROFILE%'),
    _b('Windows Terminal', 'wt.exe'),
    _b('Snipping Tool', 'SnippingTool.exe'),
    _b('Control Panel', 'control.exe'),
    _b('Device Manager', 'devmgmt.msc'),
    _b('Services', 'services.msc'),
    _b('Registry Editor', 'regedit.exe'),
    _b('Outlook', 'outlook.exe'),
    _b('PowerPoint', 'powerpnt.exe'),
]


def defaults() -> tuple[list[Binding], Settings]:
    """(bindings, settings) from defaults.ini next to this file: what load() returns before the user's file exists."""
    return _read(DEFAULTS_PATH)


def presets() -> list[Binding]:
    """The UI's Add list: the defaults (without their hotkeys) then EXTRA_PRESETS."""
    return [replace(b, hotkey='', enabled=True) for b in defaults()[0]] + [replace(b) for b in EXTRA_PRESETS]


# ── file ──────────────────────────────────────────────────────────────────────
def _parser() -> configparser.ConfigParser:
    return configparser.ConfigParser(interpolation=None)     # no interpolation: '%' in %VARS% is literal


def load(path: str = CONFIG_PATH) -> tuple[list[Binding], Settings]:
    """(bindings, settings) from the INI; the defaults (defaults.ini) if the file doesn't exist."""
    return _read(path if os.path.isfile(path) else DEFAULTS_PATH)


def _read(path: str) -> tuple[list[Binding], Settings]:
    cp = _parser()
    with open(path, encoding='utf-8-sig') as f:
        cp.read_file(f)
    settings = Settings(cp.get('settings', 'exit_hotkey', fallback=DEFAULT_EXIT_HOTKEY).strip())
    bindings = []
    for sec in cp.sections():
        if not sec.startswith(_PREFIX):
            continue
        s = cp[sec]
        try:
            enabled = s.getboolean('enabled', fallback=True)
        except ValueError:
            raise ValueError(f'{path} [{sec}]: enabled must be yes / no, got {s.get("enabled")!r}') from None
        bindings.append(Binding(sec[len(_PREFIX):].strip(), s.get('hotkey', '').strip(), s.get('target', '').strip(),
                                s.get('args', '').strip(), s.get('start_in', '').strip(), enabled))
    return bindings, settings


def save(bindings: list[Binding], settings: Settings | None = None, path: str = CONFIG_PATH):
    """Write the INI (atomically). Raises ValueError listing the problems if check() finds any."""
    settings = settings or Settings()
    problems = [f'{b.name or "#" + str(i + 1)}: {p}' for i, (b, p) in enumerate(zip(bindings, check(bindings, settings)))
                if p]
    if settings.exit_hotkey:
        try:
            normalize_hotkey(settings.exit_hotkey)
        except ValueError as e:
            problems.append(f'exit hotkey: {e}')
    if problems:
        raise ValueError('not saved - fix first:\n  ' + '\n  '.join(problems))
    cp = _parser()
    cp['settings'] = {'exit_hotkey': normalize_hotkey(settings.exit_hotkey) if settings.exit_hotkey else ''}
    for b in bindings:
        hotkey = normalize_hotkey(b.hotkey) if b.hotkey.strip() else ''     # canonical spelling, e.g. Ctrl+Alt+A
        cp[_PREFIX + b.name.strip()] = {'hotkey': hotkey, 'target': b.target.strip(), 'args': b.args.strip(),
                                        'start_in': b.start_in.strip(), 'enabled': 'yes' if b.enabled else 'no'}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(_HEADER)
        cp.write(f)
    os.replace(tmp, path)


# ── checks ────────────────────────────────────────────────────────────────────
def check(bindings: list[Binding], settings: Settings | None = None) -> list[str]:
    """One problem text per binding ('' = fine): name, target, hotkey syntax, duplicates (incl. the exit hotkey).

    Disabled bindings may have an empty hotkey and don't count as duplicates.
    """
    exit_key = ''
    if settings and settings.exit_hotkey:
        try:
            exit_key = normalize_hotkey(settings.exit_hotkey)
        except ValueError:
            pass
    out, names, keys = [], {}, {}
    for i, b in enumerate(bindings):
        p = ''
        name = b.name.strip()
        if not name:
            p = 'enter a name'
        elif ']' in name or '[' in name:
            p = 'name cannot contain [ or ]'
        elif name.lower() in names:
            p = f'same name as #{names[name.lower()] + 1}'
        else:
            names[name.lower()] = i
        if not p and not b.target.strip():
            p = 'enter a target (program, file, folder or URL)'
        if not p and (b.hotkey.strip() or b.enabled):
            try:
                key = normalize_hotkey(b.hotkey)
            except ValueError as e:
                p = 'enter a hotkey' if not b.hotkey.strip() else str(e)
            else:
                if b.enabled:
                    if key == exit_key:
                        p = f'{key} is the exit hotkey'
                    elif key in keys:
                        p = f'{key} is also #{keys[key] + 1}'
                    else:
                        keys[key] = i
        out.append(p)
    return out


_APP_PATHS = r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths'


def _in_app_paths(name: str) -> bool:
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            winreg.CloseKey(winreg.OpenKey(root, rf'{_APP_PATHS}\{name}'))
            return True
        except OSError:
            pass
    return False


def find_target(target: str) -> str | None:
    """Where `target` resolves, roughly as ShellExecute looks: a path, PATH (incl. app execution aliases) or
    App Paths ('App Paths' / 'URL' / the path). None if not found - launching it would likely fail."""
    t = os.path.expandvars(target.strip().strip('"'))
    if not t:
        return None
    if re.match(r'^[A-Za-z][A-Za-z0-9+.-]+:(?![\\/])', t) or t.lower().startswith(('shell:', 'http://', 'https://')):
        return 'URL'
    if os.path.exists(t):
        return os.path.abspath(t)
    if os.path.dirname(t):
        return None
    for name in ([t] if os.path.splitext(t)[1] else [t + '.exe', t]):
        hit = shutil.which(name, path=os.environ.get('PATH', '') + os.pathsep + os.path.expandvars(r'%SystemRoot%\System32'))
        if hit and os.path.splitext(hit)[1]:          # skip extension-less hits (e.g. Git's 'notepad' shell script)
            return hit
        if _in_app_paths(name):
            return 'App Paths'
    return None


def launch(b: Binding):
    """Open the binding's target with its args and start-in folder (os.startfile = ShellExecute 'open').

    Raises OSError (e.g. FileNotFoundError) if Windows can't open it.
    """
    target = os.path.expandvars(b.target.strip().strip('"'))
    if not target:
        raise ValueError(f'{b.name}: no target')
    args = os.path.expandvars(b.args.strip())
    cwd = os.path.expandvars(b.start_in.strip().strip('"')) or None
    if cwd and not os.path.isdir(cwd):
        raise FileNotFoundError(f'{b.name}: start-in folder not found: {cwd}')
    os.startfile(target, 'open', args, cwd)
