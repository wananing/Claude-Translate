# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`claude-trs` is a PTY wrapper around the Claude CLI that automatically translates non-English input to English. Users prefix lines with `;;` to trigger translation. Optionally translates Claude's output to a target language.

## Installation

```bash
# Install via pip (recommended)
pip install -e .

# First-time setup (configure API key, Claude path, etc.)
claude-trs --setup

# Update config later
claude-trs --config

# Run the wrapper
claude-trs [CLAUDE_ARGS...]
```

## Development

```bash
# Run test harness
python3 tests/test_wrapper.py

# Run dummy prompt server (used by test_wrapper.py)
python3 tests/test_dummy.py

# Pretty-print PTY debug log
python3 tools/parse_log.py
```

Dependencies: `httpx` (only non-stdlib dep).

## Architecture

### Key Files

- **`src/claude_trs/main.py`** — Main module. PTY-based wrapper with translation logic. Entry point: `main()`.
- **`pyproject.toml`** — pip package config. Entry point: `claude-trs = "claude_trs.main:main"`.
- **`claude-trs`** — Legacy standalone script (kept for direct `python3 claude-trs` usage).
- **`archive/claude`** — Earlier prototype (similar structure, mostly superseded).
- **`.claude/hooks/translate.py`** — Alternative deployment as a Claude Code `UserPromptSubmit` hook.
- **`tests/test_wrapper.py`** / **`tests/test_dummy.py`** — Test harness and dummy PTY server.
- **`tools/parse_log.py`** — Pretty-printer for PTY debug logs (`/tmp/claude-trs.log`).
- **`docs/PTY_LOG_ANALYSIS.md`** — Analysis notes on PTY output framing.

### How It Works

1. `run_wrapper()` forks a child process running the real Claude CLI under a PTY (`pty.openpty()`).
2. `_proxy_loop()` uses `select.select()` to multiplex stdin/stdout between the user and the Claude process.
3. When the user submits a line starting with `;;`, the line is handed to a background thread that calls `_do_translate()` via streaming HTTP (httpx).
4. Once translation completes, the translated text is injected into the PTY as if the user typed it.

### Translation Trigger

- Input line must start with `;;` (two semicolons).
- The `;;` prefix is stripped before sending to the translation API.
- Translation is non-blocking: a queue (`threading.Queue`) passes the result back to `_proxy_loop()`.

### Configuration

- Stored at `~/.config/claude-trs/config.json` (mode 0o600).
- Keys: `api_key`, `api_url`, `api_model`, `real_claude`, `target_lang`.
- Old key `ark_api_key` still accepted for backward compat.
- Env var fallbacks: `OPENAI_API_KEY`, then `VOLC_ARK_API_KEY`.
- Logs written to `/tmp/claude-trs.log`.

### API Details

- Supports any OpenAI-compatible chat completions endpoint.
- Default endpoint: `https://api.openai.com/v1/chat/completions`
- Default model: `gpt-4o-mini`
- Streaming responses parsed line-by-line (`data: ...` SSE format).

### Hook Mode (`.claude/hooks/translate.py`)

An alternative to the PTY wrapper. Registered as a `UserPromptSubmit` hook in Claude Code settings. Detects non-English prompts and injects an `additionalContext` field with the English translation before Claude processes the request.
