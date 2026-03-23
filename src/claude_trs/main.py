#!/usr/bin/env python3
"""
claude-trs: PTY wrapper for Claude CLI with ;; auto-translation.

Usage:
  claude-trs [--setup]      Configure API key, model, Claude path, etc.
  claude-trs [--config]     Same as --setup
  claude-trs [--uninstall]  Remove config directory
  claude-trs [ARGS...]      Run Claude with translation enabled

Config file: ~/.config/claude-trs/config.json
"""
import getpass
import json
import logging
import os
import pty
import queue
import re
import select
import signal
import sys
import termios
import threading
import time
import tty

# ── paths ─────────────────────────────────────────────────────────────────────
CONFIG_DIR  = os.path.expanduser("~/.config/claude-trs")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
LOG_PATH    = "/tmp/claude-trs.log"

DEFAULT_API_URL   = "https://api.openai.com/v1/chat/completions"
DEFAULT_API_MODEL = "gpt-4o-mini"

# ANSI helpers written to the user's real terminal (stdout_fd), not the PTY
_STATUS_START        = b"\r\n\x1b[2m\xe2\x97\x86 translating: \x1b[0m\x1b[33m"
_STATUS_PREFIX_COLS  = 16  # visible columns in "◆ translating: "


def _status_clear(status_cols: int) -> bytes:
    """Return an escape sequence that erases all lines used by the status display."""
    try:
        term_width = os.get_terminal_size().columns
    except OSError:
        term_width = 80
    lines_used = max(1, (status_cols + term_width - 1) // term_width)
    seq = b"\x1b[0m"                                    # reset colours
    if lines_used > 1:
        seq += f"\x1b[{lines_used - 1}A".encode()       # move up to first status line
    seq += b"\r\x1b[J"                                  # CR + erase to end of screen
    return seq

logging.basicConfig(
    filename=LOG_PATH,
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("claude-trs")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# ── output translation helpers ────────────────────────────────────────────────

_ANSI_RE = re.compile(
    rb'\x1b(?:'
    rb'\[[0-9;?]*[ -/]*[@-~]'          # CSI  (colours, cursor movement, etc.)
    rb'|\][^\x07\x1b]*(?:\x07|\x1b\\)' # OSC  (window title, etc.)
    rb'|[PX^_][^\x1b]*\x1b\\'          # DCS / PM / APC / SOS
    rb'|[()][AB012]'                   # charset designations
    rb'|.'                             # other single-char escapes
    rb')'
)

_MIN_PROSE_CHARS  = 20    # ignore bursts shorter than this (prompts, status lines)
_MAX_PROSE_CHARS  = 3000  # cap before sending to LLM to avoid huge requests
_MIN_NONASCII_RATIO = 0.03  # skip output translation if <3 % non-ASCII chars


def _needs_translation(text: str) -> bool:
    """Return True only if the text has enough non-ASCII content to translate."""
    stripped = text.strip()
    if not stripped:
        return False
    non_ascii = sum(1 for c in stripped if ord(c) > 127)
    return (non_ascii / len(stripped)) >= _MIN_NONASCII_RATIO


def _strip_ansi(data: bytes) -> str:
    return _ANSI_RE.sub(b'', data).decode('utf-8', errors='replace')


def _extract_prose(text: str) -> str:
    """Return only descriptive prose, dropping code blocks and TUI chrome."""
    lines = text.splitlines()
    out = []
    in_code = False
    for line in lines:
        s = line.strip()
        # Toggle fenced code block
        if s.startswith('```') or s.startswith('~~~'):
            in_code = not in_code
            continue
        if in_code:
            continue
        # Claude Code TUI box-drawing lines
        if s and s[0] in '╭╰│├─╮╯┌└┐┘':
            continue
        # Shell prompt / command output lines
        if s.startswith('$ ') or s.startswith('% ') or s.startswith('> '):
            continue
        # Lone inline-code lines (single backtick pair)
        if s.startswith('`') and s.endswith('`') and s.count('`') == 2:
            continue
        out.append(line)
    return '\n'.join(out).strip()


def _flatten_translation(text: str) -> str:
    """Strip markdown markup and collapse to a single line for CLI display."""
    # Remove bold/italic markers, keep inner text
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text, flags=re.DOTALL)
    text = re.sub(r'\*(.+?)\*',     r'\1', text, flags=re.DOTALL)
    text = re.sub(r'__(.+?)__',     r'\1', text, flags=re.DOTALL)
    text = re.sub(r'_(.+?)_',       r'\1', text, flags=re.DOTALL)
    # Drop inline code spans entirely
    text = re.sub(r'`[^`]*`', '', text)
    # Drop heading markers
    text = re.sub(r'^#{1,6}\s*', '', text, flags=re.MULTILINE)
    # Drop blockquote markers
    text = re.sub(r'^>\s*', '', text, flags=re.MULTILINE)
    # Drop bullet/numbered list markers
    text = re.sub(r'^\s*[-*]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\.\s+', '', text, flags=re.MULTILINE)
    # Collapse all whitespace (newlines, tabs, spaces) into single space
    return re.sub(r'\s+', ' ', text).strip()


_TRANSLATION_PREFIX_COLS = 16  # visible columns in "◆ translation: "


def _render_translation_inline(text: str) -> tuple[bytes, bytes]:
    """Render translated output.  Returns (render_bytes, clear_bytes).
    clear_bytes erases the rendered lines when written to stdout later."""
    text = _flatten_translation(text)
    if not text:
        return b'', b''
    rendered = (
        b"\r\n\x1b[2m\xe2\x97\x86 translation:\x1b[0m "
        + text.encode("utf-8")
        + b"\r\n"
    )
    try:
        term_width = os.get_terminal_size().columns
    except OSError:
        term_width = 80
    total_cols  = _TRANSLATION_PREFIX_COLS + len(text)
    lines_used  = max(1, (total_cols + term_width - 1) // term_width)
    # After render, cursor is 1 line below the translation (trailing \r\n).
    # Move up (lines_used + 1) then erase to end of screen.
    clear = f"\x1b[{lines_used + 1}A\x1b[J".encode()
    return rendered, clear


# ── config ────────────────────────────────────────────────────────────────────

def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {}


def save_config(cfg: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(CONFIG_FILE, 0o600)


# ── claude-binary discovery ───────────────────────────────────────────────────

def find_real_claude(skip_path: str | None = None) -> str | None:
    """
    Walk PATH for 'claude', skipping *skip_path* (our own binary).
    Returns the first match, or None.
    """
    own = os.path.realpath(skip_path or sys.argv[0])
    for d in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(d, "claude")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            if os.path.realpath(candidate) != own:
                return candidate
    return None


# ── setup / config commands ───────────────────────────────────────────────────

def cmd_setup() -> None:
    """Interactive configuration wizard (no binary copy — pip handles that)."""
    print("claude-trs setup")
    print("=" * 40)

    cfg = load_config()

    # 1. Locate the real claude binary
    real_claude = find_real_claude()
    existing_claude = cfg.get("real_claude", "")
    if real_claude and real_claude != existing_claude:
        print(f"Found Claude CLI: {real_claude}")
    elif existing_claude:
        print(f"Current Claude CLI: {existing_claude}")
        real_claude = existing_claude
    else:
        real_claude = input("Claude CLI not found in PATH. Enter full path: ").strip()
        if not os.path.isfile(real_claude):
            print(f"Error: {real_claude!r} does not exist.", file=sys.stderr)
            sys.exit(1)

    # 2. API URL
    existing_url = cfg.get("api_url", DEFAULT_API_URL)
    url_input = input(f"API URL [{existing_url}]: ").strip()
    api_url = url_input or existing_url

    # 3. Model
    existing_model = cfg.get("api_model", DEFAULT_API_MODEL)
    model_input = input(f"Model [{existing_model}]: ").strip()
    api_model = model_input or existing_model

    # 4. API key
    existing_key = cfg.get("api_key", cfg.get("ark_api_key", ""))
    if existing_key:
        print(f"Existing API key: {existing_key[:8]}…")
        change = input("Change API key? [y/N] ").strip().lower()
        if change == "y":
            api_key = getpass.getpass("API key: ").strip()
        else:
            api_key = existing_key
    else:
        api_key = getpass.getpass("API key: ").strip()
        if not api_key:
            print("Error: API key is required.", file=sys.stderr)
            sys.exit(1)

    # 5. Target language for output translation
    existing_lang = cfg.get("target_lang", "")
    lang_prompt = f"Target language for output translation [{existing_lang or 'disabled'}]: "
    lang_input = input(lang_prompt).strip()
    target_lang = lang_input if lang_input else existing_lang

    # 6. Save config
    save_config({"api_key": api_key, "api_url": api_url, "api_model": api_model,
                 "real_claude": real_claude, "target_lang": target_lang})

    print(f"\n✓ Config saved: {CONFIG_FILE}")
    print(f"✓ Claude CLI:   {real_claude}")
    print()
    print("  Run with: claude-trs")
    print("  Translate: type ;;your text and press Enter")


def cmd_config() -> None:
    cfg = load_config()
    key = cfg.get("api_key", cfg.get("ark_api_key", ""))
    print("Current configuration:")
    print(f"  real_claude : {cfg.get('real_claude', '(not set)')}")
    print(f"  api_url     : {cfg.get('api_url', DEFAULT_API_URL)}")
    print(f"  api_model   : {cfg.get('api_model', DEFAULT_API_MODEL)}")
    print(f"  api_key     : {key[:8] + '…' if key else '(not set)'}")
    print(f"  target_lang : {cfg.get('target_lang') or '(disabled)'}")
    print()

    print("What would you like to update?")
    print("  1) API key")
    print("  2) API URL")
    print("  3) Model")
    print("  4) Claude CLI path")
    print("  5) Target language (output translation)")
    print("  6) Cancel")
    choice = input("Choice [1-6]: ").strip()

    if choice == "1":
        api_key = getpass.getpass("New API key: ").strip()
        if api_key:
            cfg["api_key"] = api_key
            cfg.pop("ark_api_key", None)  # migrate old key name
            save_config(cfg)
            print("✓ API key updated.")
    elif choice == "2":
        url = input(f"New API URL [{cfg.get('api_url', DEFAULT_API_URL)}]: ").strip()
        if url:
            cfg["api_url"] = url
            save_config(cfg)
            print("✓ API URL updated.")
    elif choice == "3":
        model = input(f"New model [{cfg.get('api_model', DEFAULT_API_MODEL)}]: ").strip()
        if model:
            cfg["api_model"] = model
            save_config(cfg)
            print("✓ Model updated.")
    elif choice == "4":
        path = input("New Claude CLI path: ").strip()
        if os.path.isfile(path):
            cfg["real_claude"] = path
            save_config(cfg)
            print("✓ Claude CLI path updated.")
        else:
            print(f"Error: {path!r} not found.", file=sys.stderr)
    elif choice == "5":
        current = cfg.get("target_lang", "")
        lang = input(f"Target language [{current or 'leave blank to disable'}]: ").strip()
        cfg["target_lang"] = lang
        save_config(cfg)
        print(f"✓ Target language set to: {lang or '(disabled)'}")
    else:
        print("Cancelled.")


# ── translation ───────────────────────────────────────────────────────────────

def _do_translate(text: str, api_key: str, token_cb,
                  api_url: str = DEFAULT_API_URL,
                  api_model: str = DEFAULT_API_MODEL) -> str:
    try:
        import httpx
    except ImportError:
        log.error("httpx not installed; run: pip install httpx")
        return text

    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": api_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a translator. "
                    "Output only the translated text, nothing else."
                ),
            },
            {
                "role": "user",
                "content": f"Translate to English:\n\n{text}",
            },
        ],
        "stream": True,
        "max_tokens": 2048,
    }
    if "volces.com" in api_url:
        payload["thinking"] = {"type": "disabled"}

    tokens = []
    try:
        with httpx.stream("POST", api_url, json=payload,
                          headers=headers, timeout=30.0) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0]["delta"].get("content", "")
                    if delta:
                        tokens.append(delta)
                        token_cb(delta)
                except (json.JSONDecodeError, KeyError, IndexError):
                    pass
    except Exception as e:
        log.error("translation request failed: %s", e)
        return text

    result = "".join(tokens).strip()
    log.info("translated %r -> %r", text, result)
    return result if result else text


def _do_output_translate(prose: str, target_lang: str, api_key: str,
                         api_url: str, api_model: str) -> str | None:
    """Translate English prose to *target_lang*; returns None on failure."""
    try:
        import httpx
    except ImportError:
        log.error("httpx not installed; run: pip install httpx")
        return None

    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": api_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"You are a translator. Translate English prose to {target_lang}. "
                    "Output only the translated descriptive text as plain text. "
                    "Do not use any markdown formatting (no **, no *, no #, no `, no lists). "
                    "Skip entirely: code blocks, shell commands, file paths, "
                    "variable/function names, command-line output, and any non-prose content. "
                    "Do not include them in your output at all. "
                    "Keep proper nouns and technical terms untranslated."
                ),
            },
            {
                "role": "user",
                "content": prose,
            },
        ],
        "stream": False,
        "max_tokens": 4096,
    }
    if "volces.com" in api_url:
        payload["thinking"] = {"type": "disabled"}

    try:
        resp = httpx.post(api_url, json=payload, headers=headers, timeout=60.0)
        resp.raise_for_status()
        result = resp.json()["choices"][0]["message"]["content"].strip()
        log.info("output-translated %d chars to %s", len(prose), target_lang)
        return result or None
    except Exception as e:
        log.error("output translation failed: %s", e)
        return None


# ── PTY proxy ─────────────────────────────────────────────────────────────────

class _OutputBuffer:
    """
    Tees PTY output bytes and fires *on_silence* once the stream has been
    quiet for *silence_s* seconds.  The callback receives the accumulated
    raw bytes and runs in a daemon timer thread.
    """
    def __init__(self, silence_s: float, on_silence):
        self._silence_s  = silence_s
        self._on_silence = on_silence
        self._buf:   bytearray          = bytearray()
        self._timer: threading.Timer | None = None
        self._lock   = threading.Lock()

    def feed(self, data: bytes) -> None:
        with self._lock:
            self._buf.extend(data)
            if self._timer:
                self._timer.cancel()
            t = threading.Timer(self._silence_s, self._fire)
            t.daemon = True
            t.start()
            self._timer = t

    @property
    def has_data(self) -> bool:
        with self._lock:
            return bool(self._buf)

    def reset(self) -> None:
        """Discard buffered data and cancel any pending timer."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self._buf.clear()

    def flush(self) -> None:
        """Cancel pending timer and fire immediately with whatever is buffered."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            data        = bytes(self._buf)
            self._buf.clear()
        if data:
            self._on_silence(data)

    def _fire(self) -> None:
        with self._lock:
            data        = bytes(self._buf)
            self._buf.clear()
            self._timer = None
        if data:
            self._on_silence(data)


def _read_byte_buf(buf: bytes, fd: int) -> tuple[bytes, bytes]:
    """Return (byte, remaining_buf), reading from fd if buf is empty."""
    if buf:
        return buf[:1], buf[1:]
    try:
        return os.read(fd, 1), b""
    except OSError:
        return b"", b""


def _read_escape_seq_buf(seq: bytes, buf: bytes, stdin_fd: int) -> tuple[bytes, bytes]:
    """Parse an escape sequence, consuming from buf first then stdin_fd.
    Returns (full_sequence, remaining_buf)."""
    b, buf = _read_byte_buf(buf, stdin_fd)
    if not b:
        return seq, buf
    seq += b

    if b == b"[":
        while True:
            b, buf = _read_byte_buf(buf, stdin_fd)
            if not b:
                break
            seq += b
            if 0x40 <= b[0] <= 0x7E:
                break
    elif b == b"]":
        while True:
            b, buf = _read_byte_buf(buf, stdin_fd)
            if not b:
                break
            seq += b
            if b == b"\x07":
                break
            if b == b"\x1b":
                b2, buf = _read_byte_buf(buf, stdin_fd)
                if b2:
                    seq += b2
                break

    return seq, buf


def _proxy_loop(master_fd: int, api_key: str,
                api_url: str = DEFAULT_API_URL,
                api_model: str = DEFAULT_API_MODEL,
                target_lang: str = "") -> None:
    stdin_fd  = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    line_buf  = ""

    token_queue:  queue.Queue = queue.Queue()
    inject_queue: queue.Queue = queue.Queue()
    output_queue: queue.Queue = queue.Queue()  # completed output translations
    translating   = False
    status_cols   = 0
    pending_clear: list[bytes] = [b""]  # clear seq for visible translation line

    # ── output translation side-channel ──────────────────────────────────────
    if target_lang:
        def _on_response(raw: bytes) -> None:
            text  = _strip_ansi(raw)
            prose = _extract_prose(text)
            log.debug("out_buf fired: raw=%d bytes prose=%d chars %r",
                      len(raw), len(prose.strip()), prose[:80])
            if len(prose.strip()) < _MIN_PROSE_CHARS:
                log.debug("out_buf: prose too short (%d < %d), skipping",
                          len(prose.strip()), _MIN_PROSE_CHARS)
                return
            prose = prose[:_MAX_PROSE_CHARS]
            log.info("out_buf: starting output translation (%d chars)", len(prose))
            def _translate() -> None:
                result = _do_output_translate(
                    prose, target_lang, api_key, api_url, api_model)
                if result:
                    log.debug("out_buf: queuing translation result (%d chars)", len(result))
                    output_queue.put(result)
                else:
                    log.warning("out_buf: translation returned empty/None")
            threading.Thread(target=_translate, daemon=True).start()

        out_buf: _OutputBuffer | None = _OutputBuffer(0.8, _on_response)
        last_repaint: list[bytes] = [b""]  # latest ?2026h chunk, used as fallback
    else:
        out_buf = None
        last_repaint = [b""]

    def run_translation(original_len: int, to_translate: str) -> None:
        translated = _do_translate(to_translate, api_key,
                                   lambda chunk: token_queue.put(chunk),
                                   api_url=api_url, api_model=api_model)
        inject_queue.put((original_len, translated))

    while True:
        # Drain streamed tokens → append to status line
        while translating:
            try:
                chunk = token_queue.get_nowait()
                encoded = chunk.encode("utf-8")
                os.write(stdout_fd, encoded)
                status_cols += len(chunk)
            except queue.Empty:
                break

        # Check for completed translation
        if translating:
            try:
                original_len, translated = inject_queue.get_nowait()
                os.write(stdout_fd, _status_clear(status_cols))
                status_cols = 0
                os.write(master_fd, b"\x7f" * original_len)
                time.sleep(0.05)
                os.write(master_fd, translated.encode("utf-8"))
                line_buf    = translated
                translating = False
                log.info("injected: len=%d %r", original_len, translated)
            except queue.Empty:
                pass

        # Check for a completed output translation → print box
        try:
            translation = output_queue.get_nowait()
            log.info("out_buf: rendering translation to terminal")
            rendered, clear = _render_translation_inline(translation)
            if rendered:
                os.write(stdout_fd, rendered)
                pending_clear[0] = clear
        except queue.Empty:
            pass

        try:
            watch = [master_fd] if translating else [master_fd, stdin_fd]
            rfds, _, _ = select.select(watch, [], [], 0.05)
        except (select.error, ValueError):
            break

        # PTY output → our stdout (also tee into the output buffer)
        if master_fd in rfds:
            try:
                data = os.read(master_fd, 4096)
            except OSError:
                break
            if not data:
                break
            log.debug("pty output: %r", data)
            os.write(stdout_fd, data)
            # Feed response text to out_buf.  Claude normally streams tokens
            # as raw RESPONSE chunks (no ?2026 wrapper).  Some responses come
            # entirely as ?2026h repaints — we track the latest one as a
            # fallback so the ✳ flush always has something to work with.
            # OSC \x1b]0; is window-title only; skip except for ✳ detection.
            if out_buf is not None:
                if b'\x1b]0;' in data and b'\xe2\x9c\xb3' in data:
                    # ✳ Claude Code — response complete, flush immediately.
                    log.debug("out_buf: ✳ done signal, flushing")
                    if out_buf.has_data:
                        out_buf.flush()
                    elif last_repaint[0]:
                        # No RESPONSE chunks were fed; fall back to last repaint.
                        log.debug("out_buf: empty, using last repaint fallback (%d bytes)",
                                  len(last_repaint[0]))
                        _on_response(last_repaint[0])
                        last_repaint[0] = b""
                elif b'\x1b]0;' not in data:
                    if b'\x1b[?2026' in data:
                        last_repaint[0] = data  # keep only the latest repaint
                    else:
                        out_buf.feed(data)

        # stdin → PTY (blocked while translating)
        if stdin_fd in rfds:
            try:
                chunk = os.read(stdin_fd, 4096)
            except OSError:
                break
            if not chunk:
                break

            # Clear any visible translation line on the first keypress.
            if pending_clear[0]:
                os.write(stdout_fd, pending_clear[0])
                pending_clear[0] = b""

            # Process all bytes from this read as a buffer so that a paste
            # burst is handled atomically (no select interleave between chars,
            # no blocking mid-UTF-8-sequence reads).
            buf = chunk
            triggered = False
            while buf and not triggered:
                ch = buf[:1]
                buf = buf[1:]

                if ch == b"\x1b":
                    seq, buf = _read_escape_seq_buf(ch, buf, stdin_fd)
                    os.write(master_fd, seq)
                    continue

                if ch in (b"\r", b"\n"):
                    text = line_buf
                    if text == ";;t" and out_buf is not None:
                        # Manual output translation trigger — flush before reset.
                        log.debug(";;t manual output flush")
                        os.write(master_fd, b"\x7f" * len(text))
                        out_buf.flush()
                        line_buf = ""
                        continue
                    # Discard any echoed input so output translation only
                    # sees Claude's response, not the user's typed text.
                    if out_buf is not None:
                        out_buf.reset()
                        last_repaint[0] = b""
                    pending_clear[0] = b""
                    if text.startswith(";;"):
                        to_translate = text[2:].strip()
                        if to_translate:
                            # Fast path: ASCII-only → already English, inject directly.
                            if to_translate.isascii():
                                log.debug(";; ASCII fast-path: %r", to_translate)
                                os.write(master_fd, b"\x7f" * len(text))
                                time.sleep(0.05)
                                os.write(master_fd, to_translate.encode("utf-8"))
                                line_buf = to_translate
                                continue
                            log.debug(";; trigger: %r", to_translate)
                            translating = True
                            triggered = True
                            status_cols = _STATUS_PREFIX_COLS
                            os.write(stdout_fd, _STATUS_START)
                            threading.Thread(
                                target=run_translation,
                                args=(len(text), to_translate),
                                daemon=True,
                            ).start()
                            line_buf = ""
                            continue

                    os.write(master_fd, ch)
                    line_buf = ""

                elif ch in (b"\x7f", b"\x08"):
                    if line_buf:
                        line_buf = line_buf[:-1]
                    os.write(master_fd, ch)

                elif ch == b"\x15":
                    line_buf = ""
                    os.write(master_fd, ch)

                else:
                    raw = ch
                    if ch[0] & 0x80:
                        n = (1 if ch[0] & 0xE0 == 0xC0 else
                             2 if ch[0] & 0xF0 == 0xE0 else
                             3 if ch[0] & 0xF8 == 0xF0 else 0)
                        for _ in range(n):
                            if buf:
                                raw += buf[:1]
                                buf = buf[1:]
                            else:
                                try:
                                    raw += os.read(stdin_fd, 1)
                                except OSError:
                                    break
                    try:
                        line_buf += raw.decode("utf-8")
                    except UnicodeDecodeError:
                        pass
                    os.write(master_fd, raw)


def run_wrapper(real_claude: str, api_key: str,
                api_url: str = DEFAULT_API_URL,
                api_model: str = DEFAULT_API_MODEL,
                target_lang: str = "") -> None:
    master_fd, slave_fd = pty.openpty()

    pid = os.fork()
    if pid == 0:
        os.close(master_fd)
        os.setsid()
        import fcntl
        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        if slave_fd > 2:
            os.close(slave_fd)
        os.execv(real_claude, [real_claude] + sys.argv[1:])
        sys.exit(1)

    os.close(slave_fd)

    def handle_winch(signum, frame):
        import fcntl
        buf = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\x00" * 8)
        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, buf)

    signal.signal(signal.SIGWINCH, handle_winch)
    handle_winch(None, None)

    old_tty = termios.tcgetattr(sys.stdin.fileno())
    try:
        tty.setraw(sys.stdin.fileno())
        _proxy_loop(master_fd, api_key, api_url=api_url, api_model=api_model,
                    target_lang=target_lang)
    finally:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_tty)

    os.waitpid(pid, 0)


# ── entry point ───────────────────────────────────────────────────────────────

def cmd_uninstall() -> None:
    removed = []

    # Config directory
    if os.path.isdir(CONFIG_DIR):
        confirm = input(f"Remove config directory {CONFIG_DIR}? [Y/n] ").strip().lower()
        if confirm in ("", "y"):
            import shutil
            shutil.rmtree(CONFIG_DIR)
            removed.append(CONFIG_DIR)
            print(f"  ✓ Removed {CONFIG_DIR}")

    if removed:
        print("\nclaude-trs config removed.")
        print("To fully uninstall: pip uninstall claude-trs")
    else:
        print("Nothing removed.")


def main() -> None:
    if "--setup" in sys.argv or "--install" in sys.argv:
        cmd_setup()
        return

    if "--uninstall" in sys.argv:
        cmd_uninstall()
        return

    if "--config" in sys.argv:
        cmd_config()
        return

    # Normal run: load config
    cfg = load_config()

    # api_key: new name, fall back to old ark_api_key, then env vars
    api_key = (cfg.get("api_key") or cfg.get("ark_api_key")
               or os.environ.get("OPENAI_API_KEY")
               or os.environ.get("VOLC_ARK_API_KEY", ""))
    if not api_key:
        print("claude-trs: no API key configured.", file=sys.stderr)
        print("Run:  claude-trs --setup", file=sys.stderr)
        sys.exit(1)

    api_url     = cfg.get("api_url",     DEFAULT_API_URL)
    api_model   = cfg.get("api_model",   DEFAULT_API_MODEL)
    target_lang = cfg.get("target_lang", "")

    real_claude = cfg.get("real_claude") or find_real_claude()
    if not real_claude or not os.path.isfile(real_claude):
        print("claude-trs: cannot find Claude CLI binary.", file=sys.stderr)
        print("Run:  claude-trs --setup", file=sys.stderr)
        sys.exit(1)

    log.info("starting: claude=%s api_url=%s model=%s target_lang=%s",
             real_claude, api_url, api_model, target_lang or "off")
    run_wrapper(real_claude, api_key, api_url=api_url, api_model=api_model,
                target_lang=target_lang)


if __name__ == "__main__":
    main()
