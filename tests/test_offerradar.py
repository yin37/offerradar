import tempfile
import unittest
from datetime import date
from pathlib import Path

from offerradar.apply import apply_batch, build_cover
from offerradar.majors import list_majors, major_keywords
from offerradar.matcher import score_job
from offerradar.reminders import to_ics, upcoming
from offerradar.store import Store

PROFILE = {
    "name": "测试",
    "school": "某大学",
    "major": "地理信息科学",
    "degree": "本科",
    "grad_year": 2028,
    "cities": ["广州", "深圳"],
    "types": ["intern"],
    "skills": ["Python", "GIS"],
    "avoid_keywords": ["销售"],
}

JOB = {
    "id": "x:1",
    "company": "某公司",
    "title": "GIS 开发实习生",
    "url": "https://example.com/job/1",
    "cities": ["广州"],
    "recruit_type": "intern",
    "degree_min": "本科",
    "grad_year": None,
    "apply_end": "2026-12-31",
    "first_seen": "2026-12-30T00:00:00Z",
    "category": "技术",
}


class MatcherTests(unittest.TestCase):
    def test_score_hits(self):
        res = score_job(JOB, PROFILE, today=date(2026, 12, 31))
        self.assertGreaterEqual(res["score"], 60)
        self.assertTrue(any("城市命中" in r for r in res["reasons"]))
        self.assertTrue(any("技能命中" in r for r in res["reasons"]))
        self.assertTrue(any("届次未标注" in g for g in res["gaps"]))

    def test_expired_penalty(self):
        res = score_job(JOB, PROFILE, today=date(2027, 1, 10))
        self.assertTrue(any("已截止" in g for g in res["gaps"]))

    def test_avoid_keyword(self):
        job = dict(JOB, title="销售实习生")
        res = score_job(job, PROFILE, today=date(2026, 12, 31))
        self.assertTrue(any("命中排除词" in g for g in res["gaps"]))

    def test_jd_text_hit(self):
        job = dict(JOB, title="数据实习生", jd_text="需要熟悉 Python 和 GIS 相关工具")
        res = score_job(job, PROFILE, today=date(2026, 12, 31))
        self.assertTrue(any("JD 提到" in r for r in res["reasons"]))
        self.assertIn("Python", res["skills_hit"])


class StoreTests(unittest.TestCase):
    def test_upsert_and_list(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            store.upsert_jobs([dict(JOB, score=80, reasons=["a"], gaps=["b"], skills_hit=["Python"], raw=JOB)])
            jobs = store.list_jobs(min_score=50)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["score"], 80)
            store.close()

    def test_filters(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            store.upsert_jobs([dict(JOB, score=80, reasons=[], gaps=[], skills_hit=["Python", "GIS"], raw=JOB)])
            self.assertEqual(len(store.list_jobs(city="广州")), 1)
            self.assertEqual(len(store.list_jobs(city="北京")), 0)
            self.assertEqual(len(store.list_jobs(skill="Python")), 1)
            self.assertEqual(len(store.list_jobs(skill="遥感")), 0)
            self.assertEqual(len(store.list_jobs(rtype="intern")), 1)
            self.assertEqual(len(store.list_jobs(rtype="campus")), 0)
            self.assertEqual(len(store.list_jobs(require_skill=True)), 1)
            self.assertEqual(len(store.list_jobs(keyword="GIS")), 1)
            self.assertEqual(len(store.list_jobs(grad_year_known=True)), 0)
            self.assertEqual(len(store.list_jobs(deadline_known=True)), 1)
            store.close()

    def test_applications_tracking(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            store.upsert_jobs([dict(JOB, score=80, reasons=[], gaps=[], skills_hit=[], raw=JOB)])
            store.set_application_status("x:1", "interview", "一面通过")
            apps = store.applications_with_jobs()
            self.assertEqual(len(apps), 1)
            self.assertEqual(apps[0]["company"], "某公司")
            self.assertEqual(apps[0]["status"], "interview")
            self.assertTrue(store.is_applied("x:1"))
            store.close()

    def test_csv_export(self):
        from offerradar.cli import export_csv

        with tempfile.TemporaryDirectory() as d:
            p = export_csv([dict(JOB, score=88, reasons=["城市命中"], gaps=[], skills_hit=["GIS"])], Path(d) / "a.csv")
            text = p.read_text(encoding="utf-8-sig")
            self.assertIn("分数,公司,岗位", text)
            self.assertIn("某公司", text)


class MajorTests(unittest.TestCase):
    def test_major_list_and_keywords(self):
        self.assertIn("地理信息科学", list_majors())
        self.assertIn("gis", major_keywords("地理信息科学", core_only=True))
        self.assertIn("开发", major_keywords("地理信息科学", core_only=False))

    def test_major_filter(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            store.upsert_jobs([dict(JOB, score=80, reasons=[], gaps=[], skills_hit=["Python"], raw=JOB)])
            # JOB 标题是「GIS 开发实习生」
            self.assertEqual(len(store.list_jobs(major="地理信息科学", major_core=True)), 1)
            self.assertEqual(len(store.list_jobs(major="地理信息科学")), 1)
            self.assertEqual(len(store.list_jobs(major="法学", major_core=True)), 0)
            store.close()


class ApplyTests(unittest.TestCase):
    def test_dry_run_no_side_effect(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "t.db")
            job = dict(JOB, score=80, reasons=[], gaps=[])
            res = apply_batch([job], PROFILE, {"smtp": {}, "apply": {}}, store, channel="browser", dry_run=True)
            self.assertEqual(res[0]["status"], "dry-run")
            self.assertFalse(store.is_applied("x:1"))
            store.close()

    def test_cover_letter(self):
        text = build_cover(JOB, PROFILE)
        self.assertIn("某公司", text)
        self.assertIn("GIS 开发实习生", text)


class ReminderTests(unittest.TestCase):
    def test_ics_and_upcoming(self):
        jobs = [dict(JOB, days_to_deadline=2)]
        ups = upcoming(jobs, 14)
        self.assertEqual(len(ups), 1)
        ics = to_ics(ups)
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("DTSTART;VALUE=DATE:20261231", ics)


if __name__ == "__main__":
    unittest.main()
