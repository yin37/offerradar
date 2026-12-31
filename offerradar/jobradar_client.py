"""调用现有开源产品 jobradar（jobsearchradar）的本地 CLI，拿到结构化岗位数据。"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List


class JobRadarError(RuntimeError):
    pass


def _default_exe() -> str:
    """找到 jobradar CLI：PATH 里优先，其次找 offerradar 同目录（同一个 venv 的 Scripts）。"""
    found = shutil.which("jobradar")
    if found:
        return found
    exe_dir = Path(sys.executable).resolve().parent
    for name in ("jobradar.exe", "jobradar"):
        cand = exe_dir / name
        if cand.is_file():
            return str(cand)
    return "jobradar"


APPEND_FLAGS = {
    "title_any", "exclude_city", "exclude_company", "exclude_category",
    "exclude_keyword", "within_id", "focus", "exclude_id",
}


def _to_args(kw: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for key, value in kw.items():
        if value is None or value is False:
            continue
        flag = "--" + key.replace("_", "-")
        if value is True:
            out.append(flag)
        elif isinstance(value, (list, tuple)):
            if key in APPEND_FLAGS:
                for v in value:
                    out.extend([flag, str(v)])
            else:
                out.append(flag)
                out.extend(str(v) for v in value)
        else:
            out.extend([flag, str(value)])
    return out


class JobRadar:
    def __init__(self, exe: str = "jobradar", data_home: str = "") -> None:
        self.exe = _default_exe() if exe in ("", "jobradar") else exe
        self.data_home = data_home

    def _run(self, args: Iterable[str], timeout: int = 300) -> Dict[str, Any]:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        if self.data_home:
            env["JOBRADAR_HOME"] = self.data_home
        try:
            proc = subprocess.run(
                [self.exe, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise JobRadarError(
                f"找不到 jobradar 可执行文件：{self.exe}。先安装 jobsearchradar，或在 config.json 里填 jobradar_exe 的绝对路径。"
            ) from exc
        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout or "").strip()
            raise JobRadarError(f"jobradar 执行失败（exit {proc.returncode}）：{msg[:800]}")
        text = proc.stdout.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise JobRadarError(f"jobradar 输出不是 JSON：{text[:300]}") from exc

    def search(self, **kw: Any) -> Dict[str, Any]:
        kw.setdefault("format", "json")
        return self._run(["search", *_to_args(kw)])

    def show(self, job_ids: Iterable[str]) -> Dict[str, Any]:
        return self._run(["show", *list(job_ids)])

    def calendar(self, **kw: Any) -> Dict[str, Any]:
        kw.setdefault("format", "json")
        return self._run(["calendar", *_to_args(kw)])

    def doctor(self) -> Dict[str, Any]:
        return self._run(["doctor", "--quick"])

    def text_db(self) -> str:
        """返回本地 JD 原文库路径；未下载时返回空字符串。"""
        home = self.data_home
        if not home:
            return ""
        root = Path(home)
        if not root.is_dir():
            return ""
        try:
            info = json.loads((root / ".active.json").read_text(encoding="utf-8"))
            cand = root / str(info.get("directory") or "") / "jd_text.db"
            if cand.is_file():
                return str(cand)
        except (OSError, ValueError):
            pass
        cands = sorted(root.glob("snapshots/*/jd_text.db"))
        return str(cands[-1]) if cands else ""

    def jd_texts(self, ids: Iterable[str], max_chars: int = 8000) -> Dict[str, str]:
        """按岗位 ID 从本地 JD 原文库取正文；没有原文库或读取失败时返回空字典。"""
        ids = [str(i) for i in ids if i]
        if not ids:
            return {}
        db = self.text_db()
        if not db:
            return {}
        out: Dict[str, str] = {}
        try:
            conn = sqlite3.connect(db)
            conn.row_factory = sqlite3.Row
            try:
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    marks = ",".join("?" * len(chunk))
                    rows = conn.execute(
                        f"SELECT job_id, description, requirements FROM job_text WHERE job_id IN ({marks})",
                        chunk,
                    ).fetchall()
                    for r in rows:
                        text = " ".join(filter(None, [r["description"], r["requirements"]]))
                        if text:
                            out[r["job_id"]] = text[:max_chars]
            finally:
                conn.close()
        except sqlite3.Error:
            return out
        return out
