import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from radar.interview_queue import build_queue, classify, write_queue
from radar.models import Lead
from radar.store import Store

PROFILE = {"skills": ["Python", "TypeScript", "FastAPI", "RAG", "React"],
           "experience": ["Built a Python FastAPI RAG project."],
           "target": ["AI Engineer"], "salaryTargetINRAnnual": 1800000,
           "internshipMinimumINRMonthly": 50000}


def job(**changes):
    data = dict(title="Founding AI Engineer", company="Acme", source="Employer",
                url="https://example.com/jobs/123", origin="ats",
                location="India", salary="INR 24 LPA",
                description="Python TypeScript FastAPI RAG React. Remote in India.",
                posted=datetime.now(timezone.utc).isoformat())
    data.update(changes)
    return Lead(**data)


class InterviewQueueTests(unittest.TestCase):
    def test_confirmed_and_unknown_pay_separate(self):
        for salary, lane in [("INR 24 LPA", "advertised_pay"), ("", "confirm_pay")]:
            row = classify(job(salary=salary), PROFILE, {}, time.time(), time.time())
            self.assertEqual(row["lane"], lane)
            self.assertEqual(row["proof"], PROFILE["experience"])

    def test_hard_rejections(self):
        for changes in ({"salary": "INR 8 LPA"}, {"location": "US only"},
                        {"title": "Senior AI Engineer"}, {"origin": "search"},
                        {"description": "Pay a registration fee. Python TypeScript RAG"},
                        {"posted": (datetime.now(timezone.utc)-timedelta(days=45)).isoformat()}):
            self.assertIsNone(classify(job(**changes), PROFILE, {}, time.time(), time.time()), changes)

    def test_dedup_and_followup(self):
        s = Store(":memory:")
        a, b = job(), job(url="https://example.com/jobs/456")
        s.save(a)
        s.save(b)
        result = build_queue(s.db, PROFILE)
        self.assertEqual(len(result["lanes"]["advertised_pay"]), 1)
        with s.db:
            s.db.execute("INSERT INTO applications VALUES(?,?,?,?)",
                         (a.key, "applied", "", time.time()-6*86400))
        result = build_queue(s.db, PROFILE)
        self.assertEqual(result["eligible_candidates"], 0)
        self.assertEqual(len(result["followups"]), 1)
        self.assertEqual(result["application_status_counts"]["applied"], 1)

    def test_html_escape(self):
        s = Store(":memory:")
        s.save(job(company="<script>alert(1)</script>"))
        q = build_queue(s.db, PROFILE)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"queue.html"
            write_queue(path, q)
            doc = path.read_text()
            self.assertNotIn("<script>", doc)
            self.assertIn("&lt;script&gt;", doc)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_stale_sighting(self):
        self.assertIsNone(classify(job(), PROFILE, {}, time.time()-8*86400, time.time()))
