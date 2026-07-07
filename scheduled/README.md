# scheduled

Instagram (@zumies) の定期分析レポートを ntfy に通知するスクリプト。

## ig_report.py

Instagram Graph API からアカウント指標を取得し、日本語レポートを ntfy に push する。

### 実行に必要な環境変数

| 変数 | 説明 |
|------|------|
| `IG_USER_ID` | Instagram Business/Creator の user id |
| `IG_ACCESS_TOKEN` | 長期アクセストークン(**秘密**。コミット厳禁) |
| `NTFY_URL` | 通知先 ntfy トピック URL |
| `GRAPH` | (任意) Graph API ベース URL。既定 `https://graph.facebook.com/v25.0` |

### 実行

```sh
export IG_USER_ID=...
export IG_ACCESS_TOKEN=...
export NTFY_URL=https://ntfy.sh/xxxxx
python3 scheduled/ig_report.py
```

### メモ

- STEP3 のフォロワー純増は `follows_and_unfollows` を
  **`breakdown=follow_type` 付き**で取得する必要がある(無いと `total_value` が空で返る)。
  `FOLLOWER` = 新規フォロー数、`NON_FOLLOWER` = フォロー解除数。純増 = 前者 − 後者。
- 投稿の初速(STEP4)は grid 通常投稿のみ。trial reels は /media に出ないため含まれない。
- Instagram アプリ内のインサイト画面でも同等の指標は確認できる。
