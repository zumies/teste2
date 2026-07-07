#!/usr/bin/env python3
"""
Instagram (@zumies) アカウント分析レポート → ntfy 通知スクリプト。

Instagram Graph API からアカウント指標(フォロワー推移・リーチ・投稿初速など)を
取得し、日本語レポートを組み立てて ntfy に push する。

必要な環境変数:
    IG_USER_ID        Instagram Business/Creator の user id
    IG_ACCESS_TOKEN   長期アクセストークン(秘密。絶対にコミットしない)
    NTFY_URL          通知先 ntfy トピック URL
    GRAPH             (任意) Graph API ベース URL。既定 https://graph.facebook.com/v25.0

使い方:
    export IG_USER_ID=...
    export IG_ACCESS_TOKEN=...
    export NTFY_URL=https://ntfy.sh/xxxxx
    python3 scheduled/ig_report.py
"""
import json, time, os, sys, urllib.request, urllib.parse, urllib.error, subprocess

IG_USER_ID = os.environ.get("IG_USER_ID")
TOKEN = os.environ.get("IG_ACCESS_TOKEN")
NTFY_URL = os.environ.get("NTFY_URL")
GRAPH = os.environ.get("GRAPH", "https://graph.facebook.com/v25.0")

missing = [k for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "NTFY_URL")
           if not os.environ.get(k)]
if missing:
    print("ERROR: missing env vars: " + ", ".join(missing), file=sys.stderr)
    sys.exit(2)

now = int(time.time())
d14 = now - 14 * 86400
d7 = now - 7 * 86400


def get(path, params):
    params = dict(params)
    params["access_token"] = TOKEN
    url = f"{GRAPH}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"error": {"message": f"HTTP {e.code}"}}
    except Exception as e:
        return {"error": {"message": str(e)}}


# STEP 1 — account snapshot
snap = get(IG_USER_ID, {"fields": "username,followers_count,follows_count,media_count"})
if "error" in snap:
    e = snap["error"]
    if e.get("code") == 190:
        body = "⚠️ IGトークンが失効しました。更新が必要です。"
        subprocess.run(["curl", "-s", "-H", "Title: 📈 IG分析", "-d", body, NTFY_URL])
        print(body)
        sys.exit(0)
    print("SNAPSHOT ERROR:", e, file=sys.stderr)
    sys.exit(1)

followers = snap.get("followers_count")
media_count = snap.get("media_count")


# STEP 2 — insights time series (推移)
def series(metric):
    r = get(f"{IG_USER_ID}/insights", {"metric": metric, "period": "day",
            "metric_type": "time_series", "since": d14, "until": now})
    if "error" in r:
        return None
    try:
        pts = r["data"][0]["values"]
        return [p.get("value") for p in pts if isinstance(p.get("value"), (int, float))]
    except Exception:
        return None


metrics = ["reach", "profile_views", "accounts_engaged", "total_interactions"]
mres = {}
for m in metrics:
    s = series(m)
    if s is None:
        r1 = get(f"{IG_USER_ID}/insights", {"metric": m, "period": "day",
                 "metric_type": "total_value", "since": d7, "until": now})
        try:
            mres[m] = {"fallback7d": r1["data"][0]["total_value"]["value"]}
        except Exception:
            mres[m] = None
    else:
        mres[m] = {"series": s}


def fmt_metric(name_ja, m):
    r = mres.get(m)
    if not r:
        return f"{name_ja}: 取得不可"
    if "fallback7d" in r:
        return f"{name_ja}: 直近7日計 {r['fallback7d']}"
    vals = r["series"]
    if not vals:
        return f"{name_ja}: データなし"
    latest = vals[-1]
    prev = vals[-2] if len(vals) >= 2 else None
    last7 = sum(vals[-7:])
    avg7 = round(last7 / min(7, len(vals)), 1)
    dcmp = ""
    if prev:
        diff = latest - prev
        pct = round(diff / prev * 100, 1)
        arrow = "↑" if diff > 0 else ("↓" if diff < 0 else "→")
        dcmp = f" 前日比{arrow}{diff:+d}({pct:+.1f}%)"
    trend = ""
    if len(vals) >= 4:
        recent = sum(vals[-3:]) / 3
        older = sum(vals[-7:-3]) / max(1, len(vals[-7:-3]))
        trend = "上昇傾向" if recent > older * 1.05 else ("鈍化" if recent < older * 0.95 else "横ばい")
    return f"{name_ja}: 最新{latest}{dcmp} / 7日計{last7}・平均{avg7} {trend}".rstrip()


# STEP 3 — follower net change (breakdown=follow_type が必須)
netstr = ""
fu = get(f"{IG_USER_ID}/insights", {"metric": "follows_and_unfollows", "period": "day",
         "metric_type": "total_value", "breakdown": "follow_type",
         "since": d7, "until": now})
try:
    results = fu["data"][0]["total_value"]["breakdowns"][0]["results"]
    vals = {r["dimension_values"][0]: r["value"] for r in results}
    gained = vals.get("FOLLOWER", 0)     # 新規フォロー
    lost = vals.get("NON_FOLLOWER", 0)   # フォロー解除
    netstr = f"7日純増 {gained - lost:+d}(フォロー+{gained}/解除-{lost})"
except Exception:
    netstr = "純増データ取得不可"


# STEP 4 — recent posts momentum (grid通常投稿のみ / trial reels は含まれない)
media = get(f"{IG_USER_ID}/media", {
    "fields": "id,caption,permalink,timestamp,like_count,comments_count,media_product_type",
    "limit": 12})
post_lines = []
best = None
try:
    for it in media.get("data", [])[:6]:
        mid = it["id"]
        ins = get(f"{mid}/insights", {"metric": "reach,saved,shares"})
        vals = {}
        for d in ins.get("data", []):
            try:
                vals[d["name"]] = d["values"][0]["value"]
            except Exception:
                vals[d["name"]] = 0
        ts = it.get("timestamp", "")[:10]
        typ = it.get("media_product_type", "")
        reach = vals.get("reach", 0)
        saved = vals.get("saved", 0)
        shares = vals.get("shares", 0)
        like = it.get("like_count", 0)
        post_lines.append(f"・{ts} {typ} reach{reach}/like{like}/save{saved}/share{shares}")
        if best is None or reach > best[0]:
            best = (reach, saved, ts)
except Exception as e:
    post_lines.append(f"投稿取得エラー: {e}")


# STEP 5 — build Japanese report
rep = [f"📊 規模: フォロワー{followers} / {netstr} / 投稿{media_count}",
       "📈 推移(直近14日):",
       "  " + fmt_metric("リーチ", "reach"),
       "  " + fmt_metric("プロフ訪問", "profile_views"),
       "  " + fmt_metric("エンゲージ済", "accounts_engaged"),
       "  " + fmt_metric("インタラクション", "total_interactions"),
       "🆕 直近投稿の初速(新しい順・grid通常投稿のみ / trial reelsは非表示):"]
rep += ["  " + l for l in post_lines]
if best:
    rep.append(f"🔎 直近ベスト: {best[2]} reach{best[0]}/save{best[1]}")
report = "\n".join(rep)
print(report)


# STEP 6 — push to ntfy
data = report[:3500].encode("utf-8")
req = urllib.request.Request(NTFY_URL, data=data,
                             headers={"Title": "📈 IG分析", "Markdown": "yes"})
try:
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()
    print("[ntfy pushed]")
except Exception as e:
    print(f"[ntfy push failed: {e}]", file=sys.stderr)
