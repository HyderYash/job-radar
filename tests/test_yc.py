import html
import json
import unittest

from radar.yc import yc_jobs


def page(**props):
    payload = html.escape(json.dumps({"props": props}))
    return f'<div data-page="{payload}"></div>'


def opening(slug="intern", **fields):
    return {
        "title": "Software Engineer Intern", "companyName": "Acme", "role": "eng",
        "url": f"/companies/acme/jobs/{slug}", "location": "Remote (IN)",
        "skills": ["Python", "SQL"], "salaryRange": "₹20K INR / monthly",
        "type": "Internship", "minSchoolYear": "Any", **fields
    }


class FixtureNetwork:
    def __init__(self, rows):
        self.rows = rows
        self.requests = []

    async def get(self, url, as_json):
        self.requests.append(url)
        if url.endswith("/gurugram") or url.endswith("/bad"):
            raise RuntimeError("Unavailable")
        if "/companies/" not in url:
            return page(jobPostings=self.rows)
        job = next(row for row in self.rows if url.endswith(row["url"]))
        details = dict(job, description="**Apply here first: https://apply.example.com/role**")
        metadata = '{"@type":"JobPosting","datePosted":"2026-11-23T12:00:00Z"}'
        return page(job=details) + f'<script type="application/ld+json">{metadata}</script>'


class YCJobsTests(unittest.IsolatedAsyncioTestCase):
    async def test_deduplication_partial_failure_and_direct_application(self):
        net = FixtureNetwork([opening("bad"), opening()])
        jobs = await yc_jobs(net)
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job.url, "https://www.ycombinator.com/companies/acme/jobs/intern")
        self.assertEqual(job.company, "Acme")
        self.assertIn("India", job.location)
        self.assertIn("Python", job.description)
        self.assertEqual(job.employment_type, "Internship")
        self.assertEqual(job.salary, "₹20K INR / monthly")
        self.assertEqual(job.posted, "2026-11-23T12:00:00+00:00")
        self.assertIn({"type": "application instructions", "url": "https://apply.example.com/role"}, job.evidence)
        self.assertEqual(net.requests.count(job.url), 1)

    async def test_restricted_or_unsafe_postings_are_never_fetched(self):
        net = FixtureNetwork([
            opening("visa", visa="US citizen/visa only"),
            opening("school", minSchoolYear="Junior and above"),
            opening("us", location="Remote (US)"),
            opening("foreign", url="https://other.example/companies/acme/jobs/1"),
            opening("traversal", url="/companies/../jobs/2"),
            opening("senior", minExperience="5+ years"),
        ])
        self.assertEqual(await yc_jobs(net), [])
        self.assertTrue(all(url.startswith("https://www.ycombinator.com/jobs/") for url in net.requests))

    async def test_detail_budget_prioritizes_india_internships(self):
        rows = [opening(str(i), type="Full-time", title="Backend Engineer") for i in range(20)]
        net = FixtureNetwork(rows + [opening("paid-intern")])
        jobs = await yc_jobs(net)
        self.assertTrue(any(j.url.endswith("/paid-intern") for j in jobs))
        self.assertLessEqual(len(net.requests), 10)

    async def test_all_source_failures_are_visible(self):
        class BrokenNetwork:
            async def get(self, url, as_json):
                return "<html>Unexpected response</html>"

        with self.assertRaises(ValueError):
            await yc_jobs(BrokenNetwork())
