"""画像匹配：给出分数、匹配理由和待核实项。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

CST = timezone(timedelta(hours=8))
DEGREE_RANK = {"大专": 1, "本科": 2, "硕士": 3, "博士": 4}
TYPE_LABEL = {"intern": "实习", "campus": "校招", "social": "社招"}


def _norm(s: Any) -> str:
    return str(s or "").lower()


def today_cst() -> date:
    return datetime.now(CST).date()


def stage_for(grad_year: Any, today: date | None = None) -> str:
    """按毕业届次给出当前求职阶段（粗略时间线，仅供参考）。"""
    today = today or today_cst()
    try:
        gy = int(str(grad_year)[:4])
    except (TypeError, ValueError):
        return ""
    if today < date(gy - 1, 3, 1):
        return "准备期：可投日常实习"
    if today < date(gy - 1, 7, 1):
        return "暑期实习期：春招投暑期实习"
    if today < date(gy, 1, 1):
        return "秋招期：提前批 / 正式批"
    return "春招 / 补录期"


def score_job(job: Dict[str, Any], profile: Dict[str, Any], today: date | None = None) -> Dict[str, Any]:
    today = today or today_cst()
    reasons: List[str] = []
    gaps: List[str] = []
    score = 0

    title = job.get("title") or ""
    cat = " ".join(filter(None, [job.get("category"), job.get("subcategory")]))
    cities = job.get("cities") or []

    # 城市
    pcities = set(profile.get("cities") or [])
    if cities:
        hit = sorted(pcities & set(cities))
        if hit:
            score += 25
            reasons.append("城市命中：" + "、".join(hit))
        else:
            gaps.append("城市不在偏好：" + "、".join(cities))
            score -= 10
    else:
        gaps.append("城市未标注")

    # 类型
    rtype = job.get("recruit_type")
    if rtype in (profile.get("types") or []):
        score += 5
        reasons.append("类型符合：" + TYPE_LABEL.get(rtype, str(rtype)))

    # 学历
    dmin, pdeg = job.get("degree_min"), profile.get("degree")
    if dmin and pdeg:
        if DEGREE_RANK.get(dmin, 0) <= DEGREE_RANK.get(pdeg, 0):
            score += 5
            reasons.append(f"学历符合：{dmin} ≤ {pdeg}")
        else:
            gaps.append(f"学历要求 {dmin}，高于你的 {pdeg}")
            score -= 15

    # 届次
    gy, pgy = job.get("grad_year"), profile.get("grad_year")
    if gy:
        if str(gy) == str(pgy):
            score += 5
            reasons.append(f"届次命中：{gy} 届")
        else:
            gaps.append(f"届次要求 {gy}，与你的 {pgy} 不符")
            score -= 15
    else:
        gaps.append("届次未标注，需看原文")

    # 技能：标题 / 职类 / 公司名 + JD 正文（JD 原文库可用时，JD 命中权重低一些）
    jd = job.get("jd_text") or ""
    blob = _norm(" ".join([title, cat, job.get("company") or ""]))
    hits = [s for s in (profile.get("skills") or []) if _norm(s) in blob]
    jd_blob = _norm(jd)
    jd_hits = [s for s in (profile.get("skills") or []) if s not in hits and jd_blob and _norm(s) in jd_blob]
    if hits:
        score += min(50, 25 * len(hits))
        reasons.append("技能命中：" + "、".join(hits))
    if jd_hits:
        score += min(10, 5 * len(jd_hits))
        reasons.append("JD 提到：" + "、".join(jd_hits))
    if not hits and not jd_hits:
        score -= 20
        gaps.append("标题/职类未命中技能词，需看 JD 原文" if not jd_blob else "标题/职类/JD 均未命中技能词")
    hits = hits + jd_hits

    # 排除词
    for w in profile.get("avoid_keywords") or []:
        if _norm(w) in _norm(title):
            score -= 40
            gaps.append("命中排除词：" + w)

    # 截止日
    end = job.get("apply_end")
    if end:
        try:
            d = date.fromisoformat(str(end)[:10])
            days = (d - today).days
            if days < 0:
                gaps.append(f"已截止（{end}）")
                score -= 30
            elif days <= 3:
                score += 10
                reasons.append(f"截止很近：{days} 天后（{end}）")
            elif days <= 7:
                score += 5
                reasons.append(f"截止：{days} 天后（{end}）")
            else:
                score += 2
                reasons.append(f"截止：{end}")
        except ValueError:
            gaps.append("截止日无法解析：" + str(end))
    else:
        gaps.append("截止日未标注")

    # 新鲜度
    fs = job.get("first_seen") or ""
    if fs:
        try:
            dt = datetime.fromisoformat(str(fs).replace("Z", "+00:00"))
            if abs((datetime.now(timezone.utc) - dt).total_seconds()) < 48 * 3600:
                score += 3
                reasons.append("最近 48 小时内新收录")
        except ValueError:
            pass

    return {"score": max(0, min(100, score)), "reasons": reasons, "gaps": gaps, "skills_hit": hits}


def rank(jobs: List[Dict[str, Any]], profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for j in jobs:
        res = score_job(j, profile)
        item = dict(j)
        item["score"] = res["score"]
        item["reasons"] = res["reasons"]
        item["gaps"] = res["gaps"]
        item["skills_hit"] = res["skills_hit"]
        out.append(item)
    out.sort(key=lambda x: (-x["score"], x.get("apply_end") or "9999-99-99"))
    return out
