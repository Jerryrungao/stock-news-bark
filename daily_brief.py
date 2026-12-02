"""
每日定时简报（零第三方依赖）：
1. --mode morning : 北京时间 08:30 盘前早报（隔夜美股/港股行情 + 隔夜重大与持仓相关快讯）
2. --mode close   : 北京时间 15:10 盘后持仓汇总（大盘收盘 + 14 只持仓标的涨跌幅排行与红绿统计）
"""
import argparse
import os
import ssl
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple

from bark import send_bark_push
from cloud_push import DEFAULT_KEYWORDS, parse_csv_env
from sources import fetch_all_sources

BJ_TZ = timezone(timedelta(hours=8))
_SSL_CTX = ssl.create_default_context()

# 你的 14 只持仓标的（代码, 名称）
DEFAULT_HOLDINGS: List[Tuple[str, str]] = [
    ("sz159915", "创业板ETF易方达"),
    ("sh603002", "宏昌电子"),
    ("sz002273", "水晶光电"),
    ("sz002050", "三花智控"),
    ("sz159852", "软件ETF嘉实"),
    ("sz159256", "创业板软件ETF"),
    ("sh510980", "上证指数ETF"),
    ("sz002074", "国轩高科"),
    ("sz000555", "神州信息"),
    ("sz002261", "拓维信息"),
    ("sz000158", "常山北明"),
    ("sz002557", "洽洽食品"),
    ("sh603887", "城地香江"),
    ("sz002582", "好想你"),
]

CN_INDICES: List[Tuple[str, str]] = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
]

GLOBAL_INDICES: List[Tuple[str, str]] = [
    ("usIXIC", "纳斯达克"),
    ("usINX", "标普500"),
    ("usDJI", "道琼斯"),
    ("usNVDA", "英伟达"),
    ("hkHSI", "恒生指数"),
    ("hkHSTECH", "恒生科技"),
]


def fetch_tencent_quotes(codes: List[str]) -> Dict[str, Dict[str, Any]]:
    """Fetch real-time / latest close quotes from Tencent Finance public endpoint."""
    if not codes:
        return {}
    url = "https://qt.gtimg.cn/q=" + ",".join(codes)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://gu.qq.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=10, context=_SSL_CTX) as resp:
        raw = resp.read().decode("gbk", errors="replace")

    result: Dict[str, Dict[str, Any]] = {}
    for line in raw.strip().splitlines():
        if "=" not in line or "~" not in line:
            continue
        left, right = line.split("=", 1)
        code = left.replace("v_", "").strip()
        payload = right.strip().strip(";").strip('"')
        parts = payload.split("~")
        if len(parts) < 35:
            continue
        try:
            name = parts[1].strip()
            price = float(parts[3]) if parts[3] else 0.0
            prev_close = float(parts[4]) if parts[4] else 0.0
            pct = float(parts[32]) if parts[32] else (
                ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0
            )
            result[code] = {
                "code": code,
                "name": name,
                "price": price,
                "prev_close": prev_close,
                "pct": pct,
            }
        except Exception:
            continue
    return result


def fmt_pct(pct: float) -> str:
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.2f}%"


def build_morning_brief(keywords: List[str]) -> Tuple[str, str]:
    now_bj = datetime.now(BJ_TZ)
    date_str = now_bj.strftime("%m-%d")

    lines: List[str] = ["【隔夜外盘速览】"]
    try:
        quotes = fetch_tencent_quotes([c for c, _ in GLOBAL_INDICES])
        for code, fallback_name in GLOBAL_INDICES:
            q = quotes.get(code)
            if not q or q["price"] <= 0:
                continue
            icon = "🔴" if q["pct"] > 0 else ("🟢" if q["pct"] < 0 else "⚪")
            lines.append(f"{icon} {fallback_name}：{q['price']:.2f}（{fmt_pct(q['pct'])}）")
    except Exception as e:
        lines.append(f"（外盘行情拉取失败：{e}）")

    # Fetch overnight high-impact / watchlist news (last 14 hours)
    lines.append("")
    lines.append("【隔夜重点与持仓相关快讯】")
    try:
        items, _ = fetch_all_sources(
            {"cls": True, "wscn": True, "eastmoney": True, "sina": True, "cnbc": True, "yahoo": False},
            keywords,
        )
        cutoff = int(time.time()) - 14 * 3600
        picked = [
            it for it in items
            if int(it.get("published_ts", 0)) >= cutoff
            and (it.get("importance") == "high" or it.get("matched_keywords"))
        ]
        # Deduplicate by title prefix and sort newest first
        seen_titles = set()
        top_news = []
        for it in sorted(picked, key=lambda x: x.get("published_ts", 0), reverse=True):
            key = it.get("title", "")[:18]
            if key and key not in seen_titles:
                seen_titles.add(key)
                top_news.append(it)
            if len(top_news) >= 6:
                break

        if top_news:
            for idx, it in enumerate(top_news, 1):
                tag = "★" if it.get("matched_keywords") else "•"
                lines.append(f"{idx}. {tag} {it['title'][:58]}")
        else:
            lines.append("隔夜暂无特别重磅突发，关注早盘量能变化。")
    except Exception as e:
        lines.append(f"（新闻汇总拉取失败：{e}）")

    title = f"☀️ 盘前早报 · {date_str}"
    return title, "\n".join(lines)


def build_close_brief() -> Tuple[str, str]:
    now_bj = datetime.now(BJ_TZ)
    date_str = now_bj.strftime("%m-%d")

    all_codes = [c for c, _ in CN_INDICES] + [c for c, _ in DEFAULT_HOLDINGS]
    quotes = fetch_tencent_quotes(all_codes)

    lines: List[str] = ["【大盘收盘】"]
    idx_parts = []
    for code, label in CN_INDICES:
        q = quotes.get(code)
        if q and q["price"] > 0:
            idx_parts.append(f"{label} {fmt_pct(q['pct'])}")
    lines.append(" | ".join(idx_parts) if idx_parts else "大盘数据暂未获取")

    holding_rows = []
    up_cnt = 0
    down_cnt = 0
    flat_cnt = 0
    for code, label in DEFAULT_HOLDINGS:
        q = quotes.get(code)
        if not q or q["price"] <= 0:
            continue
        pct = q["pct"]
        if pct > 0:
            up_cnt += 1
        elif pct < 0:
            down_cnt += 1
        else:
            flat_cnt += 1
        holding_rows.append((label, q["price"], pct))

    holding_rows.sort(key=lambda x: x[2], reverse=True)
    avg_pct = (
        sum(x[2] for x in holding_rows) / len(holding_rows) if holding_rows else 0.0
    )

    lines.append("")
    lines.append(f"【持仓收盘明细（红{up_cnt} 绿{down_cnt} 均{fmt_pct(avg_pct)}）】")
    for label, price, pct in holding_rows:
        if pct >= 9.5:
            icon = "🔥"
        elif pct > 0:
            icon = "🔴"
        elif pct < 0:
            icon = "🟢"
        else:
            icon = "⚪"
        price_fmt = f"{price:.3f}" if price < 5 else f"{price:.2f}"
        lines.append(f"{icon} {label}：{price_fmt}（{fmt_pct(pct)}）")

    title = f"📊 盘后持仓汇总 {date_str}｜红{up_cnt}绿{down_cnt} 均{fmt_pct(avg_pct)}"
    return title, "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="每日盘前早报与盘后持仓汇总 Bark 推送")
    parser.add_argument("--mode", choices=["morning", "close"], required=True)
    parser.add_argument("--dry-run", action="store_true", help="仅打印内容，不发送 Bark")
    args = parser.parse_args()

    bark_url = os.environ.get("BARK_URL", "").strip()
    bark_sound = os.environ.get("BARK_SOUND", "bell").strip() or "bell"
    keywords = parse_csv_env("PUSH_KEYWORDS", DEFAULT_KEYWORDS)

    if args.mode == "morning":
        title, body = build_morning_brief(keywords)
        group = "盘前早报"
    else:
        title, body = build_close_brief()
        group = "持仓汇总"

    print(title)
    print("-" * 40)
    print(body)
    print("-" * 40)

    if args.dry_run:
        return

    if not bark_url:
        raise SystemExit("错误：未配置 BARK_URL Secret。")

    ok, msg = send_bark_push(
        bark_url_or_key=bark_url,
        title=title,
        body=body,
        group=group,
        sound=bark_sound,
        high_priority=True,
    )
    print(f"Bark 推送结果: ok={ok}, msg={msg}")
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
