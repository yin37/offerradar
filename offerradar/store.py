"""本地 SQLite 存储：岗位、匹配结果、投递记录。"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  company TEXT, title TEXT, url TEXT, source_id TEXT,
  recruit_type TEXT, category TEXT, subcategory TEXT,
  cities TEXT, degree_min TEXT, grad_year TEXT,
  apply_end TEXT, publish_at TEXT, first_seen TEXT, last_seen TEXT,
  days_to_deadline INTEGER, deadline_state TEXT,
  score INTEGER, reasons TEXT, gaps TEXT, skills_hit TEXT, raw TEXT, scanned_at TEXT
);
CREATE TABLE IF NOT EXISTS applications (
  job_id TEXT PRIMARY KEY,
  status TEXT,
  channel TEXT,
  applied_at TEXT,
  error TEXT,
  note TEXT
);
"""


STATUS_LABEL = {
    "opened": "已打开（待人工提交）",
    "sent": "已发送",
    "submitted": "已提交",
    "written_test": "笔试",
    "interview": "面试",
    "offer": "Offer",
    "rejected": "未通过",
    "withdrawn": "已撤回",
    "error": "出错",
    "skipped": "已跳过",
    "dry-run": "预演",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "skills_hit" not in cols:
            self.conn.execute("ALTER TABLE jobs ADD COLUMN skills_hit TEXT")

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def upsert_jobs(self, rows: Iterable[Dict[str, Any]]) -> int:
        now = _now()
        n = 0
        with self._lock:
            for j in rows:
                self.conn.execute(
                    """
                    INSERT INTO jobs (id, company, title, url, source_id, recruit_type, category, subcategory,
                      cities, degree_min, grad_year, apply_end, publish_at, first_seen, last_seen,
                      days_to_deadline, deadline_state, score, reasons, gaps, skills_hit, raw, scanned_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET
                      company=excluded.company, title=excluded.title, url=excluded.url, source_id=excluded.source_id,
                      recruit_type=excluded.recruit_type, category=excluded.category, subcategory=excluded.subcategory,
                      cities=excluded.cities, degree_min=excluded.degree_min, grad_year=excluded.grad_year,
                      apply_end=excluded.apply_end, publish_at=excluded.publish_at, first_seen=excluded.first_seen,
                      last_seen=excluded.last_seen, days_to_deadline=excluded.days_to_deadline,
                      deadline_state=excluded.deadline_state, score=excluded.score, reasons=excluded.reasons,
                      gaps=excluded.gaps, skills_hit=excluded.skills_hit, raw=excluded.raw, scanned_at=excluded.scanned_at
                    """,
                    (
                        j.get("id"), j.get("company"), j.get("title"), j.get("url"), j.get("source_id"),
                        j.get("recruit_type"), j.get("category"), j.get("subcategory"),
                        json.dumps(j.get("cities") or [], ensure_ascii=False), j.get("degree_min"),
                        None if j.get("grad_year") is None else str(j.get("grad_year")),
                        j.get("apply_end"), j.get("publish_at"), j.get("first_seen"), j.get("last_seen"),
                        j.get("days_to_deadline"), j.get("deadline_state"),
                        j.get("score"), json.dumps(j.get("reasons") or [], ensure_ascii=False),
                        json.dumps(j.get("gaps") or [], ensure_ascii=False),
                        json.dumps(j.get("skills_hit") or [], ensure_ascii=False),
                        json.dumps(j.get("raw") or {}, ensure_ascii=False), now,
                    ),
                )
                n += 1
            self.conn.commit()
        return n

    def _row_to_job(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["cities"] = json.loads(d.get("cities") or "[]")
        d["reasons"] = json.loads(d.get("reasons") or "[]")
        d["gaps"] = json.loads(d.get("gaps") or "[]")
        d["skills_hit"] = json.loads(d.get("skills_hit") or "[]")
        d["raw"] = json.loads(d.get("raw") or "{}")
        return d

    def list_jobs(
        self,
        min_score: int = 0,
        days: Optional[int] = None,
        include_expired: bool = False,
        city: Optional[str] = None,
        skill: Optional[str] = None,
        rtype: Optional[str] = None,
        keyword: Optional[str] = None,
        company: Optional[str] = None,
        exclude_company: Optional[str] = None,
        require_skill: bool = False,
        grad_year_known: bool = False,
        deadline_known: bool = False,
        major: Optional[str] = None,
        major_core: bool = False,
    ) -> List[Dict[str, Any]]:
        from .majors import major_keywords

        major_kw = [k.lower() for k in major_keywords(major, core_only=major_core)] if major else []
        with self._lock:
            rows = self.conn.execute("SELECT * FROM jobs ORDER BY score DESC, apply_end ASC").fetchall()
        out = []
        for r in rows:
            j = self._row_to_job(r)
            if j.get("score") is not None and j["score"] < min_score:
                continue
            days_left = j.get("days_to_deadline")
            if not include_expired and days_left is not None and days_left < 0:
                continue
            if days is not None and (days_left is None or days_left > days):
                continue
            if city and city not in (j.get("cities") or []):
                continue
            if skill and skill not in (j.get("skills_hit") or []):
                continue
            if rtype and j.get("recruit_type") != rtype:
                continue
            if keyword and keyword.lower() not in (j.get("title") or "").lower():
                continue
            if company and company not in (j.get("company") or ""):
                continue
            if exclude_company and exclude_company in (j.get("company") or ""):
                continue
            if require_skill and not (j.get("skills_hit") or []):
                continue
            if grad_year_known and not j.get("grad_year"):
                continue
            if deadline_known and not j.get("apply_end"):
                continue
            if major_kw:
                blob = " ".join(
                    filter(None, [j.get("title"), j.get("category"), j.get("subcategory"), j.get("company")])
                ).lower()
                if not any(k in blob for k in major_kw):
                    continue
            out.append(j)
        return out

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def is_applied(self, job_id: str) -> bool:
        with self._lock:
            row = self.conn.execute("SELECT status FROM applications WHERE job_id = ?", (job_id,)).fetchone()
        return bool(row and row["status"] not in ("error", "skipped", "dry-run"))

    def record_application(self, job_id: str, status: str, channel: str, note: str = "", error: str = "") -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO applications (job_id, status, channel, applied_at, error, note)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(job_id) DO UPDATE SET status=excluded.status, channel=excluded.channel,
                     applied_at=excluded.applied_at, error=excluded.error, note=excluded.note""",
                (job_id, status, channel, _now(), error, note),
            )
            self.conn.commit()

    def applications(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM applications ORDER BY applied_at DESC").fetchall()
        return [dict(r) for r in rows]

    def applications_with_jobs(self) -> List[Dict[str, Any]]:
        """投递记录 + 岗位信息（公司/岗位/链接/分数），岗位快照被清掉时也保留记录本身。"""
        with self._lock:
            rows = self.conn.execute(
                """SELECT a.job_id, a.status, a.channel, a.applied_at, a.error, a.note,
                          j.company, j.title, j.url, j.score, j.cities, j.apply_end
                   FROM applications a LEFT JOIN jobs j ON j.id = a.job_id
                   ORDER BY a.applied_at DESC"""
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["cities"] = json.loads(d.get("cities") or "[]")
            out.append(d)
        return out

    def set_application_status(self, job_id: str, status: str, note: Optional[str] = None) -> None:
        """手动更新投递状态。没有记录时新建（渠道记为 manual）。"""
        with self._lock:
            self.conn.execute(
                """INSERT INTO applications (job_id, status, channel, applied_at, error, note)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(job_id) DO UPDATE SET status=excluded.status,
                     note=COALESCE(excluded.note, applications.note)""",
                (job_id, status, "manual", _now(), "", note),
            )
            self.conn.commit()
