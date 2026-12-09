import asyncio, json, unittest, copy
from pathlib import Path
from datetime import datetime,timezone
import httpx
from radar.models import Lead,url_clean
from radar.scoring import score_job,score_funding,has,scam_flags, salary_status
from radar.sources import parse_feed, discover_board, board_jobs, hn_jobs, JOB_QUERIES,FUNDING_QUERIES
from radar.store import Store
from radar.engine import Engine,rotate
from radar.net import Network

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime.now(timezone.utc).isoformat()

def good(**kwargs):
    defaults=dict(title='Founding AI Engineer',url='https://example.com/jobs/1',source='Jobicy',company='Example',description='Build with Python FastAPI TypeScript Next.js RAG OpenAI PostgreSQL. Remote in India.',location='India',posted=NOW,salary='INR 20-25 LPA')
    defaults.update(kwargs);return Lead(**defaults)

class TestScoring(unittest.TestCase):
    def test_good(self):
        j=good();self.assertEqual(score_job(j),'ok');self.assertGreaterEqual(j.score,85);self.assertEqual(j.pay_status,'meets target (stated INR)')
    def test_canonical(self):
        for title in ['Staff Software Engineer for Identity Management (Go/Golang)','Software Engineer - Python/Golang - Kubernetes','Software Engineer - Cross-platform C++ - Multipass','Software Engineer, Ceph & Distributed Storage','Software Engineer, Automotive and Industrial Architecture','Software Developer in Observability']:
            self.assertNotEqual(score_job(good(title=title)),'ok',title)
    def test_word_boundary(self):self.assertFalse(has('rag','storage'));self.assertFalse(has('intern','international'))
    def test_restriction(self):self.assertEqual(score_job(good(description='Python. Remote worldwide. US only.')),'location')
    def test_scam(self):self.assertEqual(score_job(good(description='You must pay a registration fee. Python')),'scam_or_closed')
    def test_warning(self):self.assertEqual(scam_flags('We will never ask you to pay a registration fee.'),[])
    def test_unknown(self):
        j=good(salary='',location='',description='Python FastAPI TypeScript RAG');score_job(j);self.assertLess(j.score,90);self.assertEqual(j.pay_status,'unknown')
    def test_monthly(self):self.assertEqual(salary_status(good(salary='INR 150000 per month'),1800000)[0],'meets target (stated INR)')
    def test_funding(self):
        j=good(title='AI startup raises seed funding',kind='funding');self.assertEqual(score_funding(j),'ok');self.assertTrue(j.funding_status.startswith('reported'))
        j=good(title='AI startup raising pre-seed funding',kind='funding');self.assertEqual(score_funding(j),'ok');self.assertIn('not secured',j.funding_status)
    def test_closed(self):self.assertEqual(score_job(good(description='This position is closed.')),'scam_or_closed')
    def test_salary_low(self):self.assertEqual(score_job(good(title='Backend Engineer',salary='INR 8 LPA')),'low_salary')
    def test_job_seeker(self):self.assertEqual(score_job(good(title='Software engineer looking for a job')),'unrelated')

class TestSources(unittest.TestCase):
    def test_feeds(self):
        fixtures={
        'Jobicy':{'jobs':[{'jobTitle':'AI Engineer','url':'https://jobicy.com/jobs/1','companyName':'A','jobDescription':'Python'}]},
        'Remote OK':[{'legal':'attribution'},{'position':'AI Engineer','url':'https://remoteok.com/remote-jobs/1','company':'A'}],
        'Arbeitnow':{'data':[{'title':'AI Engineer','url':'https://www.arbeitnow.com/jobs/a','company_name':'A','remote':True}]},
        'Remotive':{'jobs':[{'title':'AI Engineer','url':'https://remotive.com/jobs/a','company_name':'A'}]},
        'Himalayas':{'jobs':[{'title':'AI Engineer','applicationLink':'https://himalayas.app/jobs/a','companyName':'A'}]},
        'We Work Remotely':'<rss><channel><item><title>AI Engineer</title><link>https://weworkremotely.com/jobs/a</link><description>Python</description></item></channel></rss>'}
        for name,d in fixtures.items():self.assertEqual(len(parse_feed(name,d)),1,name)
    def test_boards(self):
        self.assertEqual(discover_board('https://jobs.ashbyhq.com/acme/123'),('ashby','acme'));self.assertIsNone(discover_board('https://jobs.ashbyhq.com.evil.test/acme'))
    def test_rotation(self):
        for queries in (JOB_QUERIES,FUNDING_QUERIES):self.assertEqual(set(sum([rotate(queries,i,10) for i in range(0,len(queries),10)],[])),set(queries))
    def test_url(self):self.assertEqual(url_clean('https://example.com/jobs/1?utm_source=x#test'),'https://example.com/jobs/1')

class TestStore(unittest.TestCase):
    def test_delivery(self):
        s=Store(':memory:');j=good();s.save(j);self.assertFalse(s.seen(j));s.delivered(j);self.assertTrue(s.seen(j));self.assertEqual(s.count('job'),1);self.assertTrue(s.seen(good(url='https://other.example/jobs/1')))
    def test_board(self):
        s=Store(':memory:');s.add_board('ashby','acme');self.assertEqual(len(s.boards(10)),1);s.mark_board('ashby','acme');self.assertEqual(len(s.boards(10)),0)

class TestIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_engine(self):
        cfg=json.loads((ROOT/'config.example.json').read_text());cfg.update(convert_currency=False,expanded_sources=False,search_queries_per_track=1,followup_queries=2,max_ai_reviews=2,seed_boards=['https://jobs.ashbyhq.com/acme']);profile=json.loads((ROOT/'profile.example.json').read_text());store=Store(':memory:');sent=[]
        def handler(req):
            u=str(req.url); host=req.url.host
            if host=='jobicy.com':return httpx.Response(200,json={'jobs':[{'jobTitle':'Founding AI Engineer','url':'https://jobicy.com/jobs/123','companyName':'Startup A','jobDescription':'Python FastAPI TypeScript Next.js RAG remote in India','jobGeo':'India','salaryMin':2000000,'salaryMax':2500000,'salaryCurrency':'INR','salaryPeriod':'annual','pubDate':NOW}]})
            if host=='remoteok.com':return httpx.Response(200,json=[{'legal':'meta'}])
            if host=='www.arbeitnow.com':return httpx.Response(200,json={'data':[]})
            if host=='weworkremotely.com':return httpx.Response(200,text='<rss><channel/></rss>')
            if host=='remotive.com':return httpx.Response(503)
            if host=='himalayas.app':return httpx.Response(200,json={'jobs':[]})
            if host=='hn.algolia.com':
                if '/items/' in u:return httpx.Response(200,json={'children':[{'id':23,'text':'Acme | Backend Engineer | India<p>Python FastAPI Next.js PostgreSQL. Remote in India.','created_at':NOW}]})
                return httpx.Response(200,json={'hits':[{'title':'Ask HN: Who is hiring?','objectID':'123'}]})
            if host=='api.ashbyhq.com':return httpx.Response(200,json={'jobs':[{'title':'Founding AI Engineer','jobUrl':'https://jobs.ashbyhq.com/acme/abc','descriptionPlain':'Python FastAPI TypeScript RAG remote in India. Salary: INR 21 LPA','location':'India','publishedAt':NOW}]})
            if req.url.port==8088:return httpx.Response(200,json={'results':[{'url':'https://news.example/seed','title':'AI startup raises seed funding in India','content':'Hiring founding engineer','publishedDate':NOW}]})
            if req.url.port==11434:return httpx.Response(200,json={'message':{'content':'{"assessment":"Relevant Python experience", "gap":"Verify eligibility"}'}})
            if host=='api.telegram.org':sent.append(json.loads(req.content));return httpx.Response(200,json={'ok':True})
            return httpx.Response(404)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            e=Engine(store,c,cfg,profile,'fake:token');r=await e.run()
            self.assertGreaterEqual(r['raw_records'],4);self.assertGreaterEqual(r['qualified_jobs'],2);self.assertGreaterEqual(r['qualified_startups'],1);self.assertGreaterEqual(r['delivered'],3);self.assertGreaterEqual(r['sources']['AI reviewed'],1);self.assertTrue(any('Remotive' in w for w in r['warnings']));self.assertEqual(len(sent),r['delivered']+1);self.assertGreater(store.count('job'),0)
    async def test_failed_telegram(self):
        cfg=json.loads((ROOT/'config.example.json').read_text());s=Store(':memory:')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(400,json={'ok':False}))) as c:
            e=Engine(s,c,cfg,{},'fake:token');self.assertFalse(await e.send('test'));self.assertEqual(s.count('job'),0)
    async def test_dry(self):
        cfg=json.loads((ROOT/'config.example.json').read_text())
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: self.fail('Unexpected network'))) as c:
            e=Engine(Store(':memory:'),c,cfg,{},'fake:token',dry=True);self.assertFalse(await e.send('test'))

if __name__=='__main__':unittest.main()
