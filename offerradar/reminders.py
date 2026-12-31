"""截止提醒：汇总、ICS 导出、邮件发送。"""
from __future__ import annotations

import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List


def upcoming(jobs: List[Dict[str, Any]], days: int = 14) -> List[Dict[str, Any]]:
    out = []
    for j in jobs:
        d = j.get("days_to_deadline")
        if d is not None and 0 <= d <= days:
            out.append(j)
    out.sort(key=lambda x: (x.get("days_to_deadline"), x.get("apply_end") or ""))
    return out


def _esc(text: str) -> str:
    return str(text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def to_ics(jobs: List[Dict[str, Any]]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//offerradar//CN", "CALSCALE:GREGORIAN"]
    for j in jobs:
        end = j.get("apply_end")
        if not end:
            continue
        try:
            d = str(end)[:10].replace("-", "")
        except Exception:
            continue
        uid = f"{j.get('id', '')}@offerradar"
        summary = _esc(f"投递截止：{j.get('company', '')} {j.get('title', '')}")
        desc = _esc(f"链接：{j.get('url', '')}")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d}",
            f"DTEND;VALUE=DATE:{d}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{desc}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "DESCRIPTION:截止提醒",
            "TRIGGER:-P1D",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\n".join(lines) + "\n"


def send_email(smtp: Dict[str, Any], to_addr: str, subject: str, body: str, attachments: List[str] | None = None) -> None:
    if not smtp.get("host") or not smtp.get("user"):
        raise RuntimeError("SMTP 未配置：请在 config.json 的 smtp 段填写 host/user/password/from")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp.get("from") or smtp.get("user")
    msg["To"] = to_addr
    msg.set_content(body)
    for path in attachments or []:
        p = Path(path)
        if p.exists():
            msg.add_attachment(p.read_bytes(), maintype="application", subtype="octet-stream", filename=p.name)
    host = smtp["host"]
    port = int(smtp.get("port", 587))
    with smtplib.SMTP(host, port, timeout=30) as s:
        if smtp.get("use_tls", True):
            s.starttls()
        if smtp.get("password"):
            s.login(smtp["user"], smtp["password"])
        s.send_message(msg)
