# claude-trs

> Type in any language. Claude hears English.

**claude-trs** is a lightweight PTY wrapper for the [Claude CLI](https://claude.ai/code) that translates your input on the fly using any OpenAI-compatible API. Prefix your message with `;;` and it's translated to English before Claude ever sees it — no copy-pasting, no switching tabs, no interruption to your flow.

---

## How it works

```
You type:   ;;用 Python 写一个快速排序
              ↓  (translated silently in the background)
Claude sees: Write a quicksort in Python
```

The wrapper intercepts lines starting with `;;`, streams them through a translation model, and injects the English result back into the terminal — all without leaving the Claude session.

---

## Features

- **`;;` trigger** — only translates when you ask, zero interference otherwise
- **Streaming preview** — watch the translation appear word-by-word before it's sent
- **Any OpenAI-compatible API** — OpenAI, Azure, Groq, Ollama, Volc Ark, etc.
- **Zero runtime overhead** — translation runs in a background thread; input is never blocked
- **Single-file install** — one Python script, one dependency (`httpx`)
- **Also ships as a Claude Code hook** — use it without the wrapper if you prefer

---

## Requirements

- Python 3.10+
- [Claude CLI](https://claude.ai/code) installed
- `httpx` (`pip install httpx`)
- An API key for any OpenAI-compatible chat completions service

---

## Installation

```bash
# Clone
git clone https://github.com/yourname/claude-trs
cd claude-trs

# Install dependency
pip install httpx

# Run the installer (interactive)
python3 claude-trs --install
```

The installer will:
1. Find your Claude CLI binary automatically
2. Ask for your API endpoint, model, and key
3. Copy itself to `~/.local/bin/claude-trs`
4. Save config to `~/.config/claude-trs/config.json`

Make sure `~/.local/bin` is in your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

---

## Usage

```bash
# Start Claude with translation enabled
claude-trs

# All normal Claude flags work as usual
claude-trs --model claude-opus-4-5
```

Inside the session, just prefix any non-English line with `;;`:

```
> ;;こんにちは、調子はどうですか？
  ◆ translating: Hello, how are you doing?
```

Lines **without** `;;` are passed through to Claude unchanged.

---

## Configuration

```bash
# View and update settings interactively
claude-trs --config

# Remove binary and config (interactive confirmation)
claude-trs --uninstall
```

Config is stored at `~/.config/claude-trs/config.json`:

```json
{
  "api_key":   "sk-...",
  "api_url":   "https://api.openai.com/v1/chat/completions",
  "api_model": "gpt-4o-mini",
  "real_claude": "/usr/local/bin/claude"
}
```

You can also set the key via environment variable (no config file needed):

```bash
export OPENAI_API_KEY=sk-...
claude-trs
```

### Provider examples

| Provider | `api_url` | `api_model` |
|---|---|---|
| OpenAI | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1/chat/completions` | `llama-3.1-8b-instant` |
| Ollama (local) | `http://localhost:11434/v1/chat/completions` | `qwen2.5:7b` |
| Volc Ark (Doubao) | `https://ark.cn-beijing.volces.com/api/v3/chat/completions` | `doubao-seed-2-0-lite-260215` |
| Azure OpenAI | `https://<resource>.openai.azure.com/openai/deployments/<model>/chat/completions?api-version=2024-02-01` | *(set in URL)* |

---

## Claude Code hook (alternative mode)

If you'd rather not use the PTY wrapper, `claude-trs` also ships as a **Claude Code `UserPromptSubmit` hook**. It automatically detects non-English prompts and injects an English translation as context — no `;;` prefix needed.

Add to your Claude Code settings (`~/.claude/settings.json`):

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/.claude/hooks/translate.py"
          }
        ]
      }
    ]
  }
}
```

The hook reads the same `~/.config/claude-trs/config.json` config file.

---

## Debugging

Logs are written to `/tmp/claude-trs.log`:

```bash
tail -f /tmp/claude-trs.log
```

---

## License

MIT
