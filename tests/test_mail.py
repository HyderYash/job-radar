import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
import httpx

from radar.engine import Engine
from radar.mail import MailSettings, digest, load_settings, save_settings, send_mail
from radar.models import Lead
from radar.store import Store

MAIL = MailSettings("sender@gmail.com", "recipient@example.com", "abcdefghijklmnop")
ROOT = Path(__file__).resolve().parents[1]


def job():
    return Lead("AI Engineer", "https://example.com/job", "ATS", company="Example",
                description="Python FastAPI RAG React TypeScript. Remote in India.",
                location="India", salary="INR 24 LPA", origin="ats",
                posted=datetime.now(timezone.utc).isoformat())


class MailTests(unittest.TestCase):
    def test_private_settings(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(load_settings(d))
            save_settings(d, MAIL)
            self.assertEqual(load_settings(d), MAIL)
            self.assertEqual((Path(d)/".env.email").stat().st_mode & 0o777, 0o600)
            self.assertNotIn(MAIL.password, repr(MAIL))

    def test_insecure_file_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            save_settings(d, MAIL)
            (Path(d)/".env.email").chmod(0o644)
            with self.assertRaises(ValueError):
                load_settings(d)

    def test_fixed_tls_transport_and_recipient(self):
        with patch("radar.mail.smtplib.SMTP_SSL") as connect:
            smtp = connect.return_value
            smtp.send_message.return_value = {}
            send_mail(MAIL, "Test", "Body")
            self.assertEqual(connect.call_args.args, ("smtp.gmail.com", 465))
            smtp.login.assert_called_once_with(MAIL.sender, MAIL.password)
            self.assertEqual(smtp.send_message.call_args.kwargs["to_addrs"], [MAIL.recipient])
            smtp.close.assert_called_once()

    def test_digest_labels_and_no_model_draft(self):
        lead = job()
        lead.analysis = {"assessment": "UNVERIFIED AI CLAIM"}
        fund = Lead("Funding", "https://example.com/funding", "News", kind="funding")
        subject, body = digest([lead, fund])
        self.assertIn("1 new jobs + 1 startup signals", subject)
        self.assertIn("not confirmed vacancies", body)
        self.assertNotIn("UNVERIFIED AI CLAIM", body)
        self.assertIn(lead.url, body)


    def test_empty_digest_distinguishes_no_records_from_no_matches(self):
        summary = dict(started=1797059220, raw_records=100, qualified_jobs=0,
                       qualified_startups=0, review_count=4, already_alerted=2,
                       boards_checked=10, runtime_seconds=32.1, warnings=["private-url"])
        subject, body = digest([], summary)
        self.assertIn("0 new jobs", subject)
        self.assertIn("No new qualifying job alerts", body)
        self.assertIn("Needs review: 4", body)
        self.assertIn("IST", body)
        self.assertNotIn("private-url", body)
        subject, body = digest([], dict(summary, raw_records=0))
        self.assertIn("No records collected", subject)
        self.assertIn("does not prove there are no jobs", body)


class EmailEngineTests(unittest.IsolatedAsyncioTestCase):
    async def cycle(self, leads, failure=False):
        cfg = json.loads((ROOT/"config.example.json").read_text())
        cfg.update(_email=MAIL, convert_currency=False, ai_enabled=False, seed_boards=[])
        profile = json.loads((ROOT/"profile.example.json").read_text())
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: self.fail("unexpected network"))) as client:
            engine = Engine(store, client, cfg, profile, "legacy:token", jobs_only=True)
            async def discover():
                engine.raw.extend(leads)
            engine.discover = discover
            engine.poll_boards = AsyncMock()
            engine.send = AsyncMock(side_effect=AssertionError("Telegram must not be used"))
            with patch("radar.engine.send_mail", side_effect=OSError("secret") if failure else None) as send:
                report = await engine.run()
                engine.send.assert_not_called()
                return report, send.call_count, store.count("job")

    async def test_one_digest_and_success_dedup(self):
        report, calls, count = await self.cycle([job()])
        self.assertEqual((calls, count, report["delivered"]), (1, 1, 1))
        self.assertTrue(report["report_delivered"])

    async def test_failure_keeps_lead_unsent(self):
        report, calls, count = await self.cycle([job()], True)
        self.assertEqual((calls, count, report["delivered"]), (1, 0, 0))
        self.assertFalse(report["report_delivered"])
        self.assertNotIn("secret", str(report["warnings"]))

    async def test_empty_cycle_sends_status(self):
        report, calls, count = await self.cycle([])
        self.assertEqual((calls, count), (1, 0))
        self.assertTrue(report["report_delivered"])
        self.assertEqual(report["delivered"], 0)

    async def test_empty_cycle_email_failure_is_recorded(self):
        report, calls, count = await self.cycle([], True)
        self.assertEqual((calls, count), (1, 0))
        self.assertFalse(report["report_delivered"])
