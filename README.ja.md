# claude-trs

> どの言語で入力しても、Claude には英語で届く。

**claude-trs** は [Claude CLI](https://claude.ai/code) 向けの軽量 PTY ラッパーです。OpenAI 互換の API を使ってリアルタイムで入力を翻訳します。メッセージの先頭に `;;` を付けるだけで、Claude に届く前に英語に翻訳されます——コピー＆ペーストも、タブ切り替えも不要。作業の流れを妨げません。

オプションで、Claude の返答をあなたの言語に翻訳してターミナルにインライン表示することもできます。

---

## 仕組み

```
入力：      ;;Python でクイックソートを書いて
               ↓  （バックグラウンドで静かに翻訳）
Claude が受け取る：Write a quicksort in Python

Claude の返答：Here's a quicksort implementation...
               ↓  （日本語に翻訳してインライン表示）
             ◆ translation: クイックソートの実装を示します...
```

`;;` で始まる行を横取りし、翻訳モデルにストリーミング送信して、英語の結果をターミナルに注入します。Claude セッションを離れる必要はありません。

---

## 特徴

- **`;;` トリガー** — 必要なときだけ翻訳、それ以外はゼロ干渉
- **ストリーミングプレビュー** — 翻訳が単語ごとに表示され、送信前に確認できる
- **出力翻訳** — Claude の返答をあなたの言語に翻訳してインライン表示
- **OpenAI 互換 API** — OpenAI・Azure・Groq・Ollama・Volc Ark など
- **ゼロオーバーヘッド** — 翻訳はバックグラウンドスレッドで実行、入力はブロックされない
- **pip でインストール** — `pip install claude-trs`
- **Claude Code フックとしても利用可能** — PTY ラッパーが不要な場合に

---

## 動作要件

- Python 3.10 以上
- [Claude CLI](https://claude.ai/code) がインストール済み
- OpenAI 互換チャット補完サービスの API キー

---

## インストール

```bash
pip install git+https://github.com/wananing/Claude-Translate.git
```

開発モードでインストールする場合：

```bash
git clone https://github.com/wananing/Claude-Translate.git
cd Claude-Translate
pip install -e .
```

セットアップウィザードを実行：

```bash
claude-trs --setup
```

ウィザードの手順：
1. Claude CLI のバイナリを自動検出
2. API エンドポイント・モデル・キーを入力
3. 出力翻訳のターゲット言語を任意で設定
4. 設定を `~/.config/claude-trs/config.json` に保存

---

## 使い方

```bash
# 翻訳機能付きで Claude を起動
claude-trs

# 通常の Claude オプションはそのまま使える
claude-trs --model claude-opus-4-5
```

セッション内で、非英語の行の先頭に `;;` を付けるだけ：

```
> ;;こんにちは、調子はどうですか？
  ◆ translating: Hello, how are you doing?
```

`;;` を付けない行はそのまま Claude に渡されます。

**出力翻訳**（`target_lang` を設定した場合）：Claude が返答するたびに、翻訳が返答の直下にインライン表示されます。入力を始めると自動的に消えます。

---

## 設定

```bash
# 設定を対話的に確認・変更
claude-trs --config

# 初回セットアップ
claude-trs --setup

# 設定を削除（完全削除は pip uninstall claude-trs も実行）
claude-trs --uninstall
```

設定ファイルは `~/.config/claude-trs/config.json`：

```json
{
  "api_key":     "sk-...",
  "api_url":     "https://api.openai.com/v1/chat/completions",
  "api_model":   "gpt-4o-mini",
  "real_claude": "/usr/local/bin/claude",
  "target_lang": "Japanese"
}
```

環境変数でキーを設定することもできます（設定ファイル不要）：

```bash
export OPENAI_API_KEY=sk-...
claude-trs
```

### プロバイダー例

| プロバイダー | `api_url` | `api_model` |
|---|---|---|
| OpenAI | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1/chat/completions` | `llama-3.1-8b-instant` |
| Ollama（ローカル） | `http://localhost:11434/v1/chat/completions` | `qwen2.5:7b` |
| Volc Ark（Doubao） | `https://ark.cn-beijing.volces.com/api/v3/chat/completions` | `doubao-seed-2-0-lite-260215` |
| Azure OpenAI | `https://<resource>.openai.azure.com/openai/deployments/<model>/chat/completions?api-version=2024-02-01` | *(URL 内で指定)* |

---

## Claude Code フックモード（代替手段）

PTY ラッパーを使いたくない場合、`claude-trs` は **Claude Code の `UserPromptSubmit` フック** としても動作します。非英語のプロンプトを自動検出して英訳をコンテキストとして注入します——`;;` プレフィックス不要。

Claude Code 設定（`~/.claude/settings.json`）に追加：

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

フックは同じ `~/.config/claude-trs/config.json` を読み込みます。

---

## デバッグ

ログは `/tmp/claude-trs.log` に書き込まれます：

```bash
tail -f /tmp/claude-trs.log
```

---

## ライセンス

MIT
