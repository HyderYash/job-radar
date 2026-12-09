import json
import unittest
from dataclasses import replace

from radar.engine import Engine
from radar.models import Lead
from radar.store import Store


class TestResearchHistory(unittest.TestCase):
    def setUp(self):
        self.store = Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.job = Lead(
            'Founding AI Engineer', 'https://example.org/jobs/7', 'Jobicy',
            company='Acme', location='India', salary='INR 20 LPA',
            description='Build with Python, FastAPI, TypeScript, and SQL.',
        )
        self.link = {'url': 'https://acme.example/team', 'type': 'follow-up search snippet'}
        self.review = {'assessment': 'Relevant Python role', 'gap': 'Confirm hours'}

    def saved(self):
        row = self.store.db.execute(
            'SELECT payload FROM leads WHERE key=?', (self.job.key,)
        ).fetchone()
        return json.loads(row['payload'])

    def test_alerted_job_keeps_research_on_rediscovery(self):
        engine = Engine(self.store, None, {'min_job_score': 65}, {'salaryTargetINRAnnual': 1800000})
        jobs, _ = engine.shortlist([replace(self.job)])
        reviewed = replace(jobs[0], evidence=[self.link], analysis=self.review)
        self.store.save(reviewed)
        self.store.delivered(reviewed)

        self.assertEqual(engine.shortlist([replace(self.job)]), ([], []))
        saved = self.saved()
        self.assertEqual(saved['analysis'], self.review)
        self.assertEqual(saved['evidence'], [self.link])
        self.assertEqual(self.store.count('job'), 1)

    def test_new_pay_invalidates_review_but_keeps_company_link(self):
        self.store.save(replace(self.job, evidence=[self.link], analysis=self.review))
        self.store.save(replace(self.job, salary='INR 12 LPA', score=0))
        saved = self.saved()
        self.assertEqual(saved['salary'], 'INR 12 LPA')
        self.assertEqual(saved['analysis'], {})
        self.assertEqual(saved['evidence'], [self.link])

    def test_new_research_takes_precedence_and_deduplicates_links(self):
        previous = {'url': 'https://acme.example/blog', 'title': 'Earlier headline'}
        self.store.save(replace(self.job, evidence=[previous, self.link], analysis=self.review))
        updated = {'url': 'https://acme.example/blog?utm_source=feed', 'title': 'Updated headline'}
        review = {'assessment': 'Reviewed new evidence'}
        new = replace(self.job, evidence=[updated], analysis=review)
        self.store.save(new)
        self.store.save(new)
        saved = self.saved()
        self.assertEqual(saved['analysis'], review)
        self.assertEqual(saved['evidence'], [updated, self.link])

    def test_reused_url_does_not_inherit_another_roles_research(self):
        self.store.save(replace(self.job, evidence=[self.link], analysis=self.review))
        self.store.save(replace(self.job, title='Product Designer'))
        saved = self.saved()
        self.assertEqual(saved['evidence'], [])
        self.assertEqual(saved['analysis'], {})

    def test_repeated_discoveries_keep_recent_links_within_a_bound(self):
        for i in range(70):
            self.store.save(replace(self.job, evidence=[{'url': f'https://acme.example/{i}'}]))
        links = [entry['url'] for entry in self.saved()['evidence']]
        self.assertEqual(links[:2], ['https://acme.example/69', 'https://acme.example/68'])
        self.assertLess(len(links), 70)
