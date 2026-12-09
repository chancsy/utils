"""python -m utils.tools.hotkey_launcher [--config PATH] - run the Hotkey Launcher in this console."""
import argparse
import sys

from utils.tools.hotkey_launcher import CONFIG_PATH, run


def main() -> int:
    ap = argparse.ArgumentParser(prog='python -m utils.tools.hotkey_launcher',
                                 description='System-wide hotkeys that open programs (Windows).')
    ap.add_argument('--config', default=CONFIG_PATH, help=f'bindings INI file (default: {CONFIG_PATH})')
    return run(ap.parse_args().config)


if __name__ == '__main__':
    sys.exit(main())
