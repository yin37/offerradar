"""offerradar 命令行入口。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any, Dict, List

from . import __version__
from .apply import build_cover
from .config import ensure_home, home, load_config, load_profile
from .jobradar_client import JobRadar, JobRadarError
from .matcher import rank, stage_for
from .reminders import send_email, to_ics, upcoming
from .store import Store

CSV_COLUMNS = [
    ("score", "分数"), ("company", "公司"), ("title", "岗位"), ("cities", "城市"),
    ("recruit_type", "类型"), ("degree_min", "最低学历"), ("grad_year", "届次"),
    ("apply_end", "截止日"), ("days_to_deadline", "剩余天数"), ("skills_hit", "技能命中"),
    ("reasons", "匹配理由"), ("gaps", "待核实"), ("url", "链接"), ("id", "ID"),
]


def _cell(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "；".join(str(v) for v in value)
    return "" if value is None else str(value)


def export_csv(jobs: List[Dict[str, Any]], path: str | Path) -> Path:
    """导出岗位列表为 CSV（UTF-8 带 BOM，Excel 可直接打开）。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([label for _, label in CSV_COLUMNS])
        for j in jobs:
            w.writerow([_cell(j.get(key)) for key, _ in CSV_COLUMNS])
    return p


def _setup_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _store(h: Path) -> Store:
    return Store(h / "offerradar.db")


def _print_jobs(jobs: List[Dict[str, Any]], limit: int = 30) -> None:
    if not jobs:
        print("（没有符合条件的岗位）")
        return
    for i, j in enumerate(jobs[:limit], 1):
        dl = j.get("apply_end") or "截止未标注"
        days = j.get("days_to_deadline")
        dl_txt = f"{dl}（{days}天）" if days is not None else dl
        print(f"{i:>2}. [{j.get('score')}] {j.get('company')} · {j.get('title')}")
        print(f"    城市：{'、'.join(j.get('cities') or []) or '未标注'} | {dl_txt} | {j.get('recruit_type')} | {j.get('degree_min') or '学历未标注'}")
        print(f"    {j.get('url')}")
        if j.get("reasons"):
            print("    理由：" + "；".join(j["reasons"]))
        if j.get("gaps"):
            print("    待核实：" + "；".join(j["gaps"]))
    if len(jobs) > limit > 0:
        print(f"... 还有 {len(jobs) - limit} 条，用 --limit 查看更多")


def cmd_scan(args: argparse.Namespace) -> int:
    h = ensure_home()
    profile = load_profile(h)
    config = load_config(h)
    jr = JobRadar(config.get("jobradar_exe", "jobradar"), config.get("jobradar_home", str(h / "data")))
    store = _store(h)
    if getattr(args, "fresh", False):
        store.conn.execute("DELETE FROM jobs")
        store.conn.commit()
    raw_by_id: Dict[str, Dict[str, Any]] = {}
    types = profile.get("types") or ["intern"]
    for t in types:
        params: Dict[str, Any] = {
            "cities": profile.get("cities") or None,
            "type": t,
            "degree": profile.get("degree") or None,
            "limit": int(args.limit or profile.get("limit", 200)),
        }
        if profile.get("grad_year"):
            params["grad_year"] = profile["grad_year"]
            params["include_unknown_grad_year"] = True
        if profile.get("exclude_cities"):
            params["exclude_city"] = profile["exclude_cities"]
        try:
            data = jr.search(**params)
        except JobRadarError as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 1
        for j in data.get("results", []):
            raw_by_id[j["id"]] = j

    # 再用技能关键词 + 专业核心词做标题检索，补足“通用池”里漏掉的相关岗位
    from .majors import major_keywords

    keyword_lists: List[List[str]] = []
    sk = [k for k in (profile.get("search_keywords") or []) if k]
    if sk:
        keyword_lists.append(sk[:16])
    if profile.get("major"):
        mk = [k for k in major_keywords(profile["major"], core_only=True) if k][:16]
        if mk and mk != sk[:16]:
            keyword_lists.append(mk)
    for kwlist in keyword_lists:
        for t in types:
            kparams: Dict[str, Any] = {
                "cities": profile.get("cities") or None,
                "type": t,
                "degree": profile.get("degree") or None,
                "title_any": kwlist,
                "limit": int(args.limit or profile.get("limit", 200)),
            }
            if profile.get("grad_year"):
                kparams["grad_year"] = profile["grad_year"]
                kparams["include_unknown_grad_year"] = True
            try:
                kdata = jr.search(**kparams)
            except JobRadarError as exc:
                print(f"[warn] 关键词检索失败（{t}）：{exc}", file=sys.stderr)
                continue
            for j in kdata.get("results", []):
                raw_by_id[j["id"]] = j

    # JD 原文库可用时，把正文附到岗位上一并做技能匹配（JD 命中权重低于标题命中）
    jd_map: Dict[str, str] = {}
    try:
        jd_map = jr.jd_texts(raw_by_id.keys())
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] 读取 JD 原文库失败：{exc}", file=sys.stderr)
    for jid, text in jd_map.items():
        if jid in raw_by_id:
            raw_by_id[jid]["jd_text"] = text

    ranked = rank(list(raw_by_id.values()), profile)
    for j in ranked:
        j["raw"] = {k: v for k, v in raw_by_id[j["id"]].items() if k != "jd_text"}
    n = store.upsert_jobs(ranked)
    print(f"扫描完成：{n} 条岗位，JD 原文 {len(jd_map)} 条，来源 jobradar（数据时间 {data.get('data_as_of') if 'data' in locals() else '未知'}）")
    _print_jobs(ranked, limit=int(args.show if args.show is not None else 15))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    jobs = store.list_jobs(
        min_score=int(args.min_score),
        days=args.days,
        include_expired=args.include_expired,
        city=args.city,
        skill=args.skill,
        rtype=args.type,
        keyword=args.keyword,
        company=args.company,
        exclude_company=args.exclude_company,
        require_skill=args.require_skill,
        grad_year_known=args.grad_year_known,
        deadline_known=args.deadline_known,
        major=args.major,
        major_core=args.major_core,
    )
    if args.json:
        print(json.dumps(jobs, ensure_ascii=False, indent=2))
    if getattr(args, "csv", None):
        p = export_csv(jobs, args.csv)
        print(f"已导出 {len(jobs)} 条到 {p}", file=sys.stderr if args.json else sys.stdout)
    if not args.json and not getattr(args, "csv", None):
        _print_jobs(jobs, limit=int(args.limit))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    job = store.get_job(args.id)
    if not job:
        print(f"找不到岗位：{args.id}", file=sys.stderr)
        return 1
    profile = load_profile(h)
    print(json.dumps(job, ensure_ascii=False, indent=2))
    print("\n--- 求职信草稿 ---")
    print(build_cover(job, profile))
    return 0


def cmd_remind(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    profile = load_profile(h)
    config = load_config(h)
    days = int(args.days or profile.get("remind_days", 14))
    min_score = int(args.min_score if args.min_score is not None else profile.get("min_score", 40))
    jobs = store.list_jobs(min_score=min_score, days=days)
    ups = upcoming(jobs, days)
    print(f"未来 {days} 天内截止（匹配分 ≥ {min_score}）：{len(ups)} 条")
    for j in ups:
        print(f"- {j.get('apply_end')}（{j.get('days_to_deadline')} 天）{j.get('company')} · {j.get('title')}  {j.get('url')}")
    if args.ics:
        Path(args.ics).write_text(to_ics(ups), encoding="utf-8")
        print(f"已导出日历：{args.ics}")
    if args.email:
        smtp = config.get("smtp") or {}
        to_addr = args.to or smtp.get("to") or ""
        if not to_addr:
            print("缺少收件邮箱：--to 或 config.smtp.to", file=sys.stderr)
            return 1
        body = "\n".join(
            f"{j.get('apply_end')} {j.get('company')} {j.get('title')} {j.get('url')}" for j in ups
        ) or "未来没有临近截止的岗位。"
        send_email(smtp, to_addr, f"offerradar 截止提醒（{days} 天）", body)
        print(f"已发送提醒邮件到 {to_addr}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    profile = load_profile(h)
    config = load_config(h)
    jobs: List[Dict[str, Any]] = []
    if args.ids:
        for i in args.ids.split(","):
            j = store.get_job(i.strip())
            if j:
                jobs.append(j)
    elif args.top:
        jobs = store.list_jobs(
            min_score=int(args.min_score),
            city=args.city,
            skill=args.skill,
            rtype=args.type,
            keyword=args.keyword,
            company=args.company,
            exclude_company=args.exclude_company,
            require_skill=args.require_skill,
            grad_year_known=args.grad_year_known,
            deadline_known=args.deadline_known,
            major=args.major,
            major_core=args.major_core,
        )[: int(args.top)]
    else:
        print("请给 --ids 或 --top N", file=sys.stderr)
        return 2
    dry_run = not args.yes
    from .apply import apply_batch

    results = apply_batch(jobs, profile, config, store, channel=args.channel, dry_run=dry_run)
    for r in results:
        print(f"{r.get('status'):>8}  {r.get('id')}  {r.get('note')}")
    print(f"\n共 {len(results)} 条，{'预演（未实际投递）' if dry_run else '已执行'}；渠道：{args.channel}")
    return 0


def cmd_apps(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    apps = store.applications_with_jobs()
    if args.json:
        print(json.dumps(apps, ensure_ascii=False, indent=2))
        return 0
    if not apps:
        print("（还没有投递记录）")
        return 0
    from .store import STATUS_LABEL

    for i, a in enumerate(apps, 1):
        label = STATUS_LABEL.get(a.get("status") or "", a.get("status"))
        print(f"{i:>2}. [{label}] {a.get('company') or '（岗位快照已清）'} · {a.get('title') or a.get('job_id')}")
        print(f"    渠道：{a.get('channel')} | 时间：{a.get('applied_at')}")
        if a.get("url"):
            print(f"    {a.get('url')}")
        if a.get("note"):
            print("    备注：" + str(a.get("note")))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    h = ensure_home()
    store = _store(h)
    from .store import STATUS_LABEL

    if args.status not in STATUS_LABEL:
        print("状态只能是：" + " / ".join(STATUS_LABEL), file=sys.stderr)
        return 2
    store.set_application_status(args.id, args.status, args.note)
    print(f"{args.id} → {STATUS_LABEL[args.status]}")
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    h = ensure_home()
    profile = load_profile(h)
    config = load_config(h)
    store = _store(h)
    from .web import serve

    def _scan() -> Dict[str, Any]:
        ns = argparse.Namespace(limit=None, show=0)
        return {"ok": cmd_scan(ns) == 0}

    if getattr(args, "open", False):
        url = f"http://{args.host}:{args.port}/"
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    serve(store, config, profile, scan_fn=_scan, host=args.host, port=args.port)
    return 0


def cmd_majors(args: argparse.Namespace) -> int:
    from .majors import list_majors

    for m in list_majors():
        print(m)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    h = ensure_home()
    load_profile(h)
    load_config(h)
    print(f"offerradar 工作目录：{h}")
    print(f"  画像：{h / 'profile.json'}")
    print(f"  配置：{h / 'config.json'}")
    print("请先编辑 profile.json（姓名/学校/专业/城市/技能），再运行 offerradar scan。")
    return 0


def _add_filter_args(s: argparse.ArgumentParser) -> None:
    s.add_argument("--city", default=None, help="只看包含该城市的岗位")
    s.add_argument("--skill", default=None, help="只看命中该技能词的岗位（如 Python / 数据分析）")
    s.add_argument("--type", choices=["intern", "campus", "social"], default=None, help="intern 实习 / campus 校招 / social 社招")
    s.add_argument("--keyword", default=None, help="标题包含该关键词")
    s.add_argument("--company", default=None, help="公司名包含")
    s.add_argument("--exclude-company", default=None, help="排除公司名包含")
    s.add_argument("--require-skill", action="store_true", help="只看至少命中一个技能词的岗位")
    s.add_argument("--grad-year-known", action="store_true", help="只看明确写了届次的岗位")
    s.add_argument("--deadline-known", action="store_true", help="只看明确写了截止日的岗位")
    s.add_argument("--major", default=None, help="按专业筛选（如 地理信息科学 / 计算机科学与技术）")
    s.add_argument("--major-core", action="store_true", help="专业筛选只看核心词（默认含相关方向）")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="offerradar", description="AI 实习/校招雷达：画像匹配 + 截止提醒 + 批量投递队列")
    p.add_argument("--version", action="version", version=f"offerradar {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="初始化画像与配置").set_defaults(func=cmd_init)
    sub.add_parser("majors", help="列出内置专业").set_defaults(func=cmd_majors)

    s = sub.add_parser("scan", help="调用 jobradar 搜索并按画像打分")
    s.add_argument("--limit", type=int, default=None, help="每个类型拉取的条数（默认画像 limit）")
    s.add_argument("--show", type=int, default=15, help="打印前 N 条")
    s.add_argument("--fresh", action="store_true", help="先清空旧岗位快照再写入（保留投递记录）")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("list", help="列出已扫描的岗位")
    s.add_argument("--min-score", type=int, default=0)
    s.add_argument("--days", type=int, default=None)
    s.add_argument("--include-expired", action="store_true")
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--json", action="store_true")
    s.add_argument("--csv", nargs="?", const="jobs.csv", default=None, help="导出 CSV（可指定路径，默认 jobs.csv）")
    _add_filter_args(s)
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("show", help="查看岗位详情与求职信草稿")
    s.add_argument("id")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("remind", help="截止提醒，可导出 ICS / 发邮件")
    s.add_argument("--days", type=int, default=None)
    s.add_argument("--min-score", type=int, default=None)
    s.add_argument("--ics", default="")
    s.add_argument("--email", action="store_true")
    s.add_argument("--to", default="")
    s.set_defaults(func=cmd_remind)

    s = sub.add_parser("apply", help="批量投递（默认预演）")
    s.add_argument("--ids", default="", help="逗号分隔的岗位 ID")
    s.add_argument("--top", type=int, default=0, help="按分数取前 N 条")
    s.add_argument("--min-score", type=int, default=0)
    s.add_argument("--channel", choices=["browser", "email", "playwright"], default="browser")
    s.add_argument("--yes", action="store_true", help="真正执行（默认只预演）")
    _add_filter_args(s)
    s.set_defaults(func=cmd_apply)

    s = sub.add_parser("apps", help="查看投递记录")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_apps)

    s = sub.add_parser("status", help="手动更新某个岗位的投递状态")
    s.add_argument("id")
    s.add_argument("status", help="opened/sent/submitted/written_test/interview/offer/rejected/withdrawn")
    s.add_argument("--note", default=None)
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("web", help="启动本地 Web 面板")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    s.set_defaults(func=cmd_web)

    return p


def main(argv: List[str] | None = None) -> int:
    _setup_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
