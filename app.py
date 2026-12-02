import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from bark import push_news_item, send_test_push, should_auto_push
from config import BASE_DIR, load_config, save_config
from sources import fetch_all_sources
from storage import (
    get_news_by_id,
    get_push_logs,
    get_stats,
    init_db,
    insert_news_items,
    prune_old_news,
    query_news,
)

WEB_DIR = BASE_DIR / "web"

STATE_LOCK = threading.Lock()
APP_STATE: Dict[str, Any] = {
    "last_fetch_ts": 0,
    "next_fetch_ts": 0,
    "is_fetching": False,
    "last_new_count": 0,
    "source_health": {},
    "bootstrapped": False,
}


def run_fetch_cycle(allow_push: bool = True) -> Dict[str, Any]:
    with STATE_LOCK:
        if APP_STATE["is_fetching"]:
            return {"skipped": True}
        APP_STATE["is_fetching"] = True

    try:
        cfg = load_config()
        items, health = fetch_all_sources(
            cfg.get("sources_enabled", {}),
            cfg.get("push_keywords", []),
        )
        # Sort oldest -> newest when inserting so pushes preserve chronological order
        items.sort(key=lambda x: x.get("published_ts", 0))
        newly_inserted = insert_news_items(items)

        pushed_count = 0
        # Avoid flooding Bark with 100 historical articles on the very first run!
        with STATE_LOCK:
            is_first_run = not APP_STATE["bootstrapped"]
            APP_STATE["bootstrapped"] = True

        if allow_push and not is_first_run and newly_inserted:
            # Push at most 5 items per cycle to prevent notification storms
            candidates = [it for it in newly_inserted if should_auto_push(it, cfg)]
            for it in candidates[-5:]:
                ok, _ = push_news_item(it, cfg)
                if ok:
                    pushed_count += 1
                    time.sleep(0.35)

        now_ts = int(time.time())
        interval = int(cfg.get("refresh_interval_sec", 60))
        with STATE_LOCK:
            APP_STATE["last_fetch_ts"] = now_ts
            APP_STATE["next_fetch_ts"] = now_ts + interval
            APP_STATE["last_new_count"] = len(newly_inserted)
            APP_STATE["source_health"] = health

        return {
            "fetched": len(items),
            "new_count": len(newly_inserted),
            "pushed_count": pushed_count,
            "health": health,
        }
    finally:
        with STATE_LOCK:
            APP_STATE["is_fetching"] = False


def background_scheduler() -> None:
    # First fetch without auto-pushing old backlog
    run_fetch_cycle(allow_push=False)
    prune_old_news(keep_days=7)

    while True:
        cfg = load_config()
        interval = max(20, int(cfg.get("refresh_interval_sec", 60)))
        with STATE_LOCK:
            APP_STATE["next_fetch_ts"] = int(time.time()) + interval
        # Sleep in 1s slices so interval changes take effect quickly
        for _ in range(interval):
            time.sleep(1)
            with STATE_LOCK:
                if int(time.time()) >= APP_STATE["next_fetch_ts"]:
                    break
        run_fetch_cycle(allow_push=True)


class NewsHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean
        pass

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(404)
            return
        raw = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8", errors="replace"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            return

        if path == "/api/news":
            market = qs.get("market", ["ALL"])[0]
            importance = qs.get("importance", ["ALL"])[0]
            sentiment = qs.get("sentiment", ["ALL"])[0]
            keyword = qs.get("q", [""])[0].strip()
            only_matched = qs.get("matched", ["0"])[0] == "1"
            limit = int(qs.get("limit", ["120"])[0])
            items = query_news(
                market=market,
                importance=importance,
                sentiment=sentiment,
                keyword=keyword,
                only_matched=only_matched,
                limit=limit,
            )
            with STATE_LOCK:
                state_snap = dict(APP_STATE)
            self._send_json(
                {
                    "items": items,
                    "stats": get_stats(),
                    "state": state_snap,
                    "server_ts": int(time.time()),
                }
            )
            return

        if path == "/api/config":
            self._send_json(load_config())
            return

        if path == "/api/push-logs":
            self._send_json({"logs": get_push_logs(30)})
            return

        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/refresh":
            result = run_fetch_cycle(allow_push=True)
            self._send_json({"ok": True, "result": result})
            return

        if path == "/api/config":
            try:
                body = self._read_json_body()
                updated = save_config(body)
                # Update next fetch countdown right away
                with STATE_LOCK:
                    APP_STATE["next_fetch_ts"] = int(time.time()) + int(
                        updated.get("refresh_interval_sec", 60)
                    )
                self._send_json({"ok": True, "config": updated})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)
            return

        if path == "/api/test-bark":
            try:
                body = self._read_json_body()
                cfg = load_config()
                if "bark_url" in body:
                    cfg["bark_url"] = body["bark_url"]
                if "bark_sound" in body:
                    cfg["bark_sound"] = body["bark_sound"]
                if "bark_group" in body:
                    cfg["bark_group"] = body["bark_group"]
                ok, msg = send_test_push(cfg)
                self._send_json({"ok": ok, "message": msg})
            except Exception as e:
                self._send_json({"ok": False, "message": str(e)}, status=400)
            return

        if path == "/api/push-item":
            try:
                body = self._read_json_body()
                news_id = body.get("id", "")
                item = get_news_by_id(news_id)
                if not item:
                    self._send_json({"ok": False, "message": "未找到该新闻"}, status=404)
                    return
                cfg = load_config()
                ok, msg = push_news_item(item, cfg)
                self._send_json({"ok": ok, "message": msg})
            except Exception as e:
                self._send_json({"ok": False, "message": str(e)}, status=400)
            return

        self.send_error(404)


def open_app_window(url: str) -> None:
    """Open as a clean standalone desktop app window via Edge/Chrome --app mode."""
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for exe in candidates:
        if os.path.exists(exe):
            try:
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=1320,860"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception:
                pass
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="国内外股市自动化新闻窗口")
    parser.add_argument("--no-browser", action="store_true", help="仅启动后台服务，不自动打开窗口")
    parser.add_argument("--port", type=int, default=0, help="指定监听端口")
    args = parser.parse_args()

    init_db()
    cfg = load_config()
    port = args.port or int(cfg.get("port", 8765))
    url = f"http://127.0.0.1:{port}"

    t = threading.Thread(target=background_scheduler, daemon=True)
    t.start()

    server = ThreadingHTTPServer(("127.0.0.1", port), NewsHandler)
    print(f"==========================================")
    print(f"  国内外股市自动化新闻窗口 已启动")
    print(f"  访问地址: {url}")
    print(f"  按 Ctrl+C 可退出程序")
    print(f"==========================================")

    if not args.no_browser:
        threading.Timer(0.6, open_app_window, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务...")
        server.shutdown()


if __name__ == "__main__":
    main()
