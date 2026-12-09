from datetime import datetime, timezone
from html import unescape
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
MIXED_COMPENSATION = re.compile(
    r'\b(?:OTE|CTC|on.target earnings|cost to company|commission|bonus|equity|variable pay|stock options)\b',
    re.I,
)

def amount(row,low,high,currency='',period=''):
    minimum, maximum = row.get(low), row.get(high)
    if not minimum and not maximum:
        return ''
    prefix = 'up to' if not minimum else 'from' if not maximum else ''
    values = str(minimum or maximum)
    if minimum and maximum and minimum != maximum:
        values += f' – {maximum}'
    return ' '.join(str(part) for part in (prefix, currency, values, period) if part)


def feed_date(value):
    if isinstance(value, str) and re.fullmatch(r'\d{10}|\d{13}', value):
        value = int(value)
    return date_iso(value)


def expired(value):
    if not value:
        return False
    now = datetime.now(timezone.utc)
    if isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return value < now.date().isoformat()
    deadline = feed_date(value)
    return bool(deadline) and datetime.fromisoformat(deadline) <= now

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
            j.employment_type = text(r.get('jobType'))
        elif name=='Remote OK':
            j=Lead(text(r.get('position')),url_clean(r.get('url')),name,text(r.get('company')),text(r.get('description')),text(r.get('location')),date_iso(r.get('date')),amount(r,'salary_min','salary_max','currency/period not specified'))
        elif name=='Arbeitnow':
            j=Lead(text(r.get('title')),url_clean(r.get('url')),name,text(r.get('company_name')),text(r.get('description')),text(r.get('location')),date_iso(r.get('created_at')))
            j.employment_type = text(r.get('job_types'))
            if r.get('remote'):j.location+=' | remote (country not confirmed)'
        elif name=='Remotive':
            j=Lead(text(r.get('title')),url_clean(r.get('url')),name,text(r.get('company_name')),text(r.get('description')),text(r.get('candidate_required_location')),date_iso(r.get('publication_date')),text(r.get('salary')))
            j.employment_type = text(r.get('job_type')).replace('_', ' ')
        else:
            link = r.get('applicationLink') or r.get('url')
            if expired(r.get('expiryDate')) or not url_clean(link):
                continue
            # Himalayas requires retaining the original tracking parameters on the application link.
            location = text(r.get('locationRestrictions'))
            zones = r.get('timezoneRestrictions') or []
            if zones and 5.5 not in zones and '5.5' not in zones:
                location = 'Remote (timezone limits outside IST)'
            elif not location:
                location = 'Remote (India timezone included)' if zones else 'Worldwide'
            j = Lead(
                text(r.get('title')), link, name, text(r.get('companyName')),
                text(r.get('description') or r.get('excerpt')), location, feed_date(r.get('pubDate')),
                amount(r, 'minSalary', 'maxSalary', r.get('currency'), r.get('salaryPeriod')),
                employment_type=text(r.get('employmentType')),
            )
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

def locations(*places):
    return ' | '.join(dict.fromkeys(filter(None, map(text, places))))


def ashby_place(place):
    if not isinstance(place, dict):
        return text(place)
    address = (place.get('address') or {}).get('postalAddress') or {}
    label = text(place.get('location') or address.get('addressLocality'))
    country = text(address.get('addressCountry'))
    if country and country.lower() not in label.lower():
        return ', '.join(filter(None, (label, country)))
    return label


def ashby_compensation(compensation):
    """Keep mixed compensation usable as context without scoring it as base salary."""
    if not isinstance(compensation, dict):
        return '', text(compensation)
    tiers = compensation.get('compensationTiers') or []
    summaries = [tier.get('tierSummary') for tier in tiers if isinstance(tier, dict)]
    summary = text(compensation.get('compensationTierSummary')
                   or compensation.get('scrapeableCompensationSalarySummary'))
    details = text(summaries).strip()
    components = compensation.get('summaryComponents') or []
    mixed = MIXED_COMPENSATION.search(f'{summary} {details}')
    if (mixed or len(components) != 1 or not isinstance(components[0], dict)
            or components[0].get('compensationType') != 'Salary'):
        return '', details or summary
    base = components[0]
    period = {'1 YEAR': 'annual', '1 MONTH': 'monthly', '1 HOUR': 'hourly'}.get(base.get('interval'))
    pay = amount(base, 'minValue', 'maxValue', base.get('currencyCode'), period)
    return pay, '' if pay else summary


def lever_job(row, company):
    categories = row.get('categories') or {}
    place = locations(categories.get('location'), *(categories.get('allLocations') or []))
    if row.get('country') == 'IN' and not re.search(r'\bindia\b', place, re.I):
        place = locations(place, 'India')
    place = locations(place, row.get('workplaceType'))
    pay_details = text(row.get('salaryDescriptionPlain') or row.get('salaryDescription'))
    description = text([
        row.get('descriptionPlain') or row.get('description'), row.get('lists'),
        pay_details, row.get('additionalPlain') or row.get('additional'),
    ]).strip()
    salary = row.get('salaryRange') or {}
    if isinstance(salary, dict):
        period = {
            'per-year-salary': 'annual', 'per-month-salary': 'monthly',
            'per-hour-wage': 'hourly', 'per-week-salary': 'weekly',
        }.get(salary.get('interval'), salary.get('interval'))
        salary = amount(salary, 'min', 'max', salary.get('currency'), period)
        if salary and MIXED_COMPENSATION.search(pay_details):
            salary += ' (verify base and variable pay)'
    return Lead(
        text(row.get('text')), url_clean(row.get('hostedUrl') or row.get('applyUrl')),
        'lever', company, description, place, date_iso(row.get('createdAt')), text(salary),
        origin='ats', employment_type=text(categories.get('commitment')),
    )


def workable_place(row):
    # The public widget uses "state" for a region. Older responses nest location details.
    primary = row.get('location') or {}
    places = row.get('locations') or [primary or row]
    labels = []
    for place in places:
        if isinstance(place, dict):
            label = ', '.join(filter(None, (text(place.get(key)) for key in ('city', 'region', 'country'))))
            labels.append(label)
        else:
            labels.append(text(place))
    if row.get('telecommuting') or (isinstance(primary, dict) and primary.get('telecommuting')):
        labels.append('remote')
    return locations(*labels)


async def board_jobs(net,p,s):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',s):raise ValueError('invalid board identifier')
    if p=='greenhouse':url=f'https://boards-api.greenhouse.io/v1/boards/{s}/jobs?content=true'
    elif p=='lever':url=f'https://api.lever.co/v0/postings/{s}?mode=json'
    elif p=='ashby':url=f'https://api.ashbyhq.com/posting-api/job-board/{s}?includeCompensation=true'
    elif p=='workable':url=f'https://apply.workable.com/api/v1/widget/accounts/{s}?details=true'
    elif p=='smartrecruiters':url=f'https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100'
    else:raise ValueError('unknown board provider')
    data=await net.get(url); rows=data if p=='lever' else data['content' if p=='smartrecruiters' else 'jobs'];out=[]
    if not isinstance(rows,list):raise ValueError('expected board job array')
    detail_budget=3
    for r in rows:
        if not isinstance(r, dict):
            continue
        if p=='greenhouse':
            if expired(r.get('application_deadline')):
                continue
            j = Lead(
                text(r.get('title')), url_clean(r.get('absolute_url')), p,
                text(r.get('company_name')) or s, text(unescape(r.get('content') or '')),
                text(r.get('location')), date_iso(r.get('first_published') or r.get('updated_at')),
                origin='ats', employment_type=text(r.get('employment_type')),
            )
        elif p=='lever':
            j = lever_job(r, s)
        elif p=='workable':
            if text(r.get('state')).lower() in {'closed', 'archived', 'draft', 'unpublished', 'paused', 'expired'}:
                continue
            j = Lead(
                text(r.get('title')), url_clean(r.get('url') or r.get('shortlink') or r.get('application_url')),
                p, s, text([r.get('full_description') or r.get('description'), r.get('requirements')]).strip(),
                workable_place(r), date_iso(r.get('published_on')), origin='ats',
                employment_type=text(r.get('employment_type')),
            )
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
            employment = detail.get('typeOfEmployment') or r.get('typeOfEmployment')
            j.employment_type = text(employment.get('label') if isinstance(employment, dict) else employment)
        else:
            if r.get('isListed') is False:
                continue
            alternatives = [ashby_place(place) for place in r.get('secondaryLocations') or []]
            workplace = r.get('workplaceType') or ('remote' if r.get('isRemote') else '')
            pay, summary = ashby_compensation(r.get('compensation'))
            description = text(r.get('descriptionPlain') or r.get('descriptionHtml'))
            if summary:
                description += f' Compensation details for review: {summary}'
            j = Lead(
                text(r.get('title')), url_clean(r.get('jobUrl') or r.get('applyUrl')), p, s,
                description, locations(ashby_place(r), *alternatives, workplace),
                date_iso(r.get('publishedAt')), pay, origin='ats',
                employment_type=text(r.get('employmentType')),
            )
        if j.title and j.url:out.append(j)
    return out
