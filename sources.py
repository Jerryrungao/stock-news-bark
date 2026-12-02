import email.utils
import hashlib
import json
import ssl
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Dict, List, Tuple

from analyzer import classify_news, clean_html

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/xml, application/xml, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

_SSL_CTX = ssl.create_default_context()


def _http_get(url: str, timeout: int = 8) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
        return resp.read()


def _make_id(source_id: str, raw_key: str) -> str:
    digest = hashlib.sha1(f"{source_id}:{raw_key}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    return f"{source_id}_{digest}"


def _parse_iso_or_rfc_time(val: str) -> int:
    if not val:
        return int(time.time())
    try:
        dt = email.utils.parsedate_to_datetime(val)
        return int(dt.timestamp())
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            dt = datetime.strptime(val.strip(), fmt)
            return int(dt.timestamp())
        except Exception:
            continue
    return int(time.time())


def fetch_cls(user_keywords: List[str]) -> List[Dict[str, Any]]:
    url = "https://www.cls.cn/nodeapi/updateTelegraphList?app=CailianpressWeb&os=web&rn=30"
    raw = _http_get(url)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    roll = data.get("data", {}).get("roll_data", [])
    items = []
    for row in roll:
        content = clean_html(row.get("content") or row.get("brief") or "")
        title = clean_html(row.get("title") or "")
        if not title:
            # Extract 【Title】 if present
            if content.startswith("【") and "】" in content[:60]:
                end = content.index("】")
                title = content[1:end]
            else:
                title = content[:42] + ("..." if len(content) > 42 else "")
        if not content:
            content = title
        level = str(row.get("level", "C")).upper()
        native_imp = "high" if level in ("A", "B") else "normal"
        ts = int(row.get("ctime") or time.time())
        article_id = str(row.get("id") or title)
        link = f"https://www.cls.cn/detail/{article_id}" if row.get("id") else "https://www.cls.cn/telegraph"
        meta = classify_news(title, content, "cls", native_imp, user_keywords)
        items.append(
            {
                "id": _make_id("cls", article_id),
                "source_id": "cls",
                "source_name": "财联社电报",
                "title": title,
                "content": content,
                "url": link,
                "published_ts": ts,
                **meta,
            }
        )
    return items


def fetch_wscn(user_keywords: List[str]) -> List[Dict[str, Any]]:
    url = "https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=30"
    raw = _http_get(url)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    rows = data.get("data", {}).get("items", [])
    items = []
    for row in rows:
        content = clean_html(row.get("content_text") or row.get("content") or "")
        title = clean_html(row.get("title") or "")
        if not title:
            title = content[:46] + ("..." if len(content) > 46 else "")
        if not content:
            continue
        score = int(row.get("score") or 1)
        native_imp = "high" if score >= 2 else "normal"
        ts = int(row.get("display_time") or time.time())
        article_id = str(row.get("id") or title)
        link = row.get("uri") or "https://wallstreetcn.com/live/global"
        meta = classify_news(title, content, "wscn", native_imp, user_keywords)
        items.append(
            {
                "id": _make_id("wscn", article_id),
                "source_id": "wscn",
                "source_name": "华尔街见闻",
                "title": title,
                "content": content,
                "url": link,
                "published_ts": ts,
                **meta,
            }
        )
    return items


def fetch_eastmoney(user_keywords: List[str]) -> List[Dict[str, Any]]:
    url = (
        "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
        "?client=web&biz=web_724&fastColumn=102&sortEnd=&pageSize=30&req_trace=1"
    )
    raw = _http_get(url)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    rows = data.get("data", {}).get("fastNewsList", [])
    items = []
    for row in rows:
        title = clean_html(row.get("title") or "")
        summary = clean_html(row.get("summary") or "")
        content = summary or title
        if not title:
            title = content[:45] + ("..." if len(content) > 45 else "")
        if not content:
            continue
        ts = _parse_iso_or_rfc_time(row.get("showTime") or "")
        code = str(row.get("code") or title)
        link = f"https://finance.eastmoney.com/a/{code}.html" if row.get("code") else "https://kuaixun.eastmoney.com/"
        meta = classify_news(title, content, "eastmoney", "normal", user_keywords)
        items.append(
            {
                "id": _make_id("eastmoney", code),
                "source_id": "eastmoney",
                "source_name": "东方财富7x24",
                "title": title,
                "content": content,
                "url": link,
                "published_ts": ts,
                **meta,
            }
        )
    return items


def fetch_sina(user_keywords: List[str]) -> List[Dict[str, Any]]:
    url = "https://zhibo.sina.com.cn/api/zhibo/feed?page=1&page_size=30&zhibo_id=152&tag_id=0&type=0"
    raw = _http_get(url)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    rows = data.get("result", {}).get("data", {}).get("feed", {}).get("list", [])
    items = []
    for row in rows:
        content = clean_html(row.get("rich_text") or "")
        if not content:
            continue
        if content.startswith("【") and "】" in content[:60]:
            end = content.index("】")
            title = content[1:end]
        else:
            title = content[:44] + ("..." if len(content) > 44 else "")
        ts = _parse_iso_or_rfc_time(row.get("create_time") or "")
        doc_id = str(row.get("id") or title)
        link = row.get("docurl") or "https://finance.sina.com.cn/7x24/"
        tags = row.get("tag", []) or []
        tag_names = [t.get("name", "") for t in tags if isinstance(t, dict)]
        native_imp = "high" if any(x in tag_names for x in ("焦点", "重磅", "突发")) else "normal"
        meta = classify_news(title, content, "sina", native_imp, user_keywords)
        items.append(
            {
                "id": _make_id("sina", doc_id),
                "source_id": "sina",
                "source_name": "新浪财经7x24",
                "title": title,
                "content": content,
                "url": link,
                "published_ts": ts,
                **meta,
            }
        )
    return items


def _fetch_rss(
    url: str, source_id: str, source_name: str, user_keywords: List[str], limit: int = 20
) -> List[Dict[str, Any]]:
    raw = _http_get(url, timeout=10)
    root = ET.fromstring(raw)
    items = []
    for item_el in root.findall(".//item")[:limit]:
        title = clean_html(item_el.findtext("title") or "")
        desc = clean_html(item_el.findtext("description") or "")
        link = (item_el.findtext("link") or "").strip()
        pub_date = item_el.findtext("pubDate") or ""
        if not title:
            continue
        content = desc if desc else title
        ts = _parse_iso_or_rfc_time(pub_date)
        meta = classify_news(title, content, source_id, "normal", user_keywords)
        items.append(
            {
                "id": _make_id(source_id, link or title),
                "source_id": source_id,
                "source_name": source_name,
                "title": title,
                "content": content,
                "url": link,
                "published_ts": ts,
                **meta,
            }
        )
    return items


def fetch_cnbc(user_keywords: List[str]) -> List[Dict[str, Any]]:
    return _fetch_rss(
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
        "cnbc",
        "CNBC Markets",
        user_keywords,
    )


def fetch_yahoo(user_keywords: List[str]) -> List[Dict[str, Any]]:
    return _fetch_rss(
        "https://finance.yahoo.com/news/rssindex",
        "yahoo",
        "Yahoo Finance",
        user_keywords,
    )


SOURCE_REGISTRY = {
    "cls": ("财联社电报", fetch_cls),
    "wscn": ("华尔街见闻", fetch_wscn),
    "eastmoney": ("东方财富7x24", fetch_eastmoney),
    "sina": ("新浪财经7x24", fetch_sina),
    "cnbc": ("CNBC Markets", fetch_cnbc),
    "yahoo": ("Yahoo Finance", fetch_yahoo),
}


def fetch_all_sources(
    sources_enabled: Dict[str, bool], user_keywords: List[str]
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    all_items: List[Dict[str, Any]] = []
    health: Dict[str, Dict[str, Any]] = {}
    now_ts = int(time.time())

    for sid, (sname, fn) in SOURCE_REGISTRY.items():
        if not sources_enabled.get(sid, True):
            health[sid] = {"name": sname, "status": "disabled", "count": 0, "error": "", "ts": now_ts}
            continue
        try:
            items = fn(user_keywords)
            all_items.extend(items)
            health[sid] = {
                "name": sname,
                "status": "ok",
                "count": len(items),
                "error": "",
                "ts": now_ts,
            }
        except Exception as e:
            health[sid] = {
                "name": sname,
                "status": "error",
                "count": 0,
                "error": str(e)[:120],
                "ts": now_ts,
            }

    return all_items, health
