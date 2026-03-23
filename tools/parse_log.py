#!/usr/bin/env python3
"""Parse and pretty-print claude-trs PTY log entries."""
import ast
import re
import sys

ANSI_RE = re.compile(
    r'\x1b(?:'
    r'\[[0-9;?]*[ -/]*[@-~]'
    r'|\][^\x07\x1b]*(?:\x07|\x1b\\)'
    r'|[PX^_][^\x1b]*\x1b\\'
    r'|[()][AB012]'
    r'|.'
    r')'
)

# Colours for terminal output
RESET  = '\x1b[0m'
DIM    = '\x1b[2m'
BOLD   = '\x1b[1m'
RED    = '\x1b[31m'
GREEN  = '\x1b[32m'
YELLOW = '\x1b[33m'
CYAN   = '\x1b[36m'
BLUE   = '\x1b[34m'


def classify(raw: bytes) -> str:
    if b'\x1b[?2026' in raw:
        if b'\xe2\x9d\xaf' in raw:   # ❯ input prompt char
            return 'INPUT-BOX'
        if re.search(rb'\x1b\[\d+A', raw):
            return 'UI-REPAINT'
        return 'UI-SYNC'
    if b'\x1b]0;' in raw:
        return 'OSC-TITLE'
    return 'RESPONSE'


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub('', s)


def decode_osc_title(raw: bytes) -> str:
    m = re.search(rb'\x1b\]0;([^\x07\x1b]*)\x07', raw)
    if not m:
        return ''
    title = m.group(1).decode('utf-8', errors='replace')
    return strip_ansi(title)


def summarise(raw: bytes, kind: str) -> str:
    s = raw.decode('utf-8', errors='replace')
    text = strip_ansi(s).replace('\r', '').strip()
    # collapse whitespace runs
    text = re.sub(r'  +', ' ', text)
    text = re.sub(r'\n\n+', '\n', text)

    if kind == 'OSC-TITLE':
        return decode_osc_title(raw)
    if kind == 'RESPONSE':
        return text[:200] if text else '(empty)'
    # For UI chunks just show visible text up to 120 chars
    return text[:120] if text else '(empty)'


COLOUR = {
    'RESPONSE':  GREEN,
    'INPUT-BOX': CYAN,
    'UI-REPAINT': DIM,
    'UI-SYNC':   DIM,
    'OSC-TITLE': YELLOW,
}


def main():
    log_path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/claude-trs.log'
    hide_ui  = '--no-ui' in sys.argv   # pass --no-ui to hide repaints

    with open(log_path) as f:
        lines = f.readlines()

    for line in lines:
        line = line.rstrip()

        # Pass through non-PTY log lines (INFO, WARNING, etc.)
        if 'DEBUG pty output:' not in line:
            print(DIM + line + RESET)
            continue

        ts_kind, _, rest = line.partition('DEBUG pty output: ')
        timestamp = ts_kind.strip()

        try:
            raw = ast.literal_eval(rest.strip())
        except Exception:
            print(line)
            continue

        kind    = classify(raw)
        colour  = COLOUR.get(kind, RESET)
        summary = summarise(raw, kind)

        if hide_ui and kind in ('UI-REPAINT', 'UI-SYNC'):
            continue

        label = f'[{kind:<11}]'
        print(f'{DIM}{timestamp}{RESET} {colour}{BOLD}{label}{RESET} {colour}{summary}{RESET}')


if __name__ == '__main__':
    main()
