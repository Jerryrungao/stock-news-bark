"""
GitHub Actions 云端定时运行入口：
抓取国内外影响股市的新闻 -> 过滤重大突发与自选关键词 -> 通过 Bark 推送到 iPhone。
完全使用 Python 标准库，零第三方依赖。
"""
import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from bark import MARKET_LABELS, SENTIMENT_LABELS, send_bark_push
from sources import fetch_all_sources

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "state"
STATE_FILE = STATE_DIR / "pushed_ids.json"

BJ_TZ = timezone(timedelta(hours=8))

DEFAULT_KEYWORDS = [
    # 持仓个股
    "宏昌电子",
    "水晶光电",
    "三花智控",
    "国轩高科",
    "神州信息",
    "拓维信息",
    "常山北明",
    "洽洽食品",
    "城地香江",
    "好想你",
    # 关注板块与主线
    "固态电池",
    "储能",
    "存储芯片",
    "AI短剧",
    "华为",
    "鸿蒙",
    "昇腾",
    "算力",
    "信创",
    "人形机器人",
    "创业板",
    # 国内外宏观重磅
    "美联储",
    "降息",
    "加息",
    "降准",
    "央行",
    "证监会",
    "关税",
    "英伟达",
    "人工智能",
    "半导体",
    "突发",
]


def load_pushed_state() -> Dict[str, int]:
    if not STATE_FILE.exists():
        return {}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {str(k): int(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def save_pushed_state(state: Dict[str, int]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    # Prune entries older than 7 days and keep at most 1500 IDs
    cutoff = int(time.time()) - 7 * 86400
    cleaned = {k: v for k, v in state.items() if v >= cutoff}
    if len(cleaned) > 1500:
        sorted_items = sorted(cleaned.items(), key=lambda kv: kv[1], reverse=True)[:1500]
        cleaned = dict(sorted_items)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False)


def is_bj_quiet_hours(quiet_spec: str) -> bool:
    """quiet_spec format: '23:30-07:30' (Beijing Time UTC+8). Empty disables quiet hours."""
    spec = (quiet_spec or "").strip()
    if not spec or "-" not in spec:
        return False
    try:
        start, end = [x.strip() for x in spec.split("-", 1)]
        now_hm = datetime.now(BJ_TZ).strftime("%H:%M")
        if start <= end:
            return start <= now_hm <= end
        return now_hm >= start or now_hm <= end
    except Exception:
        return False


def parse_csv_env(name: str, default: List[str]) -> List[str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return list(default)
    return [x.strip() for x in raw.replace("，", ",").replace("\n", ",").split(",") if x.strip()]


def should_push_cloud(
    item: Dict[str, Any],
    min_importance: str,
    allowed_markets: List[str],
) -> bool:
    if item.get("matched_keywords"):
        return True
    if item.get("market") not in allowed_markets:
        return False
    imp = item.get("importance", "normal")
    if min_importance == "all":
        return True
    if min_importance == "medium":
        return imp in ("high", "medium")
    return imp == "high"


def format_and_push(item: Dict[str, Any], bark_url: str, group: str, sound: str) -> bool:
    market_cn = MARKET_LABELS.get(item.get("market", "GLOBAL"), "财经")
    sent_cn = SENTIMENT_LABELS.get(item.get("sentiment", "neutral"), "")
    imp_prefix = (
        "🔴重大"
        if item.get("importance") == "high"
        else ("🟠重要" if item.get("importance") == "medium" else "📰快讯")
    )
    sent_part = f"·{sent_cn}" if sent_cn and sent_cn != "中性" else ""
    kw_part = ""
    if item.get("matched_keywords"):
        kw_part = " [" + "/".join(item["matched_keywords"][:3]) + "]"

    push_title = f"{imp_prefix}｜{market_cn}{sent_part}{kw_part}"
    content = item.get("content") or item.get("title") or ""
    source_name = item.get("source_name") or ""
    if item.get("title") and content.startswith(item["title"]):
        push_body = f"{content}\n—— 来源：{source_name}"
    else:
        push_body = f"{item.get('title', '')}\n\n{content}\n—— 来源：{source_name}"

    ok, msg = send_bark_push(
        bark_url_or_key=bark_url,
        title=push_title,
        body=push_body,
        group=group,
        sound=sound,
        url=item.get("url", ""),
        high_priority=(item.get("importance") == "high" or bool(item.get("matched_keywords"))),
    )
    print(f"[{'OK' if ok else 'ERR'}] {push_title} | {item.get('title', '')[:40]} -> {msg}")
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description="GitHub Actions 云端股市新闻 Bark 推送")
    parser.add_argument("--test", action="store_true", help="仅发送一条 Bark 测试推送")
    parser.add_argument("--dry-run", action="store_true", help="试跑抓取和筛选，不实际推送到 Bark")
    args = parser.parse_args()

    bark_url = os.environ.get("BARK_URL", "").strip()
    bark_group = os.environ.get("BARK_GROUP", "股市快讯").strip() or "股市快讯"
    bark_sound = os.environ.get("BARK_SOUND", "bell").strip() or "bell"
    min_importance = os.environ.get("PUSH_MIN_IMPORTANCE", "high").strip().lower() or "high"
    allowed_markets = parse_csv_env("PUSH_MARKETS", ["CN", "HK", "US", "GLOBAL"])
    keywords = parse_csv_env("PUSH_KEYWORDS", DEFAULT_KEYWORDS)
    quiet_hours = os.environ.get("QUIET_HOURS", "").strip()
    max_age_min = int(os.environ.get("MAX_AGE_MINUTES", "45") or "45")
    max_push_per_run = int(os.environ.get("MAX_PUSH_PER_RUN", "5") or "5")

    now_bj = datetime.now(BJ_TZ).strftime("%Y-%m-%d %H:%M:%S")
    print(f"=== 云端股市新闻巡检启动（北京时间 {now_bj}）===")

    if args.test or os.environ.get("TEST_PUSH", "").lower() == "true":
        if not bark_url:
            raise SystemExit("错误：未配置 BARK_URL Secret，无法发送测试推送。")
        ok, msg = send_bark_push(
            bark_url_or_key=bark_url,
            title="✅ GitHub 云端股市推送 · 测试成功",
            body=f"你的 iPhone 已成功接入 24 小时云端股市快讯推送！\n北京时间：{now_bj}",
            group=bark_group,
            sound=bark_sound,
            high_priority=True,
        )
        print(f"测试推送结果: ok={ok}, msg={msg}")
        if not ok:
            raise SystemExit(1)
        return

    if not args.dry_run and not bark_url:
        raise SystemExit("错误：未设置环境变量 BARK_URL（请在 GitHub 仓库 Settings -> Secrets 中添加 BARK_URL）。")

    if not args.dry_run and is_bj_quiet_hours(quiet_hours):
        print(f"当前处于北京时间免打扰时段（{quiet_hours}），跳过本次推送。")
        return

    sources_enabled = {
        "cls": True,
        "wscn": True,
        "eastmoney": True,
        "sina": True,
        "cnbc": True,
        "yahoo": True,
    }
    items, health = fetch_all_sources(sources_enabled, keywords)
    for sid, h in health.items():
        print(f"  源 [{h['name']}]: status={h['status']}, count={h['count']} {h['error']}")

    pushed_state = load_pushed_state()
    now_ts = int(time.time())
    min_pub_ts = now_ts - max_age_min * 60

    # Filter unseen, fresh, and matching importance/market/keyword rules
    candidates = []
    for it in items:
        if it["id"] in pushed_state:
            continue
        if int(it.get("published_ts", now_ts)) < min_pub_ts:
            continue
        if should_push_cloud(it, min_importance, allowed_markets):
            candidates.append(it)

    # Sort oldest -> newest so notifications arrive in chronological order
    candidates.sort(key=lambda x: x.get("published_ts", 0))
    to_push = candidates[-max_push_per_run:]
    print(f"本次共抓取 {len(items)} 条，命中推送条件 {len(candidates)} 条，计划推送 {len(to_push)} 条。")

    pushed_count = 0
    for it in to_push:
        if args.dry_run:
            print(f"[DRY-RUN] {it['market']} | {it['importance']} | {it['title']}")
            continue
        if format_and_push(it, bark_url, bark_group, bark_sound):
            pushed_state[it["id"]] = now_ts
            pushed_count += 1
            time.sleep(0.4)

    # Also mark remaining unseen matched candidates as seen so they aren't delayed-pushed later
    if not args.dry_run:
        for it in candidates:
            pushed_state.setdefault(it["id"], now_ts)
        save_pushed_state(pushed_state)

    print(f"=== 巡检结束：成功推送 {pushed_count} 条 ===")


if __name__ == "__main__":
    main()
