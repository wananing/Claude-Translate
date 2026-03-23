#!/usr/bin/env python3
"""
UserPromptSubmit hook: detects the user's language, translates non-English
prompts to English for context, and instructs Claude to respond in the
user's language — keeping code, commands, and technical identifiers in English.
Supports any OpenAI-compatible API. Reads config from
~/.config/claude-trs/config.json (api_key, api_url, api_model).
"""
import json
import os
import sys

CONFIG_FILE = os.path.expanduser("~/.config/claude-trs/config.json")
DEFAULT_API_URL   = "https://api.openai.com/v1/chat/completions"
DEFAULT_API_MODEL = "gpt-4o-mini"


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {}


def detect_and_translate(prompt: str) -> tuple[str | None, str | None]:
    """
    Returns (language_name, english_translation).
    language_name is None if already English.
    english_translation is None if already English.
    """
    cfg = load_config()
    api_key = (cfg.get("api_key") or cfg.get("ark_api_key")
               or os.environ.get("OPENAI_API_KEY")
               or os.environ.get("VOLC_ARK_API_KEY", ""))
    api_url   = cfg.get("api_url",   DEFAULT_API_URL)
    api_model = cfg.get("api_model", DEFAULT_API_MODEL)

    if not api_key:
        print("Warning: no API key configured. Run: claude-trs --install", file=sys.stderr)
        return None, None

    try:
        import httpx
    except ImportError:
        print("Warning: 'httpx' not installed. Run: pip install httpx", file=sys.stderr)
        return None, None

    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": api_model,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Detect the language of the following text.\n"
                    "If it is already English, reply with exactly: ENGLISH\n"
                    "If it is not English, reply with exactly two lines:\n"
                    "LANGUAGE: <language name in English>\n"
                    "TRANSLATED: <English translation>\n\n"
                    f"Text: {prompt}"
                ),
            }
        ],
        "stream": False,
        "max_tokens": 2048,
    }
    if "volces.com" in api_url:
        payload["thinking"] = {"type": "disabled"}

    resp = httpx.post(api_url, json=payload, headers=headers, timeout=10.0)
    resp.raise_for_status()
    result = resp.json()["choices"][0]["message"]["content"].strip()

    if result.startswith("ENGLISH"):
        return None, None

    language = None
    translation = None
    for line in result.splitlines():
        if line.startswith("LANGUAGE:"):
            language = line[len("LANGUAGE:"):].strip()
        elif line.startswith("TRANSLATED:"):
            translation = line[len("TRANSLATED:"):].strip()

    return language, translation


def main():
    data = json.load(sys.stdin)
    prompt = data.get("prompt", "")

    if not prompt.strip():
        sys.exit(0)

    # Fast path: ASCII-only text is almost certainly English — skip API call.
    if prompt.isascii():
        sys.exit(0)

    language, translation = detect_and_translate(prompt)

    if language and translation:
        context_parts = [
            f"[Auto-translation]",
            f"Original ({language}): {prompt}",
            f"English: {translation}",
            "",
            "The user's message has been translated above. Please respond to the English translation.",
            "",
            f"[Response language instruction]",
            f"The user is communicating in {language}. For all descriptive, explanatory, and conversational "
            f"parts of your response, write in {language}. "
            f"Keep the following strictly in English: code blocks, shell commands, file paths, "
            f"variable/function/class names, error messages, and other technical identifiers.",
        ]
        output = {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": "\n".join(context_parts),
            }
        }
        print(json.dumps(output))

    sys.exit(0)


if __name__ == "__main__":
    main()
