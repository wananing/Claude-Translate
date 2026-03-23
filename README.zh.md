# claude-trs

> 用任何语言输入，Claude 听到的是英文。

**claude-trs** 是 [Claude CLI](https://claude.ai/code) 的轻量级 PTY 包装器，通过任何兼容 OpenAI 的 API 实时翻译你的输入。在消息前加上 `;;`，它会在发送给 Claude 之前自动翻译成英文——无需复制粘贴，无需切换窗口，不打断你的工作流。

可选功能：将 Claude 的回复翻译回你的语言并内联显示在终端中。

---

## 工作原理

```
你输入：   ;;用 Python 写一个快速排序
              ↓  （在后台静默翻译）
Claude 看到：Write a quicksort in Python

Claude 回复：Here's a quicksort implementation...
              ↓  （翻译回中文，内联显示）
            ◆ translation: 这是一个快速排序实现...
```

包装器拦截以 `;;` 开头的行，通过翻译模型流式处理，并将英文结果注入终端——全程无需离开 Claude 会话。

---

## 功能特性

- **`;;` 触发** — 仅在需要时翻译，其他情况零干扰
- **流式预览** — 翻译逐字出现，发送前可预览
- **输出翻译** — Claude 的回复翻译回你的语言，内联显示
- **兼容任意 OpenAI API** — OpenAI、Azure、Groq、Ollama、火山方舟等
- **零运行时开销** — 翻译在后台线程运行，输入不会被阻塞
- **pip 安装** — `pip install claude-trs`
- **也可作为 Claude Code Hook 使用** — 如果不想用 PTY 包装器也可以

---

## 环境要求

- Python 3.10+
- 已安装 [Claude CLI](https://claude.ai/code)
- 任意兼容 OpenAI 的聊天补全服务的 API Key

---

## 安装

```bash
pip install git+https://github.com/wananing/Claude-Translate.git
```

或克隆后以开发模式安装：

```bash
git clone https://github.com/wananing/Claude-Translate.git
cd Claude-Translate
pip install -e .
```

然后运行配置向导：

```bash
claude-trs --setup
```

向导会：
1. 自动查找你的 Claude CLI 二进制文件
2. 询问 API 端点、模型和 Key
3. 可选配置输出翻译的目标语言
4. 将配置保存到 `~/.config/claude-trs/config.json`

---

## 使用方法

```bash
# 启动带翻译功能的 Claude
claude-trs

# 所有普通 Claude 参数照常使用
claude-trs --model claude-opus-4-5
```

在会话中，在任何非英文行前加上 `;;`：

```
> ;;你好，最近怎么样？
  ◆ translating: Hello, how have you been lately?
```

**不带** `;;` 的行直接传给 Claude，不做任何处理。

**输出翻译**（需配置 `target_lang`）：每次 Claude 回复后，翻译摘要会内联显示在终端。开始输入时自动消失。

---

## 配置

```bash
# 交互式查看和修改设置
claude-trs --config

# 首次配置
claude-trs --setup

# 删除配置（完全卸载请再执行 pip uninstall claude-trs）
claude-trs --uninstall
```

配置文件位于 `~/.config/claude-trs/config.json`：

```json
{
  "api_key":     "sk-...",
  "api_url":     "https://api.openai.com/v1/chat/completions",
  "api_model":   "gpt-4o-mini",
  "real_claude": "/usr/local/bin/claude",
  "target_lang": "Chinese"
}
```

也可以通过环境变量设置 Key（无需配置文件）：

```bash
export OPENAI_API_KEY=sk-...
claude-trs
```

### 服务商示例

| 服务商 | `api_url` | `api_model` |
|---|---|---|
| OpenAI | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1/chat/completions` | `llama-3.1-8b-instant` |
| Ollama（本地） | `http://localhost:11434/v1/chat/completions` | `qwen2.5:7b` |
| 火山方舟（豆包） | `https://ark.cn-beijing.volces.com/api/v3/chat/completions` | `doubao-seed-2-0-lite-260215` |
| Azure OpenAI | `https://<resource>.openai.azure.com/openai/deployments/<model>/chat/completions?api-version=2024-02-01` | *(在 URL 中指定)* |

---

## Claude Code Hook 模式（替代方案）

如果不想使用 PTY 包装器，`claude-trs` 也可以作为 **Claude Code `UserPromptSubmit` Hook** 使用。它自动检测非英文提示并注入英文翻译作为上下文——无需 `;;` 前缀。

在 Claude Code 设置中添加（`~/.claude/settings.json`）：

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

Hook 读取同一个 `~/.config/claude-trs/config.json` 配置文件。

---

## 调试

日志写入 `/tmp/claude-trs.log`：

```bash
tail -f /tmp/claude-trs.log
```

---

## 许可证

MIT
