"""配置与求职画像加载。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULT_PROFILE: Dict[str, Any] = {
    "name": "",
    "school": "",
    "major": "",
    "degree": "本科",
    "grad_year": 2028,
    "cities": ["广州", "深圳"],
    "types": ["intern", "campus"],
    "skills": ["Python", "GIS", "遥感", "数据分析"],
    "search_keywords": ["开发", "数据", "算法", "软件", "前端", "Python", "GIS", "遥感"],
    "avoid_keywords": ["销售", "房产", "保险"],
    "min_score": 40,
    "limit": 200,
    "remind_days": 14,
    "resume": "",
    "email": "",
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "jobradar_exe": "jobradar",
    "jobradar_home": "",
    "smtp": {
        "host": "",
        "port": 587,
        "user": "",
        "password": "",
        "from": "",
        "to": "",
        "use_tls": True,
    },
    "apply": {
        "daily_limit": 20,
        "sleep_seconds": 3,
        "adapters": {},
    },
}


def home() -> Path:
    """offerradar 的工作目录，默认 ~/.offerradar，可用 OFFERRADAR_HOME 覆盖。"""
    return Path(os.environ.get("OFFERRADAR_HOME") or (Path.home() / ".offerradar")).expanduser()


def ensure_home() -> Path:
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    return h


def _load_json(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        path.write_text(json.dumps(default, ensure_ascii=False, indent=2), encoding="utf-8")
        return json.loads(json.dumps(default))
    return json.loads(path.read_text(encoding="utf-8"))


def load_profile(h: Path | None = None) -> Dict[str, Any]:
    h = h or home()
    data = _load_json(h / "profile.json", DEFAULT_PROFILE)
    merged = json.loads(json.dumps(DEFAULT_PROFILE))
    merged.update(data)
    return merged


def load_config(h: Path | None = None) -> Dict[str, Any]:
    h = h or home()
    cfg = _load_json(h / "config.json", DEFAULT_CONFIG)
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in cfg.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    if not merged.get("jobradar_home"):
        merged["jobradar_home"] = str(h / "data")
    return merged


def save_profile(profile: Dict[str, Any], h: Path | None = None) -> None:
    h = h or home()
    (h / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
