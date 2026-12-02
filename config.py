import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG = {
    "bark_url": "",
    "bark_enabled": False,
    "bark_group": "股市快讯",
    "bark_sound": "bell",
    "push_min_importance": "high",  # "high" | "medium" | "all"
    "push_markets": ["CN", "HK", "US", "GLOBAL"],
    "push_keywords": [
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
    ],
    "refresh_interval_sec": 60,
    "quiet_hours_enabled": False,
    "quiet_start": "23:30",
    "quiet_end": "07:30",
    "sources_enabled": {
        "cls": True,
        "wscn": True,
        "eastmoney": True,
        "sina": True,
        "cnbc": True,
        "yahoo": True,
    },
    "port": 8765,
}


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k, v in saved.items():
                    if k == "sources_enabled" and isinstance(v, dict):
                        cfg["sources_enabled"].update(v)
                    else:
                        cfg[k] = v
        except Exception:
            pass
    return cfg


def save_config(new_cfg: dict) -> dict:
    cfg = load_config()
    for k, v in new_cfg.items():
        if k == "sources_enabled" and isinstance(v, dict):
            cfg["sources_enabled"].update(v)
        elif k in DEFAULT_CONFIG:
            cfg[k] = v
    # Sanitize refresh interval
    try:
        interval = int(cfg.get("refresh_interval_sec", 60))
        cfg["refresh_interval_sec"] = max(20, min(interval, 3600))
    except Exception:
        cfg["refresh_interval_sec"] = 60
    # Sanitize keywords
    kws = cfg.get("push_keywords", [])
    if isinstance(kws, str):
        kws = [x.strip() for x in kws.replace("，", ",").replace("\n", ",").split(",") if x.strip()]
    elif isinstance(kws, list):
        kws = [str(x).strip() for x in kws if str(x).strip()]
    cfg["push_keywords"] = kws

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg
