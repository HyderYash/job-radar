import json
import io
from contextlib import redirect_stdout
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

import main
from radar.engine import Engine
from radar.net import Network
from radar.pay import exchange_rates
from radar.store import Store
from radar.sources import FEEDS
from radar.expanded import RSS_FEEDS

ROOT = Path(__file__).resolve().parents[1]


def config():
    cfg = json.loads((ROOT / "config.example.json").read_text())
    cfg.update(seed_boards=[], max_board_checks=0, expanded_sources=False,
               disabled_sources=[*FEEDS, *RSS_FEEDS, "Hacker News", "Y Combinator", "Jobicy India"],
               remote_queries=["Backend Engineer"], search_queries_per_track=0,
               followup_queries=0, ai_enabled=False)
    return cfg


class LocalJobsTests(unittest.IsolatedAsyncioTestCase):
    async def test_jobs_mode_no_services_and_no_delivery(self):
        requests = []
        def handler(req):
            requests.append(req.url.host)
            if req.url.host == "api.frankfurter.dev":
                return httpx.Response(200, json={"date": datetime.now(timezone.utc).date().isoformat(),
                                                "base": "INR", "rates": {"USD": 0.0125}})
            self.assertEqual(req.url.host, "himalayas.app")
            if req.url.path == "/jobs/api":
                return httpx.Response(200, json={"jobs": []})
            self.assertEqual(req.url.params["country"], "IN")
            self.assertEqual(req.url.params["q"], "Backend Engineer")
            rows = []
            for i, minimum in enumerate([24000, 12000, None]):
                rows.append({"title": "Backend Engineer", "companyName": f"Company {i}",
                             "description": "Python Node.js TypeScript React PostgreSQL",
                             "locationRestrictions": ["India"], "salaryPeriod": "annual",
                             "currency": "USD", "minSalary": minimum,
                             "applicationLink": f"https://example.org/{i}"})
            return httpx.Response(200, json={"jobs": rows})

        store = Store(":memory:")
        cfg = config()
        cfg["disabled_sources"].remove("Himalayas")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            def engine():
                return Engine(store, client, cfg, {"salaryTargetINRAnnual": 1800000},
                              token="unused", dry=True, jobs_only=True)
            first = engine()
            report = await first.run()
            self.assertEqual(report["qualified_jobs"], 1)
            self.assertEqual(first.jobs[0].monthly_inr, 160000)
            self.assertEqual(len(first.review), 1)
            self.assertEqual(report["rejected"]["low_salary"], 1)
            self.assertEqual(report["delivered"], 0)
            self.assertEqual(store.count("job"), 0)
            before = list(requests)
            second = engine()
            await second.run()
            self.assertEqual(requests, before)
            self.assertEqual([l.key for l in second.jobs], [first.jobs[0].key])
            store.db.execute("INSERT INTO applications VALUES(?,?,?,?)",
                             (first.jobs[0].key, "applied", "", 0))
            third = engine()
            await third.run()
            self.assertFalse(third.jobs)

    async def test_fx_fails_closed(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(
                200, json={"base": "INR", "date": "2020-01-01", "rates": {"USD": 0.0125}}))) as client:
            with self.assertRaises(ValueError):
                await exchange_rates(Network(client), Store(":memory:"))

    async def test_failed_delivery_is_recorded(self):
        cfg = config()
        cfg["remote_queries"] = []
        cfg["convert_currency"] = False
        store = Store(":memory:")
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(400, json={"ok": False}))) as client:
            engine = Engine(store, client, cfg, {}, token="fake", jobs_only=True)
            report = await engine.run()
            self.assertFalse(report["report_delivered"])
            stored = json.loads(store.db.execute("select report from runs").fetchone()[0])
            self.assertTrue(any("Telegram" in warning for warning in stored["warnings"]))
            self.assertNotEqual(main.scan_exit_code(dict(report, raw_records=3)), 0)

    def test_settings_without_private_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("config.example.json", "profile.example.json"):
                (root / name).write_bytes((ROOT / name).read_bytes())
            with patch.object(main, "ROOT", root):
                cfg, profile, _ = main.settings()
            self.assertEqual(profile["internshipMinimumINRMonthly"], 50000)
            self.assertEqual(profile["salaryTargetINRAnnual"], 1800000)
            self.assertTrue(cfg["remote_queries"])



class CommandTests(unittest.TestCase):
    def test_cli_shortlist_without_telegram(self):
        cfg = config()
        cfg.update(remote_queries=[], convert_currency=False, max_board_checks=1,
                   seed_boards=["https://jobs.lever.co/example"])
        def handler(req):
            self.assertEqual(req.url.host, "api.lever.co")
            return httpx.Response(200, json=[{
                "text": "Full Stack Developer", "hostedUrl": f"https://jobs.lever.co/example/{i}",
                "categories": {"location": "Pune", "commitment": "Contract"},
                "descriptionPlain": f"TypeScript Node.js PostgreSQL React. Salary: {amt} LPA.",
            } for i, amt in enumerate([20, 12])])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("config.example.json", "profile.example.json"):
                (root / name).write_bytes((ROOT / name).read_bytes())
            (root / "config.json").write_text(json.dumps(cfg))
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            with patch.object(main, "ROOT", root), patch.object(main, "client", return_value=client), \
                    patch("sys.argv", ["main.py", "jobs"]), redirect_stdout(io.StringIO()):
                self.assertEqual(main.main(), 0)
            page = (root / "data/jobs.html").read_text()
            self.assertIn("https://jobs.lever.co/example/0", page)
            self.assertNotIn("https://jobs.lever.co/example/1", page)
            self.assertIn("₹1,66,666", page)
            self.assertIn("Contract", page)
