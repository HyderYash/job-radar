import unittest
from radar.models import Lead
from radar.formatting import lead_message, report_message, link


class FormattingTests(unittest.TestCase):
    def test_job_card_escapes_source_and_hides_ai(self):
        lead = Lead('AI <Developer> & Co', 'https://example.com/job?a=1&b=2',
                    'Feed', company='Acme', salary='$3.5k–$5k/month',
                    posted='2026-11-29T00:00:00+00:00', score=70,
                    eligibility='worldwide stated; confirm India',
                    skills=['Python', 'React'], analysis={'assessment': 'Invented salary 18000000'})
        msg = lead_message(lead)
        self.assertIn('AI &lt;Developer&gt; &amp; Co', msg)
        self.assertIn('a=1&amp;b=2', msg)
        self.assertIn('$3.5k–$5k/month', msg)
        self.assertIn('India eligibility unconfirmed', msg)
        self.assertIn('29 Nov 2026', msg)
        self.assertNotIn('18000000', msg)
        self.assertNotIn('Draft', msg)
        self.assertLess(len(msg), 1200)

    def test_funding_card_not_a_vacancy(self):
        lead = Lead('Acme AI raises seed funding', 'https://example.com/fund', 'RSS',
                    kind='funding', score=70, funding_status='reported funding',
                    evidence=[{'url':'https://example.com/fund'}, {'url':'https://example.org/related'}])
        msg = lead_message(lead)
        self.assertIn('Hiring not confirmed', msg)
        self.assertIn('Related research (unverified)', msg)
        self.assertEqual(msg.count('https://example.com/fund'), 1)
        self.assertNotIn('View opportunity', msg)

    def test_unsafe_links_and_long_text(self):
        self.assertEqual(link('javascript:alert(1)', 'bad'), '')
        self.assertEqual(link('https://user:pass@example.com/', 'bad'), '')
        self.assertEqual(link('https://example.com/a\nb', 'bad'), '')
        lead = Lead('<' * 5000, 'https://example.com/job', '&' * 1000,
                    salary='x' * 5000, score=66)
        msg = lead_message(lead)
        self.assertLess(len(msg), 3000)
        self.assertTrue(msg.endswith('</a>'))

    def test_report_compact_and_zero_results_visible(self):
        report = dict(raw_records=1832, qualified_jobs=3, qualified_startups=27,
                      selected=6, delivered=6, runtime_seconds=149,
                      paid_api_calls=0, sources={'boards checked':24,
                      'search themes attempted job':24,'search themes attempted funding':24},
                      warnings=['HTTP details ' * 1000], rejected={'senior':774})
        msg = report_message(report)
        self.assertIn('1,832', msg)
        self.assertIn('2m 29s', msg)
        self.assertIn('zero discovery results', msg)
        self.assertNotIn('HTTP details', msg)
        self.assertNotIn('senior', msg)
        self.assertLess(len(msg), 900)
