"""Public discovery sources: independent of metasearch; no paid keys."""
import re, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from bs4 import BeautifulSoup
from .models import Lead, text, date_iso, url_clean

# Each feed is independently paced and may be disabled in config.
RSS_FEEDS = {
    'Python.org Jobs': ('https://www.python.org/jobs/feed/rss/', 4, 'job'),
    'Remote First Jobs / Python': ('https://remotefirstjobs.com/rss/jobs/python.rss', 2, 'job'),
    'Remote First Jobs / React': ('https://remotefirstjobs.com/rss/jobs/react.rss', 2, 'job'),
    'Remote First Jobs / AI': ('https://remotefirstjobs.com/rss/jobs/ai.rss', 2, 'job'),
    'TechCrunch Venture': ('https://techcrunch.com/category/venture/feed/', 2, 'funding'),
    'TechCrunch Startups': ('https://techcrunch.com/category/startups/feed/', 2, 'funding'),
    'EU-Startups Funding': ('https://www.eu-startups.com/category/fundin/feed/', 2, 'funding'),
    'Inc42 News': ('https://inc42.com/buzz/feed/', 2, 'funding'),
    'Entrackr': ('https://entrackr.com/rss', 2, 'funding'),
    'Crunchbase News': ('https://news.crunchbase.com/feed/', 4, 'funding'),
}

# Additional targeted themes supplement (not replace) the original queries.
EXTRA_JOB = [
 'site:linkedin.com/posts "first engineering hire" AI startup',
 'site:linkedin.com/posts "hiring" "founding AI engineer"',
 'site:linkedin.com/posts "hiring" "early career" TypeScript',
 'site:linkedin.com/posts "hiring" "FastAPI" remote',
 'site:linkedin.com/posts "hiring" "AI automation" India',
 'site:linkedin.com/posts "hiring" "software engineer" "worldwide"',
 'site:linkedin.com/posts "looking for" "technical co-founder" India',
 'site:x.com "first engineer" "hiring" AI',
 'site:x.com "founding engineer" "DM"',
 'site:x.com "hiring" "Next.js" remote',
 'site:x.com "hiring" "LLM engineer"',
 'site:reddit.com/r/forhire "hiring" Python AI remote',
 'site:reddit.com/r/startups "hiring" engineer India',
 'site:reddit.com/r/RemoteJobs AI developer hiring',
 'site:reddit.com/r/developersIndia hiring startup AI',
 'site:reddit.com/r/IndiaJobs AI engineer startup',
 'site:github.com "hiring" "AI engineer" remote',
 'site:discuss.python.org "hiring" engineer',
 'site:forum.djangoproject.com hiring Python remote',
 'site:community.vercel.com hiring Next.js developer',
 'site:community.make.com hiring automation engineer',
 'site:community.n8n.io "hiring" freelance AI automation',
 'site:discuss.huggingface.co "hiring" LLM engineer',
 'site:news.ycombinator.com "founding engineer" "remote"',
 'site:news.ycombinator.com "who is hiring" "India" TypeScript',
 'site:ycombinator.com/jobs "first" "engineer" AI',
 'site:workatastartup.com AI engineer remote India',
 'site:wellfound.com/jobs "founding" "AI" remote',
 'site:wellfound.com/jobs "software engineer" "India" seed',
 'site:jobs.ashbyhq.com "founding engineer" "remote"',
 'site:jobs.ashbyhq.com "AI engineer" "India"',
 'site:jobs.lever.co "founding engineer" AI remote',
 'site:boards.greenhouse.io "AI engineer" India',
 'site:job-boards.greenhouse.io "software engineer" "India" Python',
 'site:jobs.smartrecruiters.com AI engineer India',
 'site:apply.workable.com AI engineer remote India',
 'site:jobs.ashbyhq.com "AI product engineer"',
 'site:jobs.lever.co "Next.js" "India"',
 'site:jobs.a16z.com "first engineer"',
 'site:jobs.accel.com "founding engineer"',
 'site:jobs.lsvp.com AI engineer startup',
 'site:jobs.bessemer.com AI engineer remote',
 'site:jobs.generalcatalyst.com AI engineer remote',
 'site:jobs.khoslaventures.com founding engineer',
 'site:jobs.techstars.com engineer remote',
 'site:jobs.antler.co founding engineer India',
 'site:remoteok.com AI engineer remote India',
 'site:himalayas.app/jobs AI engineer India',
 'site:remotive.com remote LLM engineer',
 'site:remotefirstjobs.com AI engineer India',
 'site:otta.com AI engineer remote',
 'site:welcome-to-the-jungle.com AI engineer startup',
 'site:linkedin.com/jobs "founding engineer" India',
 'site:cutshort.io "founding engineer" AI',
 'site:instahyre.com AI backend startup',
 'site:unstop.com AI software engineer remote internship',
 'site:internshala.com AI developer internship remote paid',
 'site:wellfound.com/jobs AI engineer internship India',
 '"founding engineer" "equity" "India" AI startup',
 '"first technical hire" startup AI remote',
 '"employee number" "engineer" startup AI hiring',
 '"engineer #1" startup hiring AI',
 '"founding full stack engineer" India remote',
 '"AI product engineer" startup remote India',
 '"applied AI engineer" early career remote India',
 '"LLM engineer" junior India startup',
 '"RAG" "engineer" "India" startup hiring',
 '"voice AI" engineer remote India startup',
 '"AI agents" engineer hiring India remote',
 '"AI automation" developer contract India remote',
 '"Node.js" "Fastify" engineer startup remote India',
 '"Next.js" "Prisma" developer startup India remote',
 '"Python" "FastAPI" engineer startup India remote',
 '"technical co-founder" "salary" AI India',
 '"founding engineer" "pre-seed" India equity',
 '"founding engineer" "seed funded" remote AI',
]
EXTRA_FUNDING = [
 'site:techcrunch.com "pre-seed" AI startup raises',
 'site:techcrunch.com "seed round" developer tools',
 'site:news.crunchbase.com AI startup seed funding',
 'site:sifted.eu AI startup pre-seed raises',
 'site:tech.eu AI startup seed funding',
 'site:techfundingnews.com AI startup seed funding',
 'site:thenextweb.com AI startup seed investment',
 'site:venturebeat.com AI startup seed funding',
 'site:inc42.com "pre-seed" AI raises',
 'site:entrackr.com "seed" AI startup raises',
 'site:yourstory.com AI startup raises pre-seed',
 'site:economictimes.indiatimes.com tech startup AI seed funding',
 'site:vccircle.com AI startup pre-seed funding',
 'site:techinasia.com AI startup seed funding',
 'site:dealstreetasia.com AI startup seed funding India',
 'site:ycombinator.com/companies "AI" "2026"',
 'site:ycombinator.com/blog demo day batch startup',
 'site:techstars.com "class" AI accelerator startups',
 'site:antler.co "residency" AI India startups',
 'site:500.co accelerator AI startup batch',
 'site:startupschool.org founder AI startup hiring',
 'site:peakxv.com surge cohort AI startup',
 'site:accel.com atoms AI startup India cohort',
 'site:lightspeedvp.com AI startup pre-seed investment',
 'site:sequoiacap.com AI seed investment startup',
 'site:a16z.com "investing in" AI startup seed',
 'site:bvp.com AI startup seed investment',
 'site:generalcatalyst.com AI startup seed investment',
 'site:firstround.com seed AI startup investment',
 'site:seedcamp.com AI startup investment',
 'site:pointnine.com AI startup seed investment',
 'site:blume.vc AI startup seed funding',
 'site:3one4capital.com AI startup investment',
 'site:elevationcapital.com AI startup investment',
 'site:nexusvp.com AI startup seed investment',
 'site:linkedin.com/posts "closed our" "seed round" AI',
 'site:linkedin.com/posts "excited to announce" "pre-seed" AI',
 'site:linkedin.com/posts "raising our" "pre-seed" AI',
 'site:linkedin.com/posts "stealth" "founding team" AI',
 'site:x.com "raised our" "seed" AI',
 'site:x.com "raising" "pre-seed" AI founder',
 'site:x.com "emerging from stealth" AI startup',
 'site:news.ycombinator.com "Launch HN" AI agent',
 'site:news.ycombinator.com "Show HN" AI developer tools startup',
 'site:producthunt.com/products AI agent automation launch founder',
 'site:indiehackers.com AI SaaS founder launch',
 'site:f6s.com AI accelerator startup India',
 'AI startup emerges from stealth seed funding',
 'AI startup closes pre-seed round hiring engineers',
 'AI infrastructure startup first engineering hire funding',
 'AI voice startup seed round founding team',
 'AI coding tools startup pre-seed investment',
 'AI document intelligence startup seed funding',
 'AI developer productivity startup seed funding',
 'AI workflow automation startup pre-seed India',
 'AI agent startup accelerator demo day founders',
 'AI SaaS startup angel funding India founder',
 'AI startup "actively fundraising" "hiring" founder',
 'AI startup "seeking investment" MVP founder',
 'AI startup "first engineer" "recently raised"',
]

def parse_rss(name, data, kind):
    # No external entity resolution; reject DTDs and excessively large input.
    if len(data)>12_000_000 or re.search(r'<!DOCTYPE|<!ENTITY', data, re.I):
        raise ValueError('unsafe or oversized XML')
    root=ET.fromstring(data)
    def tag(x): return x.tag.rsplit('}',1)[-1]
    def field(x,*names):
        for name in names:
            for child in x:
                if tag(child)==name:
                    if name=='link' and child.get('href'):
                        if child.get('rel','alternate')=='alternate':return child.get('href')
                    elif child.text:return child.text
        return ''
    if tag(root) not in ('rss','RDF','feed'):raise ValueError('not RSS or Atom')
    out=[]
    for item in (x for x in root.iter() if tag(x) in ('item','entry')):
        title=text(field(item,'title'));link=url_clean(field(item,'link'));body=field(item,'encoded','content','description','summary')
        if not title or not link:continue
        desc=text(body)[:24000];company=text(field(item,'company','companyName'))
        if kind=='job' and name.startswith('Remote First Jobs') and ' at ' in title:
            title,company=title.rsplit(' at ',1)
        l=Lead(title,link,name,company,desc,text(field(item,'region','location')),date_iso(field(item,'pubDate','published','date','updated')),kind=kind,origin='rss',evidence=[{'url':link,'title':title,'type':'publisher RSS excerpt','snippet':desc[:900]}])
        # Links are evidence candidates only; never fetch arbitrary URLs from a feed.
        for a in BeautifulSoup(body,'html.parser').find_all('a',href=True)[:40]:
            u=url_clean(a['href'])
            if u:l.evidence.append({'url':u,'title':text(a.get_text()),'type':'link in publisher feed'})
        out.append(l)
    return out

async def hn_signals(net, kind):
    query='Launch HN' if kind=='funding' else 'hiring founding engineer'
    data=await net.get('https://hn.algolia.com/api/v1/search_by_date',{'tags':'story','query':query,'numericFilters':f'created_at_i>{int(time.time()-30*86400)}','hitsPerPage':50})
    result=[]
    for h in data['hits']:
        title=text(h.get('title')); oid=str(h.get('objectID',''))
        if not oid.isdigit() or not title:continue
        if kind=='funding' and not re.search(r'\blaunch hn\b',title,re.I):continue
        if kind=='job' and not re.search(r'\bhiring\b|\bfounding engineer\b',title,re.I):continue
        desc=text(h.get('story_text')); url=f'https://news.ycombinator.com/item?id={oid}'
        l=Lead(title,url,'Hacker News / '+('Launch HN' if kind=='funding' else 'hiring stories'),description=desc,posted=date_iso(h.get('created_at') or h.get('created_at_i')),kind=kind,origin='forum')
        for a in BeautifulSoup(h.get('story_text') or '','html.parser').find_all('a',href=True)[:40]:
            u=url_clean(a['href'])
            if u:l.evidence.append({'url':u,'title':text(a.get_text()),'type':'forum post link'})
        u=url_clean(h.get('url'))
        if u:l.evidence.append({'url':u,'title':title,'type':'forum submission link'})
        result.append(l)
    return result

async def github_hiring(net):
    # Public issue search only; don't infer employer identity from account names.
    since=(datetime.now(timezone.utc)-timedelta(days=30)).date().isoformat()
    out=[]
    for term in ('"founding engineer"','"hiring" "AI engineer"'):
        data=await net.get('https://api.github.com/search/issues',{'q':f'{term} in:title is:issue is:open created:>={since}','sort':'created','order':'desc','per_page':30})
        for item in data['items']:
            title=text(item.get('title'));url=url_clean(item.get('html_url'));desc=text(item.get('body'))
            if not title or not url or not re.search(r'\bhiring\b|\bapply\b|\bjoin our\b|\bwe.re looking for\b',title+' '+desc,re.I):continue
            out.append(Lead(title,url,'GitHub public issues',description=desc[:18000],posted=date_iso(item.get('created_at')),origin='forum'))
    return out
