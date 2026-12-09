from .models import Lead,text,date_iso,url_clean
from urllib.parse import urlsplit
import re, asyncio, xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from .expanded import EXTRA_JOB, EXTRA_FUNDING

FEEDS={
 'Jobicy':('https://jobicy.com/api/jobs?count=20&industry=engineering',2),
 'Remote OK':('https://remoteok.com/api',2),
 'Arbeitnow':('https://www.arbeitnow.com/api/job-board-api',2),
 'We Work Remotely':('https://weworkremotely.com/remote-jobs.rss',2),
 'Remotive':('https://remotive.com/api/remote-jobs?category=software-dev',6),
 'Himalayas':('https://himalayas.app/jobs/api',2),
}
HN='https://hn.algolia.com/api/v1'

def amount(row,low,high,currency='',period=''):
    a,b=row.get(low),row.get(high)
    if not a and not b:return ''
    return ' '.join(str(x) for x in [currency,a or '',('– '+str(b)) if b and b!=a else '',period] if x)

def parse_feed(name,data):
    if name=='We Work Remotely':
        if re.search(r'<!DOCTYPE|<!ENTITY',data,re.I):raise ValueError('unsafe XML')
        return [Lead(text(x.findtext('title')),url_clean(x.findtext('link')),name,company=text(x.findtext('company')),description=text(x.findtext('description')),location=text(x.findtext('region')),posted=date_iso(x.findtext('pubDate'))) for x in ET.fromstring(data).findall('.//item') if url_clean(x.findtext('link'))]
    if name=='Remote OK':rows=data
    elif name=='Arbeitnow':rows=data['data']
    else:rows=data['jobs']
    if not isinstance(rows,list):raise ValueError('expected job array')
    out=[]
    for r in rows:
        if not isinstance(r,dict):continue
        if name=='Jobicy':
            j=Lead(text(r.get('jobTitle')),url_clean(r.get('url')),name,text(r.get('companyName')),text(r.get('jobDescription') or r.get('jobExcerpt')),text(r.get('jobGeo')),date_iso(r.get('pubDate')),amount(r,'salaryMin','salaryMax',r.get('salaryCurrency'),r.get('salaryPeriod')))
        elif name=='Remote OK':
            j=Lead(text(r.get('position')),url_clean(r.get('url')),name,text(r.get('company')),text(r.get('description')),text(r.get('location')),date_iso(r.get('date')),amount(r,'salary_min','salary_max','currency/period not specified'))
        elif name=='Arbeitnow':
            j=Lead(text(r.get('title')),url_clean(r.get('url')),name,text(r.get('company_name')),text(r.get('description')),text(r.get('location')),date_iso(r.get('created_at')))
            if r.get('remote'):j.location+=' | remote (country not confirmed)'
        elif name=='Remotive':
            j=Lead(text(r.get('title')),url_clean(r.get('url')),name,text(r.get('company_name')),text(r.get('description')),text(r.get('candidate_required_location')),date_iso(r.get('publication_date')),text(r.get('salary')))
        else:
            j=Lead(text(r.get('title')),url_clean(r.get('applicationLink') or r.get('url')),name,text(r.get('companyName')),text(r.get('description')),text(r.get('locationRestrictions')),date_iso(r.get('pubDate')),amount(r,'minSalary','maxSalary',r.get('currency'),'period not specified'))
        if j.title and j.url:out.append(j)
    return out

async def hn_jobs(net):
    d=await net.get(HN+'/search_by_date',{'tags':'story,author_whoishiring','query':'who is hiring','hitsPerPage':5})
    hits=[h for h in d['hits'] if re.search(r'who is hiring',h.get('title') or '',re.I) and h.get('objectID')]
    if not hits:raise ValueError('no monthly hiring thread found')
    # Top-level employer comments only; replies are not vacancy listings.
    data=await net.get(HN+'/items/'+str(hits[0]['objectID']))
    out=[]
    for x in data.get('children',[]):
        desc=text(x.get('text'));i=x.get('id')
        if not desc or not i:continue
        raw=x.get('text') or ''; first=text(re.split(r'<p>|<br\s*/?>|\n',raw,maxsplit=1)[0])[:260]
        parts=[s.strip() for s in first.split('|')]; company=parts[0] if len(parts)>1 and len(parts[0])<100 else ''
        title=next((s for s in parts[1:] if re.search(r'engineer|developer|intern|technical|full.stack',s,re.I)),first[:180])
        l=Lead(title,f'https://news.ycombinator.com/item?id={i}','Hacker News',company,desc,first,date_iso(x.get('created_at') or x.get('created_at_i')),origin='forum')
        for a in BeautifulSoup(raw,'html.parser').find_all('a',href=True)[:40]:
            u=url_clean(a['href'])
            if u:l.evidence.append({'url':u,'title':text(a.get_text()),'type':'forum post link'})
        out.append(l)
    return out

JOB_QUERIES=[
 'site:linkedin.com/posts "hiring" "founding engineer" remote',
 'site:linkedin.com/posts "we are hiring" "AI engineer" India',
 'site:linkedin.com/posts "send me a DM" "software engineer" remote',
 'site:x.com "hiring" "founding engineer" remote',
 'site:x.com "hiring" "AI engineer" India',
 'site:reddit.com "hiring" "TypeScript" remote India',
 'site:reddit.com "hiring" "AI engineer" remote',
 'site:news.ycombinator.com "hiring" "India" AI engineer',
 'site:github.com "hiring" "founding engineer"',
 'site:indiehackers.com "hiring" engineer remote',
 'site:dev.to "hiring" developer remote',
 'site:discuss.huggingface.co hiring engineer',
 'site:community.openai.com hiring AI engineer',
 'site:community.n8n.io hiring automation developer',
 'site:lobste.rs hiring engineer',
 'site:wellfound.com/jobs founding engineer India',
 'site:ycombinator.com/jobs founding engineer remote India',
 'site:jobs.ashbyhq.com AI engineer remote India',
 'site:jobs.lever.co TypeScript engineer remote India',
 'site:job-boards.greenhouse.io applied AI engineer India',
 'site:cutshort.io AI engineer startup India',
 'site:instahyre.com Node.js engineer startup India',
 'site:hirist.tech AI engineer India',
 'site:naukri.com founding engineer AI India',
 'site:foundit.in AI automation engineer remote India',
 'site:indeed.com founding engineer India remote',
 'site:glassdoor.com AI engineer remote India',
 'site:jobs.a16z.com founding engineer AI remote',
 'site:startup.jobs AI engineer remote India',
 'startup "first engineer" "India" hiring AI',
 'startup hiring "early career" "TypeScript" remote',
 'startup paid software engineer intern remote India AI',
 'AI automation contractor remote startup India hiring',
 'site:producthunt.com founder hiring engineer AI',
 'site:linkedin.com/posts "hiring" "Next.js" remote India',
 'site:linkedin.com/posts "founding team" engineer hiring India',
 'startup "RAG engineer" remote India hiring',
 'startup "FastAPI" "Next.js" engineer remote India hiring',
 'site:weworkremotely.com AI engineer remote',
 'site:jobs.accel.com AI engineer India',
]
FUNDING_QUERIES=[
 'AI startup raised pre-seed funding this month India',
 'AI startup raised seed round this month hiring engineering',
 'AI developer tools startup announces pre-seed funding',
 'AI agents startup raises seed funding hiring',
 'AI automation startup funding India engineering team',
 'site:techcrunch.com AI startup seed funding',
 'site:inc42.com AI startup funding seed',
 'site:entrackr.com AI startup raises funding',
 'site:yourstory.com AI startup seed funding',
 'site:eu-startups.com AI seed funding startup',
 'site:ycombinator.com/companies AI startups latest batch',
 'site:techstars.com accelerator AI startups batch',
 'site:antler.co AI startup cohort India',
 'site:peakxv.com AI startup seed investment',
 'site:a16z.com AI seed investment announcement',
 'site:accel.com AI startup seed investment',
 'site:lightspeedvp.com AI startup seed investment',
 'site:linkedin.com/posts "raised" "pre-seed" AI',
 'site:linkedin.com/posts "raising" "pre-seed" AI startup',
 'site:x.com "raised" "seed" AI startup',
 'site:producthunt.com AI startup launch founder',
 'site:news.ycombinator.com "launch hn" AI startup',
 'site:wellfound.com AI startup founding team',
 'startup "first engineering hire" "seed" AI India',
 'startup "founding engineer" "pre-seed" remote AI',
 'AI startup "accelerator" "cohort" India new',
 'AI SaaS startup "fundraising" founder MVP',
 'AI infrastructure startup "seed round" India',
 'AI voice startup raises seed funding',
 'AI RAG startup raises pre-seed funding',
]

def balanced_queries(queries):
    # Round-robin source families rather than spending the first run on just social networks.
    from collections import deque
    buckets={}
    for q in dict.fromkeys(queries):
        m=re.match(r'site:([^ /]+)',q)
        site=m.group(1) if m else 'general web'
        buckets.setdefault(site,deque()).append(q)
    result=[]
    while buckets:
        for site in list(buckets):
            result.append(buckets[site].popleft())
            if not buckets[site]:del buckets[site]
    return result

JOB_QUERIES = balanced_queries(JOB_QUERIES + EXTRA_JOB)
FUNDING_QUERIES = balanced_queries(FUNDING_QUERIES + EXTRA_FUNDING)

def search_leads(rows,kind):
    out=[]
    for r in rows:
        url=url_clean(r.get('url')); title=text(r.get('title'));desc=text(r.get('content'))
        if title and url:
            out.append(Lead(title,url,'Web / SearXNG',description=desc,posted=date_iso(r.get('publishedDate')),kind=kind,origin='search',evidence=[{'url':url,'title':title,'snippet':desc[:1000],'type':'search snippet'}]))
    return out

def discover_board(url):
    try:
        p=urlsplit(url); host=p.hostname;parts=[x for x in p.path.split('/') if x]
        provider={'boards.greenhouse.io':'greenhouse','job-boards.greenhouse.io':'greenhouse','jobs.lever.co':'lever','jobs.ashbyhq.com':'ashby','jobs.smartrecruiters.com':'smartrecruiters','careers.smartrecruiters.com':'smartrecruiters','apply.workable.com':'workable'}.get(host)
        if provider and parts and re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',parts[0]) and parts[0].lower() not in ('j','jobs','search','careers','job','apply'):return provider,parts[0]
    except ValueError:pass
    return None

async def board_jobs(net,p,s):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',s):raise ValueError('invalid board identifier')
    if p=='greenhouse':url=f'https://boards-api.greenhouse.io/v1/boards/{s}/jobs?content=true'
    elif p=='lever':url=f'https://api.lever.co/v0/postings/{s}?mode=json'
    elif p=='ashby':url=f'https://api.ashbyhq.com/posting-api/job-board/{s}?includeCompensation=true'
    elif p=='workable':url=f'https://www.workable.com/api/accounts/{s}?details=true'
    elif p=='smartrecruiters':url=f'https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100'
    else:raise ValueError('unknown board provider')
    data=await net.get(url); rows=data if p=='lever' else data['content' if p=='smartrecruiters' else 'jobs'];out=[]
    if not isinstance(rows,list):raise ValueError('expected board job array')
    detail_budget=3
    for r in rows:
        if p=='greenhouse':j=Lead(text(r.get('title')),url_clean(r.get('absolute_url')),p,s,text(r.get('content')),text(r.get('location')),date_iso(r.get('updated_at')),origin='ats')
        elif p=='lever':j=Lead(text(r.get('text')),url_clean(r.get('hostedUrl')),p,s,text(r.get('descriptionPlain') or r.get('description'))+' '+text(r.get('lists')),text(r.get('categories',{}).get('location'))+' '+text(r.get('workplaceType')),date_iso(r.get('createdAt')),text(r.get('salaryRange')),origin='ats')
        elif p=='workable':
            if r.get('state') and r['state']!='published':continue
            loc=r.get('location') or {}; loc_text=text(loc)
            if isinstance(loc,dict) and loc.get('telecommuting'):loc_text+=' remote (country not confirmed)'
            j=Lead(text(r.get('title')),url_clean(r.get('url') or r.get('shortlink')),p,s,text(r.get('full_description') or r.get('description'))+' '+text(r.get('requirements')),loc_text,date_iso(r.get('published_on')),origin='ats')
        elif p=='smartrecruiters':
            title=text(r.get('name'));loc=r.get('location') or {};pid=str(r.get('id') or '')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid):continue
            detail={}
            # Only fetch relevant public posting details, bounded per board.
            if detail_budget and re.search(r'engineer|developer|intern|programmer',title,re.I) and not re.search(r'senior|staff|principal|director|manager',title,re.I):
                detail_budget-=1
                try:detail=await net.get(f'https://api.smartrecruiters.com/v1/companies/{s}/postings/{pid}')
                except Exception as exc:
                    import logging
                    logging.getLogger('radar').warning('SmartRecruiters public posting detail unavailable: %s/%s: %s',s,pid,exc)
            j=Lead(title,url_clean(detail.get('postingUrl') or r.get('postingUrl') or f'https://jobs.smartrecruiters.com/{s}/{pid}'),p,text(r.get('company',{}).get('name')) or s,text(detail.get('jobAd',{}).get('sections',{})),text(loc)+(' remote (country not confirmed)' if isinstance(loc,dict) and loc.get('remote') else ''),date_iso(r.get('releasedDate')),origin='ats' if detail else 'search')
        else:j=Lead(text(r.get('title')),url_clean(r.get('jobUrl')),p,s,text(r.get('descriptionPlain') or r.get('descriptionHtml')),text(r.get('location'))+' '+text(r.get('workplaceType')),date_iso(r.get('publishedAt')),text(r.get('compensation')),origin='ats')
        if j.title and j.url:out.append(j)
    return out
