# PTY Log Analysis Report

Generated from `/tmp/claude-trs.log`
Analysis date: 2026-03-17

---

## Overview

| Metric | Value |
|--------|-------|
| Total PTY chunks parsed | 14,804 |
| Parse errors | 0 |
| Chunk size: min / median / max | 6 B / 55 B / 4,096 B |
| Chunks at buffer limit (≥ 4,095 B) | 623 |
| Translation events logged | 108 |

88% of chunks are under 100 bytes. 623 chunks hit the `os.read(master_fd, 4096)` buffer ceiling, which means their content was split across consecutive reads — consumers must handle split UTF-8 sequences and split ANSI escape codes.

---

## Chunk Categories

| Category | Count | % | Detection |
|----------|-------|---|-----------|
| **UI-REPAINT** | 12,608 | 85.2% | `?2026h` + cursor-up `\x1b[nA` |
| **OSC-TITLE** | 1,235 | 8.3% | `\x1b]0;...\x07` |
| **RESPONSE** | 594 | 4.0% | no `?2026`, no OSC |
| **INPUT-BOX** | 247 | 1.7% | `?2026h` + `❯` (U+276F) |
| **OSC+INPUT** | 67 | 0.5% | both `?2026h` and `\x1b]0;` |
| **UI-SYNC** | 53 | 0.4% | `?2026h` without cursor-up |

---

## Category Details

### UI-REPAINT (85.2%)

Claude Code wraps every TUI repaint in **DEC Synchronized Output** mode
(`\x1b[?2026h` … `\x1b[?2026l`). Inside this wrapper, cursor-up sequences
(`\x1b[nA`) reposition the cursor to overwrite existing lines — the defining
trait of a repaint vs a new-content write.

**Sub-types:**

| Sub-type | Notes |
|----------|-------|
| Spinner frame only | Single character update: `✢ ✶ ✽ ✻ ✾ * ·` |
| Spinner + activity label | Label appears next to spinner after ~2 s |
| Thinking timer | `(30s · thinking)`, `1m 0s · thinking` |
| Full status-bar repaint | Bottom bar with `◐ medium · /effort` |
| Session startup | `· Loading conversations…`, `✻ Resuming conversation…` |

**Spinner character frequency:**

| Char | Count |
|------|-------|
| `*` | 1,908 |
| `✻` | 1,765 |
| `✢` | 1,757 |
| `✶` | 1,756 |
| `·` | 1,449 |
| `✽` | 894 |

**Activity label frequency (top 20):**

| Label | Count |
|-------|-------|
| Cascading… | 175 |
| Cerebrating… | 152 |
| Pollinating… | 123 |
| Effecting… | 93 |
| Skedaddling… | 78 |
| Baking… | 74 |
| Bootstrapping… | 60 |
| Orbiting… | 60 |
| Working… | 57 |
| Deciphering… | 56 |
| Whisking… | 51 |
| Proofing… | 46 |
| Puzzling… | 46 |
| Bloviating… | 46 |
| Julienning… | 46 |
| Quantumizing… | 45 |
| Crafting… | 44 |
| Perambulating… | 43 |
| Swirling… | 43 |
| Hashing… | 40 |

40+ distinct labels observed in total.

---

### OSC-TITLE (8.3%)

Sets the terminal window/tab title via `\x1b]0;<text>\x07`.

| Title string | Count | Meaning |
|---|---|---|
| `⠐ Claude Code` | 591 | Processing — braille spinner frame 1 |
| `⠂ Claude Code` | 590 | Processing — braille spinner frame 2 |
| **`✳ Claude Code`** | **50** | **Response complete** |
| `''` (empty) | 4 | Session exit / restart |

The `⠐`/`⠂` pair alternates every ~0.3–1 s while Claude is thinking or
generating. **`✳ Claude Code` is the single most reliable "done" signal** —
it appears exactly once at the end of each response, before the input prompt
redraws.

Detection byte pattern: `b'\xe2\x9c\xb3'` (UTF-8 for U+2733 ✳).

---

### RESPONSE (4.0%)

Raw content chunks with **no `?2026` sync wrapper and no OSC title**. These
are Claude's actual streamed output tokens plus tool-result displays.

| Sub-type | Notes |
|----------|-------|
| Code diffs | ANSI green (`\x1b[38;5;77m`) adds, red (`\x1b[48;5;52m`) deletes, line numbers, `+`/`-` markers |
| Tool results | `●` bullet prefix; `⎿ Added N lines`, `⎿ Read N files` suffixes |
| Prose / explanation | Flowing text with color codes for emphasis |
| Full TUI redraw | 4,095–4,096 B — block-art header + full conversation history; appears on session resume or terminal resize |
| Session-end message | `Resume this session with: claude --resume <id>` in dim text |

The `⎿` marker (U+2BBF) appears in 557 chunks total and indicates
end-of-tool-result in Claude Code's TUI.

---

### INPUT-BOX (1.7%)

`?2026h`-wrapped chunks that also contain the `❯` prompt character (U+276F,
`\xe2\x9d\xaf`). These represent the input area being redrawn.

| Variant | Description |
|---------|-------------|
| Empty `❯ ` | Idle prompt, ready for input |
| `❯ <partial text>` | User is mid-typing; each keystroke triggers a redraw |
| Permission dialog | `❯ 1. Yes  2. Yes, allow reading from …  3. No` |
| Session tip | `❯ ⎿ Tip: Use /btw to ask a side question…` |

⚠️ **The `❯` character also appears inside permission dialogs**, making it
unreliable as a sole "response done" trigger. Use the `✳` OSC-TITLE instead.

---

### OSC+INPUT Hybrid (0.5%)

67 chunks contain both an OSC title sequence and a `?2026h` sync block.
These occur when two separate writes land in the same `os.read()` buffer
read — a `?2026l` close followed immediately by `\x1b]0;` in the pipe.
No special handling needed; classify by the presence of `?2026h` first.

---

### UI-SYNC (0.4%)

`?2026h`-wrapped chunks without cursor-up movement. Includes:
- Status bar updates that write in place without repositioning
- Short single-line refreshes
- Autocomplete overlay drawing

---

## Complete Request/Response Cycle

```
┌─ User typing ──────────────────────────────────────────────────────┐
│  INPUT-BOX chunks, 1–5 visible chars each (one per keystroke)      │
│  Rapid `?2026h`-wrapped redraws of the input line                  │
└────────────────────────────────────────────────────────────────────┘
         │ Enter pressed
         ▼
┌─ ;; Translation (if triggered) ────────────────────────────────────┐
│  INFO: translated '<chinese>' -> '<english>'                        │
│  INFO: injected: len=N '<english>'                                  │
└────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ Thinking phase ───────────────────────────────────────────────────┐
│  UI-REPAINT: spinner frames (✢✶✽✻✾*·) at ~8–15 fps                │
│  OSC-TITLE:  ⠐ ↔ ⠂ alternating every ~0.3 s                       │
│  UI-REPAINT: activity label appears after ~2 s                      │
│  UI-REPAINT: thinking timer after ~30 s                             │
└────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ Response streaming ───────────────────────────────────────────────┐
│  RESPONSE chunks (no ?2026 wrapper)                                 │
│  Content: prose, code diffs, tool results with ● and ⎿ markers     │
│  Chunk size up to 4,096 B; may split mid-UTF-8 or mid-ANSI         │
└────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ Done signal ──────────────────────────────────────────────────────┐
│  OSC-TITLE: `✳ Claude Code`   ← reliable "response complete" event │
│  UI-REPAINT: ◐ medium · /effort  (status bar returns to idle)      │
│  INPUT-BOX:  ❯                   (prompt ready)                     │
└────────────────────────────────────────────────────────────────────┘
         │ (if target_lang set)
         ▼
┌─ Output translation ───────────────────────────────────────────────┐
│  INFO: output-translated N chars to <lang>                          │
│  ◆ translation: <translated text>  (written to stdout)             │
└────────────────────────────────────────────────────────────────────┘
```

---

## Edge Cases & Gotchas

| Issue | Detail |
|-------|--------|
| Split UTF-8 | 35+ chunks begin with a continuation byte (`0x80`–`0xBF`) — the `os.read()` boundary cut a multi-byte codepoint |
| Split ANSI | Some 4,095-byte chunks end mid-escape (e.g. `\x1b[38;5;`); next chunk starts with the remainder |
| `❯` in dialogs | Permission dialogs use `❯` as a selection cursor, not just the input prompt — don't use it alone as a "done" signal |
| Hybrid OSC+?2026 | Buffer boundaries occasionally merge two writes into one chunk; check for `?2026h` presence first when classifying |
| Bracketed paste | `?2004h` / `?2004l` appear at session start/end and around overlays; don't confuse with content |

---

## Recommendations for `out_buf` Triggering

Based on this analysis, the most reliable trigger for flushing the output
translation buffer is the **`✳` OSC-TITLE**:

```python
elif b'\x1b]0;' in data and b'\xe2\x9c\xb3' in data:  # ✳ = U+2733
    out_buf.flush()
```

This fires exactly once per response, after all streaming is complete, and
is unambiguous (unlike `❯` which appears mid-response in permission dialogs).
