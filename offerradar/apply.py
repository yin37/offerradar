"""批量投递队列：生成求职信、按渠道（浏览器 / 邮件 / Playwright）投递并记录状态。"""
from __future__ import annotations

import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

from .reminders import send_email

COVER_TEMPLATE = """尊敬的{company}招聘团队：

您好！我是{school}{major}专业{grad_year}届{degree}生{name}，想申请贵公司的「{title}」岗位。

我的相关背景与技能：{skills}
{extra}
附件是我的简历，期待有机会进一步沟通。感谢您的时间！

{name}
{email}
"""


def build_cover(job: Dict[str, Any], profile: Dict[str, Any]) -> str:
    skills = "、".join(profile.get("skills") or []) or "（未填写）"
    extra = ""
    if profile.get("note"):
        extra = "\n" + str(profile["note"]).strip() + "\n"
    return COVER_TEMPLATE.format(
        company=job.get("company") or "",
        school=profile.get("school") or "",
        major=profile.get("major") or "",
        grad_year=profile.get("grad_year") or "",
        degree=profile.get("degree") or "",
        name=profile.get("name") or "",
        title=job.get("title") or "",
        skills=skills,
        extra=extra,
        email=profile.get("email") or "",
    )


def _playwright_apply(job: Dict[str, Any], profile: Dict[str, Any], config: Dict[str, Any]) -> tuple[str, str]:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except Exception:
        return "skipped", "未安装 playwright（pip install playwright && playwright install chromium）"
    adapter = ((config.get("apply") or {}).get("adapters") or {}).get(job.get("source_id") or "")
    if not adapter:
        return "skipped", "该来源没有配置 playwright 适配器（config.json → apply.adapters）"
    fields = adapter.get("fields") or {}
    values = {
        "name": profile.get("name") or "",
        "email": profile.get("email") or "",
        "phone": profile.get("phone") or "",
        "school": profile.get("school") or "",
        "major": profile.get("major") or "",
        "degree": profile.get("degree") or "",
        "grad_year": str(profile.get("grad_year") or ""),
        "cover_letter": build_cover(job, profile),
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=bool(adapter.get("headless", False)))
            page = browser.new_page()
            page.goto(job.get("url") or adapter.get("url") or "", timeout=60000)
            for key, selector in fields.items():
                if key in values and values[key]:
                    page.fill(selector, values[key], timeout=15000)
            resume = profile.get("resume") or ""
            if resume and adapter.get("resume_input") and Path(resume).exists():
                page.set_input_files(adapter["resume_input"], resume)
            if adapter.get("submit") and adapter.get("auto_submit"):
                page.click(adapter["submit"], timeout=15000)
                page.wait_for_timeout(2000)
                browser.close()
                return "submitted", "已自动提交（请到原站核对状态）"
            page.wait_for_timeout(int(adapter.get("review_ms", 30000)))
            browser.close()
            return "opened", "已填表，等待人工确认提交"
    except Exception as exc:  # noqa: BLE001
        return "error", str(exc)[:300]


def apply_batch(
    jobs: List[Dict[str, Any]],
    profile: Dict[str, Any],
    config: Dict[str, Any],
    store: Any,
    channel: str = "browser",
    dry_run: bool = True,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    smtp = config.get("smtp") or {}
    sleep_s = float((config.get("apply") or {}).get("sleep_seconds", 3))
    daily_limit = int((config.get("apply") or {}).get("daily_limit", 20))
    done = 0
    for j in jobs:
        if done >= daily_limit:
            results.append({"id": j.get("id"), "status": "skipped", "note": "达到每日投递上限"})
            continue
        if store.is_applied(j.get("id") or ""):
            results.append({"id": j.get("id"), "status": "skipped", "note": "已投递过"})
            continue
        cover = build_cover(j, profile)
        if dry_run:
            results.append({"id": j.get("id"), "status": "dry-run", "note": f"将通过 {channel} 投递 {j.get('url')}"})
            continue
        status, note = "skipped", ""
        if channel == "browser":
            webbrowser.open(j.get("url") or "")
            status, note = "opened", "已在浏览器打开，请人工完成提交"
        elif channel == "email":
            to_addr = j.get("contact_email") or smtp.get("to") or ""
            if not to_addr:
                status, note = "skipped", "缺少收件邮箱（JD 未提供，且 config.smtp.to 为空）"
            else:
                try:
                    attachments = [profile["resume"]] if profile.get("resume") and Path(profile["resume"]).exists() else None
                    send_email(
                        smtp,
                        to_addr,
                        f"应聘：{j.get('company', '')} {j.get('title', '')}",
                        cover,
                        attachments=attachments,
                    )
                    status, note = "sent", f"已发送到 {to_addr}"
                except Exception as exc:  # noqa: BLE001
                    status, note = "error", str(exc)[:300]
        elif channel == "playwright":
            status, note = _playwright_apply(j, profile, config)
        else:
            status, note = "skipped", f"未知渠道 {channel}"
        store.record_application(j.get("id") or "", status, channel, note)
        results.append({"id": j.get("id"), "status": status, "note": note})
        done += 1
        if channel == "email" and sleep_s > 0:
            time.sleep(sleep_s)
    return results
