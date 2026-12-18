# chatworkbot

毎朝 Chatwork のルームに、次の2つのダイジェストを別々のメッセージで投稿するボットです。

| ダイジェスト | 設定ファイル | 主な情報源 |
|---|---|---|
| AI駆動開発ニュース | `config/feeds.yaml` | GitHub Releases, Zenn, Qiita, 公式ブログ, Hacker News |
| 脆弱性情報 | `config/security.yaml` | JPCERT/CC, IPA, JVN, CISA KEV（悪用が確認された脆弱性）, The Hacker News |

```
RSS / Atom / CISA KEV（JSON）
  → 期間・キーワードで絞り込み、投稿済みURLを除外
  → （任意）OpenAI API で重要な記事を選び、日本語で要約
  → Chatwork API v2 `POST /rooms/{room_id}/messages` で投稿
```

## 投稿例

```
[info][title]AI駆動開発ニュース 12/16（8件）[/title]1. Claude Code v2.x（Claude Code Releases）
〇〇機能が追加されました。…
https://github.com/anthropics/claude-code/releases/...
[hr]2. ...
[/info]
```

## セットアップ（GitHub Actions で毎日実行）

1. Chatwork でボット用アカウントを作り、[APIトークン](https://www.chatwork.com/service/packages/chatwork/subpackages/api/token.php)を発行して、投稿先ルームに参加させます。
   ルームIDは、ルームURL `https://www.chatwork.com/#!rid12345678` の `12345678` の部分です。
2. このリポジトリの **Settings → Secrets and variables → Actions** で次を登録します。

   | 種類 | 名前 | 必須 | 内容 |
   |---|---|---|---|
   | Secret | `CHATWORK_API_TOKEN` | 必須 | Chatwork の APIトークン |
   | Secret | `CHATWORK_ROOM_ID` | 必須 | 投稿先ルームID |
   | Secret | `OPENAI_API_KEY` | 任意 | 設定するとAIで選別・要約します。未設定ならタイトルとURLだけを投稿します |
   | Variable | `OPENAI_MODEL` | 任意 | 既定値は `gpt-4o-mini` |

3. **Actions → Post digests → Run workflow** で手動実行して確認します（`dry_run` にチェックすると投稿せずにログへ出力します）。
   以降は毎日 09:00 JST に自動実行されます。時刻は `.github/workflows/digest.yml` の `cron`（UTC）で変更できます。

投稿済みURLは `data/state.json`（脆弱性情報は `data/security_state.json`）に記録し、GitHub Actions のキャッシュで次回の実行へ引き継ぎます（30日で削除）。

## 情報源の変更

`config/feeds.yaml` または `config/security.yaml` を編集します。

| キー | 内容 |
|---|---|
| `title` | 投稿の見出し |
| `prompt` | AIで選別・要約するときの方針（省略するとAI駆動開発向けの既定値） |
| `feeds[].keywords` | タイトルか概要にいずれかを含む記事だけを対象にする |
| `feeds[].max_items` | 情報源ごとの最大件数 |
| `feeds[].type` | `rss`（既定、RSS/Atom）または `cisa_kev` |

新しいダイジェストを増やすときは、設定ファイルを追加し、`.github/workflows/digest.yml` に `--config` と `--state` を指定したステップを足します。

## ローカルで実行

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q

# 投稿せずに内容を確認
python -m chatworkbot.main --dry-run
python -m chatworkbot.main --config config/security.yaml --state data/security_state.json --dry-run

# 実際に投稿
export CHATWORK_API_TOKEN=... CHATWORK_ROOM_ID=... OPENAI_API_KEY=...
python -m chatworkbot.main
```

オプション: `--hours`（対象期間、既定26時間）、`--max-items`（最大件数、既定8件）、`--config`、`--state`。
