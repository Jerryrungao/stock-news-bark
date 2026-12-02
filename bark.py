import json
import ssl
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Dict, Tuple

from storage import add_push_log, mark_news_pushed

_SSL_CTX = ssl.create_default_context()

MARKET_LABELS = {
    "CN": "A股/国内",
    "HK": "港股",
    "US": "美股",
    "GLOBAL": "全球宏观",
}

SENTIMENT_LABELS = {
    "bullish": "偏利好",
    "bearish": "偏利空",
    "neutral": "中性",
}


def parse_bark_endpoint(raw: str) -> Tuple[str, str]:
    """
    Accepts:
      - Bare key: "AbCdEf123456"
      - Full URL: "https://api.day.app/AbCdEf123456"
      - Full URL with sample path: "https://api.day.app/AbCdEf123456/这里改成你自己的推送内容"
      - Self-hosted URL: "https://bark.example.com/AbCdEf123456/"
    Returns (endpoint_url, error_message).
    """
    val = (raw or "").strip()
    if not val:
        return "", "请先填写 Bark 推送链接或 Key"

    if val.startswith("http://") or val.startswith("https://"):
        parsed = urllib.parse.urlparse(val)
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return "", "Bark 链接缺少 Key（示例：https://api.day.app/你的Key）"
        key = parts[0]
        endpoint = f"{parsed.scheme}://{parsed.netloc}/{key}"
        return endpoint, ""
    else:
        key = val.strip("/").split("/")[0]
        if not key:
            return "", "Bark Key 格式无效"
        return f"https://api.day.app/{key}", ""


def is_in_quiet_hours(cfg: Dict[str, Any]) -> bool:
    if not cfg.get("quiet_hours_enabled"):
        return False
    try:
        now_hm = datetime.now().strftime("%H:%M")
        start = cfg.get("quiet_start", "23:30")
        end = cfg.get("quiet_end", "07:30")
        if start <= end:
            return start <= now_hm <= end
        else:
            # Overnight quiet window e.g. 23:30 -> 07:30
            return now_hm >= start or now_hm <= end
    except Exception:
        return False


def should_auto_push(item: Dict[str, Any], cfg: Dict[str, Any]) -> bool:
    if not cfg.get("bark_enabled"):
        return False
    if not (cfg.get("bark_url") or "").strip():
        return False
    if is_in_quiet_hours(cfg):
        return False

    # Keyword match always triggers push (unless market excluded? Let's allow keyword match across all markets!)
    if item.get("matched_keywords"):
        return True

    allowed_markets = cfg.get("push_markets") or ["CN", "HK", "US", "GLOBAL"]
    if item.get("market") not in allowed_markets:
        return False

    min_imp = cfg.get("push_min_importance", "high")
    imp = item.get("importance", "normal")
    if min_imp == "all":
        return True
    if min_imp == "medium":
        return imp in ("high", "medium")
    return imp == "high"


def send_bark_push(
    bark_url_or_key: str,
    title: str,
    body: str,
    group: str = "股市快讯",
    sound: str = "bell",
    url: str = "",
    high_priority: bool = False,
) -> Tuple[bool, str]:
    endpoint, err = parse_bark_endpoint(bark_url_or_key)
    if err:
        return False, err

    payload: Dict[str, Any] = {
        "title": title[:120],
        "body": body[:1500],
        "group": group or "股市快讯",
        "isArchive": 1,
    }
    if sound and sound != "default":
        payload["sound"] = sound
    if url and (url.startswith("http://") or url.startswith("https://")):
        payload["url"] = url
    if high_priority:
        payload["level"] = "timeSensitive"

    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10, context=_SSL_CTX) as resp:
            resp_body = resp.read().decode("utf-8", errors="replace")
            res = json.loads(resp_body)
            if res.get("code") == 200:
                return True, "推送成功"
            return False, f"Bark 返回异常：{res.get('message', resp_body)}"
    except Exception as e:
        return False, f"网络请求失败：{e}"


def push_news_item(item: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[bool, str]:
    market_cn = MARKET_LABELS.get(item.get("market", "GLOBAL"), "财经")
    sent_cn = SENTIMENT_LABELS.get(item.get("sentiment", "neutral"), "")
    imp_prefix = "🔴重大" if item.get("importance") == "high" else ("🟠重要" if item.get("importance") == "medium" else "📰快讯")
    sent_part = f"·{sent_cn}" if sent_cn and sent_cn != "中性" else ""
    kw_part = ""
    if item.get("matched_keywords"):
        kw_part = " [" + "/".join(item["matched_keywords"][:3]) + "]"

    push_title = f"{imp_prefix}｜{market_cn}{sent_part}{kw_part}"
    content = item.get("content") or item.get("title") or ""
    source_name = item.get("source_name") or ""
    push_body = f"{item.get('title', '')}\n\n{content}\n—— 来源：{source_name}"
    if item.get("title") and content.startswith(item["title"]):
        push_body = f"{content}\n—— 来源：{source_name}"

    ok, msg = send_bark_push(
        bark_url_or_key=cfg.get("bark_url", ""),
        title=push_title,
        body=push_body,
        group=cfg.get("bark_group", "股市快讯"),
        sound=cfg.get("bark_sound", "bell"),
        url=item.get("url", ""),
        high_priority=(item.get("importance") == "high" or bool(item.get("matched_keywords"))),
    )
    add_push_log(item.get("id"), item.get("title", push_title), "ok" if ok else "error", msg)
    if ok and item.get("id"):
        mark_news_pushed(item["id"])
    return ok, msg


def send_test_push(cfg: Dict[str, Any]) -> Tuple[bool, str]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ok, msg = send_bark_push(
        bark_url_or_key=cfg.get("bark_url", ""),
        title="✅ 股市新闻窗口 · Bark 推送测试",
        body=f"连接成功！你的 iPhone 已准备好接收国内外重要股市快讯。\n测试时间：{now_str}",
        group=cfg.get("bark_group", "股市快讯"),
        sound=cfg.get("bark_sound", "bell"),
        high_priority=True,
    )
    add_push_log(None, "Bark 测试推送", "ok" if ok else "error", msg)
    return ok, msg
