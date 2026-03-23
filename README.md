# claude-trs

> Type in any language. Claude hears English.

[中文](README.zh.md) | [日本語](README.ja.md)

**claude-trs** is a lightweight PTY wrapper for the [Claude CLI](https://claude.ai/code) that translates your input on the fly using any OpenAI-compatible API. Prefix your message with `;;` and it's translated to English before Claude ever sees it — no copy-pasting, no switching tabs, no interruption to your flow.

Optionally, Claude's responses are translated back to your language and shown inline below the reply.

---

## How it works

```
You type:    ;;用 Python 写一个快速排序
               ↓  (translated silently in the background)
Claude sees: Write a quicksort in Python

Claude replies: Here's a quicksort implementation...
               ↓  (translated back, shown inline)
             ◆ translation: 这是一个快速排序实现...
```

The wrapper intercepts lines starting with `;;`, streams them through a translation model, and injects the English result back into the terminal — all without leaving the Claude session.

---

## Features

- **`;;` trigger** — only translates when you ask, zero interference otherwise
- **Streaming preview** — watch the translation appear word-by-word before it's sent
- **Output translation** — Claude's responses translated back to your language, shown inline
- **Any OpenAI-compatible API** — OpenAI, Azure, Groq, Ollama, Volc Ark, etc.
- **Zero runtime overhead** — translation runs in a background thread; input is never blocked
- **pip installable** — `pip install claude-trs`
- **Also ships as a Claude Code hook** — use it without the wrapper if you prefer

---

## Requirements

- Python 3.10+
- [Claude CLI](https://claude.ai/code) installed
- An API key for any OpenAI-compatible chat completions service

---

## Installation

```bash
pip install git+https://github.com/wananing/Claude-Translate.git
```

Or clone and install in editable mode for development:

```bash
git clone https://github.com/wananing/Claude-Translate.git
cd Claude-Translate
pip install -e .
```

Then run the setup wizard:

```bash
claude-trs --setup
```

The wizard will:
1. Find your Claude CLI binary automatically
2. Ask for your API endpoint, model, and key
3. Optionally configure a target language for output translation
4. Save config to `~/.config/claude-trs/config.json`

---

## Usage

```bash
# Start Claude with translation enabled
claude-trs

# All normal Claude flags work as usual
claude-trs --model claude-opus-4-5
```

Inside the session, prefix any non-English line with `;;`:

```
> ;;こんにちは、調子はどうですか？
  ◆ translating: Hello, how are you doing?
```

Lines **without** `;;` are passed through to Claude unchanged.

**Output translation** (if `target_lang` is configured): after each Claude response, a translated summary appears inline. It clears automatically when you start typing.

---

## Configuration

```bash
# View and update settings interactively
claude-trs --config

# First-time setup
claude-trs --setup

# Remove config (then pip uninstall claude-trs to fully remove)
claude-trs --uninstall
```

Config is stored at `~/.config/claude-trs/config.json`:

```json
{
  "api_key":     "sk-...",
  "api_url":     "https://api.openai.com/v1/chat/completions",
  "api_model":   "gpt-4o-mini",
  "real_claude": "/usr/local/bin/claude",
  "target_lang": "Chinese"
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
