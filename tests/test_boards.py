import unittest

import httpx

from radar.net import Network
from radar.sources import board_jobs, parse_feed


class BoardTests(unittest.IsolatedAsyncioTestCase):
    async def board(self, provider, rows):
        def serve(request):
            if provider == "workable" and request.url.host != "apply.workable.com":
                return httpx.Response(302, headers={"Location": "https://apply.workable.com/"})
            payload = rows if provider == "lever" else {"jobs": rows}
            return httpx.Response(200, json=payload)

        async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
            return await board_jobs(Network(client), provider, "example")

    async def test_workable_widget_accepts_geographical_state_and_multiple_locations(self):
        rows = [{
            "title": "Full Stack Developer Intern",
            "url": "https://apply.workable.com/j/123",
            "state": "Karnataka",
            "locations": [{"city": "Bengaluru", "country": "India"}, {"city": "Pune"}],
            "telecommuting": True,
            "employment_type": "Part-time",
            "description": "<p>Build APIs in Python</p>",
        }]
        jobs = await self.board("workable", rows)
        self.assertEqual(len(jobs), 1)
        for place in ("India", "Bengaluru", "Pune", "remote"):
            self.assertIn(place, jobs[0].location)
        self.assertEqual(jobs[0].employment_type, "Part-time")

    async def test_greenhouse_decodes_html_and_checks_deadline(self):
        job = {
            "title": "Software Engineer",
            "company_name": "Example Labs",
            "absolute_url": "https://job-boards.greenhouse.io/example/jobs/123",
            "content": "&lt;p&gt;React &amp;amp; Python&lt;/p&gt;",
            "first_published": "2026-05-04T13:00:00Z",
            "updated_at": "2026-06-01T14:00:00Z",
        }
        jobs = await self.board("greenhouse", [job, dict(job, application_deadline="2000-01-01")])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].company, "Example Labs")
        self.assertEqual(jobs[0].description, "React & Python")
        self.assertEqual(jobs[0].posted[:10], "2026-05-04")

    async def test_ashby_excludes_unlisted_jobs_and_keeps_secondary_countries(self):
        job = {
            "title": "AI Engineer Intern",
            "jobUrl": "https://jobs.ashbyhq.com/example/1",
            "employmentType": "Intern",
            "location": "Singapore",
            "secondaryLocations": [{
                "location": "Pune",
                "address": {"postalAddress": {"addressCountry": "India"}},
            }],
            "isRemote": True,
        }
        jobs = await self.board("ashby", [job, dict(job, isListed=False)])
        self.assertEqual(len(jobs), 1)
        self.assertIn("India", jobs[0].location)
        self.assertIn("Pune", jobs[0].location)
        self.assertIn("remote", jobs[0].location.lower())
        self.assertEqual(jobs[0].employment_type, "Intern")

    async def test_ashby_uses_only_single_unambiguous_salary(self):
        salary = {
            "compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "INR",
            "minValue": 1200000, "maxValue": 1800000,
        }
        job = {
            "title": "Backend Engineer", "jobUrl": "https://jobs.ashbyhq.com/example/1",
            "compensation": {"summaryComponents": [salary]},
        }
        bonus = {"compensationType": "Bonus", "maxValue": 200000}
        mixed = dict(job, compensation={"summaryComponents": [salary, bonus],
                                        "compensationTierSummary": "Base + bonus"})
        ote = dict(job, compensation={"summaryComponents": [salary],
                                      "compensationTiers": [{"tierSummary": "OTE ₹18L"}]})
        fixed_job, mixed_job, ote_job = await self.board("ashby", [job, mixed, ote])
        self.assertEqual(fixed_job.salary, "INR 1200000 – 1800000 annual")
        self.assertEqual(mixed_job.salary, "")
        self.assertIn("Base + bonus", mixed_job.description)
        self.assertEqual(ote_job.salary, "")
        self.assertIn("OTE", ote_job.description)

    async def test_lever_preserves_requirements_locations_and_salary_interval(self):
        jobs = await self.board("lever", [{
            "text": "Software Engineer Intern",
            "hostedUrl": "https://jobs.lever.co/example/1",
            "categories": {"location": "London", "allLocations": ["London", "Pune"],
                           "commitment": "Full-time"},
            "salaryDescriptionPlain": "Python and React",
            "additionalPlain": "Currently enrolled students welcome",
            "salaryRange": {"min": 30000, "max": 50000, "currency": "INR",
                            "interval": "per-month-salary"},
        }])
        self.assertIn("Python and React", jobs[0].description)
        self.assertIn("Currently enrolled", jobs[0].description)
        self.assertIn("Pune", jobs[0].location)
        self.assertEqual(jobs[0].salary, "INR 30000 – 50000 monthly")
        self.assertEqual(jobs[0].employment_type, "Full-time")

    async def test_lever_variable_pay_is_not_a_guaranteed_base_salary(self):
        job = {
            "text": "Software Engineer", "hostedUrl": "https://jobs.lever.co/example/2",
            "categories": {"location": "Pune, India"}, "country": "IN",
            "salaryDescriptionPlain": "Annual CTC includes employee stock options",
            "salaryRange": {"min": 2200000, "max": 2500000, "currency": "INR",
                            "interval": "per-year-salary"},
        }
        lead, = await self.board("lever", [job])
        self.assertIn("CTC", lead.description)
        self.assertEqual(lead.location, "Pune, India")
        self.assertIn("2200000", lead.salary)
        self.assertIn("variable", lead.salary.lower())


class HimalayasTests(unittest.TestCase):
    def test_worldwide_label_requires_compatible_timezone(self):
        job = {"title": "Full Stack Intern", "applicationLink": "https://example.org/apply",
               "locationRestrictions": []}
        offshore, available = parse_feed("Himalayas", {"jobs": [
            dict(job, timezoneRestrictions=[-7, -5]), dict(job, timezoneRestrictions=[5, 5.5, 6]),
        ]})
        self.assertNotIn("Worldwide", offshore.location)
        self.assertIn("India", available.location)

    def test_expiry_original_link_and_maximum_only_pay(self):
        link = "https://himalayas.app/companies/example/jobs/python?utm_source=api"
        job = {
            "title": "Python Intern", "applicationLink": link, "pubDate": "1735689600",
            "maxSalary": 30000, "currency": "INR", "salaryPeriod": "monthly",
            "employmentType": "Intern",
        }
        jobs = parse_feed("Himalayas", {"jobs": [job, dict(job, expiryDate=1700000000)]})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].url, link)
        self.assertEqual(jobs[0].salary, "up to INR 30000 monthly")
        self.assertEqual(jobs[0].posted[:10], "2025-01-01")
        self.assertEqual(jobs[0].employment_type, "Intern")
