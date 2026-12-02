import sqlite3
import threading
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from config import DATA_DIR

DB_PATH = DATA_DIR / "news.db"
_DB_LOCK = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS news (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    url TEXT NOT NULL,
                    market TEXT NOT NULL,
                    importance TEXT NOT NULL,
                    sentiment TEXT NOT NULL,
                    matched_keywords TEXT NOT NULL DEFAULT '',
                    published_ts INTEGER NOT NULL,
                    fetched_ts INTEGER NOT NULL,
                    pushed INTEGER NOT NULL DEFAULT 0,
                    pushed_ts INTEGER DEFAULT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_news_published ON news(published_ts DESC);
                CREATE INDEX IF NOT EXISTS idx_news_market ON news(market);
                CREATE INDEX IF NOT EXISTS idx_news_importance ON news(importance);

                CREATE TABLE IF NOT EXISTS push_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    news_id TEXT,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_ts INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_push_log_ts ON push_log(created_ts DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()


def insert_news_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Insert news items, ignoring duplicates. Returns list of newly inserted items."""
    if not items:
        return []
    newly_inserted = []
    now_ts = int(time.time())
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.cursor()
            for item in items:
                cur.execute("SELECT 1 FROM news WHERE id = ?", (item["id"],))
                if cur.fetchone():
                    continue
                cur.execute(
                    """
                    INSERT INTO news (
                        id, source_id, source_name, title, content, url,
                        market, importance, sentiment, matched_keywords,
                        published_ts, fetched_ts, pushed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        item["id"],
                        item["source_id"],
                        item["source_name"],
                        item["title"],
                        item["content"],
                        item["url"],
                        item["market"],
                        item["importance"],
                        item["sentiment"],
                        ",".join(item.get("matched_keywords", [])),
                        int(item.get("published_ts", now_ts)),
                        now_ts,
                    ),
                )
                newly_inserted.append(item)
            conn.commit()
        finally:
            conn.close()
    return newly_inserted


def mark_news_pushed(news_id: str) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE news SET pushed = 1, pushed_ts = ? WHERE id = ?",
                (int(time.time()), news_id),
            )
            conn.commit()
        finally:
            conn.close()


def add_push_log(news_id: Optional[str], title: str, status: str, message: str) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO push_log (news_id, title, status, message, created_ts) VALUES (?, ?, ?, ?, ?)",
                (news_id, title, status, message, int(time.time())),
            )
            # Keep last 200 push logs
            conn.execute(
                "DELETE FROM push_log WHERE id NOT IN (SELECT id FROM push_log ORDER BY created_ts DESC LIMIT 200)"
            )
            conn.commit()
        finally:
            conn.close()


def query_news(
    market: str = "ALL",
    importance: str = "ALL",
    sentiment: str = "ALL",
    keyword: str = "",
    only_matched: bool = False,
    limit: int = 120,
) -> List[Dict[str, Any]]:
    clauses = []
    params: List[Any] = []
    if market and market != "ALL":
        clauses.append("market = ?")
        params.append(market)
    if importance and importance != "ALL":
        if importance == "HIGH_MED":
            clauses.append("importance IN ('high', 'medium')")
        else:
            clauses.append("importance = ?")
            params.append(importance)
    if sentiment and sentiment != "ALL":
        clauses.append("sentiment = ?")
        params.append(sentiment)
    if only_matched:
        clauses.append("matched_keywords != ''")
    if keyword:
        clauses.append("(title LIKE ? OR content LIKE ? OR source_name LIKE ?)")
        like = f"%{keyword}%"
        params.extend([like, like, like])

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = f"SELECT * FROM news {where_sql} ORDER BY published_ts DESC, fetched_ts DESC LIMIT ?"
    params.append(int(limit))

    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["matched_keywords"] = [x for x in d["matched_keywords"].split(",") if x]
                result.append(d)
            return result
        finally:
            conn.close()


def get_news_by_id(news_id: str) -> Optional[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["matched_keywords"] = [x for x in d["matched_keywords"].split(",") if x]
            return d
        finally:
            conn.close()


def get_push_logs(limit: int = 30) -> List[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT * FROM push_log ORDER BY created_ts DESC LIMIT ?", (int(limit),)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def get_stats() -> Dict[str, Any]:
    now_ts = int(time.time())
    day_ago = now_ts - 86400
    with _DB_LOCK:
        conn = _connect()
        try:
            total = conn.execute("SELECT COUNT(*) FROM news").fetchone()[0]
            today_high = conn.execute(
                "SELECT COUNT(*) FROM news WHERE importance = 'high' AND published_ts >= ?",
                (day_ago,),
            ).fetchone()[0]
            pushed_today = conn.execute(
                "SELECT COUNT(*) FROM push_log WHERE status = 'ok' AND created_ts >= ?",
                (day_ago,),
            ).fetchone()[0]
            return {
                "total": total,
                "today_high": today_high,
                "pushed_today": pushed_today,
            }
        finally:
            conn.close()


def prune_old_news(keep_days: int = 7) -> None:
    cutoff = int(time.time()) - keep_days * 86400
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute("DELETE FROM news WHERE fetched_ts < ?", (cutoff,))
            conn.commit()
        finally:
            conn.close()
