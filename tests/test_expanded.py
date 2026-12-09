import json, unittest, time
from datetime import datetime,timezone
from pathlib import Path
import httpx
from radar.expanded import parse_rss, RSS_FEEDS, hn_signals, github_hiring
from radar.sources import board_jobs, discover_board, JOB_QUERIES, FUNDING_QUERIES
from radar.engine import Engine
from radar.net import Network
from radar.store import Store
from radar.models import Lead
from radar.scoring import score_funding,score_job
ROOT=Path(__file__).resolve().parents[1]
NOW=datetime.now(timezone.utc).isoformat()
RSS='''<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Founding AI Engineer at Acme</title><link>https://example.com/job</link><description>short</description><content:encoded><![CDATA[Python FastAPI TypeScript Next.js RAG. Remote in India. <a href="https://jobs.ashbyhq.com/acme/123">Apply</a>]]></content:encoded></item></channel></rss>'''
FUND='<rss><channel><item><title>Acme AI raises seed funding in India</title><link>https://news.example/acme</link><description>AI developer tools, hiring engineers</description></item></channel></rss>'
class ExpandedTests(unittest.TestCase):
    def test_rss(self):
        l=parse_rss('Remote First Jobs / AI',RSS,'job')[0];self.assertEqual(l.company,'Acme');self.assertEqual(l.title,'Founding AI Engineer');self.assertIn('FastAPI',l.description);self.assertTrue(any('ashbyhq' in e['url'] for e in l.evidence))
    def test_atom(self):
        d='<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>AI startup raises seed funding</title><link rel="alternate" href="https://example.com/funding"/><summary>AI SaaS</summary><updated>'+NOW+'</updated></entry></feed>'
        l=parse_rss('publisher',d,'funding')[0];self.assertEqual(l.kind,'funding');self.assertTrue(l.posted)
    def test_xml_rejection(self):
        with self.assertRaises(ValueError):parse_rss('x','<!DOCTYPE rss [<!ENTITY a "test">]><rss/>','job')
        with self.assertRaises(ValueError):parse_rss('x','<html/>','job')
    def test_queries(self):
        self.assertGreater(len(JOB_QUERIES),100);self.assertGreater(len(FUNDING_QUERIES),80);self.assertEqual(len(JOB_QUERIES),len(set(JOB_QUERIES)));self.assertEqual(len(FUNDING_QUERIES),len(set(FUNDING_QUERIES)))
    def test_board_hosts(self):
        self.assertEqual(discover_board('https://apply.workable.com/acme/j/123'),('workable','acme'));self.assertEqual(discover_board('https://jobs.smartrecruiters.com/Acme/123'),('smartrecruiters','Acme'));self.assertIsNone(discover_board('https://apply.workable.com/j/123'))
    def test_board_limit(self):
        s=Store(':memory:');s.add_board('ashby','a',limit=1);s.add_board('ashby','b',limit=1);self.assertEqual(len(s.boards(10)),1)
    def test_handled(self):
        s=Store(':memory:');l=Lead('Engineer','https://example.com/a','test');s.save(l);self.assertFalse(s.handled(l));s.db.execute('INSERT INTO applications VALUES(?,?,?,?)',(l.key,'applied','',time.time()));self.assertTrue(s.handled(l))
    def test_no_perfect_unknown(self):
        l=Lead('Founding AI Engineer','https://example.com/a','x',description='Python FastAPI TypeScript Next.js RAG OpenAI PostgreSQL',location='India',posted=NOW);self.assertEqual(score_job(l),'review_pay');self.assertLessEqual(l.score,84)
    def test_funding_amount(self):
        l=Lead('Acme AI lands $2 million','https://example.com/a','x',description='AI developer tools',kind='funding',posted=NOW);self.assertEqual(score_funding(l),'ok');self.assertTrue(l.funding_status.startswith('reported'))
    def test_funding_roundup(self):
        l=Lead('AI startup weekly funding roundup','https://example.com/a','x',description='AI startup raised seed funding',kind='funding',posted=NOW);self.assertEqual(score_funding(l),'unrelated')
class AsyncExpanded(unittest.IsolatedAsyncioTestCase):
    async def test_workable(self):
        def handler(r):return httpx.Response(200,json={'jobs':[{'title':'AI Engineer','url':'https://apply.workable.com/acme/j/123','description':'Python','location':{'country':'India','telecommuting':True},'published_on':NOW},{'title':'Old role','url':'https://example.com/closed','state':'closed'}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            jobs=await board_jobs(Network(c),'workable','acme');self.assertEqual(len(jobs),1);self.assertIn('India',jobs[0].location)
    async def test_smartrecruiters(self):
        def handler(r):
            if r.url.path.endswith('/postings'):return httpx.Response(200,json={'content':[{'id':'123','name':'AI Engineer','location':{'country':'India'},'releasedDate':NOW}]})
            return httpx.Response(200,json={'postingUrl':'https://jobs.smartrecruiters.com/acme/123','jobAd':{'sections':{'jobDescription':{'text':'Python FastAPI'}}}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            jobs=await board_jobs(Network(c),'smartrecruiters','acme');self.assertEqual(len(jobs),1);self.assertIn('FastAPI',jobs[0].description);self.assertEqual(jobs[0].origin,'ats')
    async def test_forums(self):
        def handler(r):
            if r.url.host=='api.github.com':return httpx.Response(200,json={'items':[{'title':'Hiring Founding Engineer','html_url':'https://github.com/acme/jobs/issues/1','body':'We are hiring Python engineers','created_at':NOW},{'title':'Founding engineer interview tips','html_url':'https://github.com/acme/jobs/issues/2','body':'my resume'}]})
            return httpx.Response(200,json={'hits':[{'title':'Launch HN: Acme AI','objectID':'123','story_text':'AI automation','url':'https://example.com','created_at':NOW}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            n=Network(c);self.assertEqual(len(await github_hiring(n)),2);self.assertEqual(len(await hn_signals(n,'funding')),1)
    async def test_expanded_discovery_and_fallback(self):
        cfg=json.loads((ROOT/'config.example.json').read_text());cfg.update(seed_boards=[],remote_queries=[],search_queries_per_track=1,followup_queries=0,max_board_checks=0,ai_enabled=False,disabled_sources=['Y Combinator','Hacker News','Hacker News / hiring stories','Hacker News / Launch HN','GitHub public issues','Jobicy','Remote OK','Arbeitnow','We Work Remotely','Remotive','Himalayas']);s=Store(':memory:');calls=[]
        def handler(r):
            calls.append(r)
            if r.url.port==8088:return httpx.Response(200,json={'results':[] if r.url.params.get('time_range') else [{'title':'AI Engineer India','url':'https://example.com/other','content':'Hiring Python TypeScript Next.js remote in India'}]})
            return httpx.Response(200,text=FUND if 'techcrunch' in r.url.host or 'inc42' in r.url.host else RSS)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            e=Engine(s,c,cfg,{'salaryTargetINRAnnual':1800000,'portfolio':'https://example.com'},dry=True);await e.discover();e.add_boards(e.raw)
            self.assertGreaterEqual(len(e.raw),len(RSS_FEEDS));self.assertGreaterEqual(e.stats['freshness fallbacks'],1);self.assertEqual(s.get('cursor_jobs'),1);self.assertEqual(len(s.boards(10)),1)
    async def test_cursor_partial_budget(self):
        cfg=json.loads((ROOT/'config.example.json').read_text());cfg['scan_budget_seconds']=1;s=Store(':memory:')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:self.fail('unexpected call'))) as c:
            e=Engine(s,c,cfg,{},dry=True);await e.search_track(['a','b'],'job',5,'jobs');self.assertEqual(s.get('cursor_jobs'),5)
