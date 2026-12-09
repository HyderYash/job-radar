import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from radar.models import Lead
from radar.report import write_report


class TestReport(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'data' / 'shortlist.html'
        self.report = {'raw_records': 42, 'sources': {'YC': 4}, 'warnings': [],
                       'fx_date': '2026-12-08'}

    def render(self, jobs, review):
        write_report(self.path, jobs, review, self.report)
        return BeautifulSoup(self.path.read_text(encoding='utf-8'), 'html.parser')

    def test_ranked_jobs_review_and_application_links(self):
        job = Lead('Python Developer', 'https://example.org/role', 'YC', company='Acme',
                   location='Pune', eligibility='India listed', posted='2026-12-01',
                   salary='INR 24 LPA', monthly_inr=200000, minimum_inr=150000,
                   pay_status='meets target', skills=['Python', 'SQL'],
                   evidence=[{'type': 'application instructions',
                              'url': 'https://apply.example.org/?a=1&b=2#details'}])
        second = Lead('Backend Engineer', 'https://example.org/backend', 'Jobicy')
        review = Lead('AI Intern', 'https://example.org/intern', 'YC',
                      minimum_inr=50000, review_reason='Confirm stipend')
        page = self.render([job, second], [review])
        self.assertEqual([card.h3.text.strip() for card in page.select('article')],
                         ['Python Developer', 'Backend Engineer', 'AI Intern'])
        first = page.article
        self.assertIsNone(first.find_parent('details'))
        for value in ['Acme', 'Pune', 'India listed', '2026-12-01', 'INR 24 LPA',
                      '₹2,00,000', '₹1,50,000', 'meets target', 'SQL', 'YC', job.key]:
            self.assertIn(value, first.text)
        self.assertEqual({a['href'] for a in first.find_all('a')},
                         {job.url, 'https://apply.example.org/?a=1&b=2#details'})
        review_panel = page.select('article')[-1].find_parent('details')
        self.assertFalse(review_panel.has_attr('open'))
        for value in ['Confirm stipend', 'Internship', '₹50,000']:
            self.assertIn(value, review_panel.text)
        self.assertIn('2026-12-08', page.text)

    def test_untrusted_text_and_links_stay_inert(self):
        self.report['warnings'] = ['<img src=x onerror=alert(1)>']
        job = Lead('<script>alert(1)</script>', 'javascript:alert(1)', 'Source',
                   company='<iframe src="https://example.org">', skills=['<svg onload=x>'])
        for url in ['file:///etc/passwd', 'https://alice:pw@example.org/',
                    'https://bad host/', 'https://example.org:99999/', '//example.org/']:
            job.evidence.append({'type': 'application instructions', 'url': url})
        page = self.render([job], [])
        self.assertFalse(page.select('script, img, iframe, svg, a, link'))
        self.assertIn(job.title, page.text)
        self.assertIn(self.report['warnings'][0], page.text)

    def test_review_explains_what_to_verify(self):
        review = [Lead('Developer', 'https://example.org/', 'Feed', review_reason=reason)
                  for reason in ('pay', 'location', 'source')]
        page = self.render([], review)
        reasons = [node.text for node in page.select('.reason')]
        self.assertIn('minimum pay', reasons[0])
        self.assertIn('India', reasons[1])
        self.assertIn('employer', reasons[2])

    def test_empty_scan_and_interrupted_replacement(self):
        self.report.pop('fx_date')
        page = self.render([], [])
        self.assertIn('No matches', page.text)
        original = self.path.read_bytes()
        with patch('os.replace', side_effect=OSError('write interrupted')):
            with self.assertRaises(OSError):
                self.render([Lead('New role', 'https://example.org/', 'YC')], [])
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
