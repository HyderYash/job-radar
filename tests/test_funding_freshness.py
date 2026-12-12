import unittest
from datetime import datetime, timedelta, timezone

from radar.models import Lead
from radar.scoring import score_funding


class TestFundingFreshness(unittest.TestCase):
    def lead(self, path, posted="", title="Acme AI raises pre-seed funding"):
        return Lead(title, "https://news.example" + path, "Web / SearXNG",
                    description="AI developer tools, hiring engineers in India",
                    posted=posted, kind="funding", origin="search")

    def test_old_dated_article_without_metadata(self):
        date = datetime.now(timezone.utc) - timedelta(days=180)
        lead = self.lead(date.strftime("/%Y/%m/%d/acme-ai"))
        self.assertEqual(score_funding(lead), "stale")

    def test_reindexed_old_article(self):
        now = datetime.now(timezone.utc)
        old = now - timedelta(days=180)
        lead = self.lead(old.strftime("/%Y/%m/%d/acme-ai"), now.isoformat())
        self.assertEqual(score_funding(lead), "stale")

    def test_category_not_an_announcement(self):
        now = datetime.now(timezone.utc).isoformat()
        for path in ("/tag/pre-seed", "/category/funding", "/topics/ai"):
            self.assertEqual(score_funding(self.lead(path, now)), "unrelated")

    def test_undated_search_kept_out_of_alerts(self):
        self.assertEqual(score_funding(self.lead("/acme-ai")), "undated_funding")

    def test_recent_dated_article_without_metadata(self):
        recent = datetime.now(timezone.utc) - timedelta(days=2)
        lead = self.lead(recent.strftime("/%Y/%m/%d/acme-ai"))
        self.assertEqual(score_funding(lead), "ok")
        self.assertEqual(lead.posted, "")
        self.assertIn("Article URL date", lead.reasons[-1])

    def test_recent_explicit_date(self):
        lead = self.lead("/acme-ai", datetime.now(timezone.utc).isoformat())
        self.assertEqual(score_funding(lead), "ok")
