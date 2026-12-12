import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from .pay import salary_status, is_intern

SKILLS={
 'TypeScript':r'typescript','JavaScript':r'javascript','Python':r'python','SQL':r'sql','Node.js':r'node(?:\.js|js| js)','Fastify':r'fastify','FastAPI':r'fastapi','REST':r'rest(?:ful)? api[s]?','Prisma':r'prisma','PostgreSQL':r'postgres(?:ql)?','MongoDB':r'mongodb','Redis':r'redis','OpenAI API':r'openai','Anthropic API':r'anthropic','embeddings':r'embeddings?','Chroma':r'chroma(?:db)?','RAG':r'rag|retrieval.augmented generation','React':r'react(?:\.js|js)?','Next.js':r'next(?:\.js|js| js)','Tailwind':r'tailwind','Docker':r'docker','GitHub Actions':r'github actions','Jest':r'jest','Vercel':r'vercel','AWS':r'aws','WebSockets':r'websockets?','ElevenLabs':r'elevenlabs','Stripe':r'stripe','LLM':r'llms?|large language models?'
}
def has(pattern,t):return bool(re.search(r'(?<![\w])(?:'+pattern+r')(?![\w])',t,re.I))
def scam_flags(t):
    patterns={
      'upfront payment request':r'(?:pay|deposit|send|transfer)\s+(?:an?\s+|the\s+|a refundable\s+)?(?:upfront|registration|processing|security|application|training|equipment|joining)\s+(?:fee|deposit|payment)|(?:registration|training|equipment|application|joining) fee\s+(?:required|mandatory|must be paid)',
      'credential request':r'(?:send|provide|share|submit)\s+(?:us\s+)?(?:your\s+)?(?:otp|bank password|bank login|seed phrase|private key)',
      'task or recharge scheme':r'(?:recharge|deposit funds|crypto deposit)\s+(?:to|before)\s+(?:unlock|start|receive|complete|withdraw)|(?:paid tasks|task commission).{0,40}(?:deposit|recharge)',
      'financial transfer request':r'(?:use your bank account|receive and forward money|buy gift cards|cash a check and send)',
      'closed vacancy':r'(?:position|job|vacancy|applications) (?:is |are |has been )?(?:closed|no longer accepting|filled)|no longer hiring for this role',
    }
    # Avoid rejecting an employer merely for warning applicants about scams.
    t=re.sub(r'(?:never|do not|don.t|will not|won.t)\s+(?:ask you to\s+)?(?:pay|send|provide|share|charge)[^.!?;]{0,120}', '',t,flags=re.I)
    return [name for name,p in patterns.items() if re.search(p,t,re.I)]

def age_days(posted):
    try:return (datetime.now(timezone.utc)-datetime.fromisoformat(posted)).total_seconds()/86400
    except (ValueError,TypeError):return None

def eligibility(l):
    loc=l.location.lower();desc=l.description.lower(); t=loc+' '+desc
    # Explicit restriction overrides general worldwide marketing text.
    excluded=r'\b(?:us|u\.s\.|usa|united states|canada|uk|united kingdom|eu|europe|australia|germany)\s*(?:only|candidates only|residents only)|\b(?:only|must (?:be based|reside|live))\s+(?:in\s+)?(?:the\s+)?(?:us|usa|united states|canada|uk|europe|eu|germany)\b|\b(?:us|united states|canadian|uk)\s+work authorization required|\bnot (?:open|available) to (?:candidates (?:in|from) )?india\b'
    if re.search(excluded,t):return 'restricted'
    india = has('india|pune|bengaluru|bangalore|mumbai|delhi|hyderabad|chennai|gurugram|gurgaon|noida|ahmedabad|kolkata|maharashtra|karnataka|kerala|jaipur|kochi|indore', loc)
    if not india and has('onsite|on.site|hybrid|us|usa|united states|canada|uk|united kingdom|emea|europe|eu|australia|germany|latam|north america', loc):
        return 'restricted'
    if india or re.search(r'\b(?:remote|based|candidates|hiring)\s+(?:in|from|within)\s+india\b|\bindia\s+(?:remote|only)\b',desc):return 'India listed; confirm terms'
    if has('worldwide|anywhere|global remote|remote worldwide',loc) or re.search(r'\bremote (?:from )?(?:anywhere|worldwide)\b',desc):return 'worldwide stated; confirm India'
    if loc and re.fullmatch(r'(?:remote\s*[-:|,]?\s*)?(?:united states|usa|us|canada|europe|eu|uk|united kingdom|germany|australia)(?:\s*\(remote\))?',loc.strip()):return 'restricted'
    if re.search(r'\b(?:montreal|toronto|san francisco|new york|london)\s*(?:based|preferred)\b|\b(?:canada|canadian|us) candidates preferred\b',t):return 'location preference; verify'
    if has('remote|distributed',t):return 'remote stated; country unknown'
    return 'unknown'

def matched_skills(profile, text):
    patterns = {name.casefold(): pattern for name, pattern in SKILLS.items()}
    skills = profile.get("skills", list(SKILLS))
    return [name for name in dict.fromkeys(skills) if name.strip()
            and has(patterns.get(name.casefold(), re.escape(name)), text)]


def target_match(profile, title):
    def normalize(value):
        return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    normalized = normalize(title)
    return any(normalize(role) and has(re.escape(normalize(role)), normalized)
               for role in profile.get("target", []))


def wrong_cohort(description, year):
    if not year:
        return False
    match = re.search(
        r"\b(?:graduating (?:batch(?:es)?|in)|class of|graduation year|batch of|graduates? (?:in|of))"
        r"\s*[:\-]?\s*(20\d\d)(?:\s*(?:to|through|or|and|[-–/,&])\s*(20\d\d))?",
        description, re.I)
    return bool(match and not int(match[1]) <= int(year) <= int(match[2] or match[1]))


def score_job(l, target=1800000, *, profile=None, rates=None):
    profile = profile or {}
    l.flags = scam_flags(l.title + ' ' + l.description)
    l.reasons = []
    l.score = 0
    l.review_reason = ""
    l.monthly_inr = None
    l.minimum_inr = 0
    title = l.title.lower()
    alltext = title + ' ' + l.description
    l.skills = matched_skills(profile, alltext)
    relevant_title = target_match(profile, title)
    if l.flags:return 'scam_or_closed'
    if has('staff|principal|senior|sr|director|architect|head of engineering|engineering manager|vice president|vp|distinguished|tech lead',title):return 'senior'
    if re.search(r'\b(?:minimum|at least|required|must have)\s*(?:of\s*)?(?:[5-9]|1[0-9])\+?\s*years|\b(?:[5-9]|1[0-9])\+\s*years (?:of )?(?:professional|commercial|software|engineering|experience)',l.description,re.I):return 'senior'
    if re.search(r'\b(?:c\+\+|golang|go engineer|kubernetes|ceph|distributed storage|embedded|automotive|industrial architecture|observability|identity management|ios|android|sap|salesforce|devops|site reliability|sre|firmware|hardware|security engineer|data scientist)\b',title,re.I) or 'c++' in title:return 'unrelated'
    if not relevant_title and not has('engineer|engineering|developer|programmer|full.stack|backend|back.end|front.end|frontend|software|sde|swe|technical co.founder|machine learning|ai intern',title):return 'unrelated'
    if re.search(r'\b(?:seeking work|looking for (?:a job|work)|available for hire|hire me|who wants to be hired|jobs in|jobs near|jobs hiring near|job board|job listings|job openings in)\b',title):return 'unrelated'
    if l.origin=='search' and not re.search(r'\b(?:hiring|apply|join|looking for|vacancy|opening|job|engineer)\b',alltext,re.I):return 'unrelated'
    if l.origin in ('search','forum','rss') and re.search(r'\b(?:interview questions|salary guide|how to become|job search tips|course|bootcamp|resume template|hiring trends|jobs roundup)\b',title,re.I):return 'unrelated'
    if not l.skills and not relevant_title:
        return 'unrelated'
    if wrong_cohort(l.description, profile.get("graduationYear")):
        return 'graduation'
    l.eligibility=eligibility(l)
    if l.eligibility=='restricted':return 'location'
    l.pay_status, pay = salary_status(l, profile.get("salaryTargetINRAnnual", target),
                                      rates, profile.get("internshipMinimumINRMonthly", 50000))
    if l.pay_status.startswith('below target'):
        return 'low_salary'
    tech = min(30, 5 * len(l.skills))
    if relevant_title:
        l.reasons.append('Target role matches profile')
        tech = min(35, tech + 8)
    if has('ai|llm|rag|full.stack|backend|typescript|node|python',title):tech=min(35,tech+8)
    geo={'India listed; confirm terms':25,'worldwide stated; confirm India':18,'remote stated; country unknown':8,'location preference; verify':4}.get(l.eligibility,0)
    founding=15 if has('founding|first engineer|first engineering hire|early engineering',title) else (8 if has('pre.seed|seed.stage|early.stage startup',alltext) else 2)
    exp=10 if is_intern(l) or has('junior|early.career|entry.level|graduate|associate|founding',title) else 5
    age=age_days(l.posted);fresh=5 if age is not None and 0<=age<=7 else (3 if age is not None and age<=30 else 0)
    if age is not None and age>60 and l.origin!='ats':return 'stale'
    # Bonus for first-party or direct feeds over a snippet only; max 100.
    quality=10 if l.origin=='ats' else (8 if l.origin=='feed' else (5 if l.origin in ('forum','rss') else 0))
    l.score=min(100,tech+geo+pay+founding+exp+fresh+quality)
    if l.origin=='search':l.score=min(74,l.score);l.reasons.append('Public search snippet; original vacancy not verified')
    if l.origin=='forum':l.score=min(84,l.score);l.reasons.append('Public forum post; recruiter identity unverified')
    if l.eligibility=='unknown':l.score=min(64,l.score)
    if l.pay_status=='unknown':l.score=min(84,l.score)
    if l.pay_status=='unknown':l.reasons.append('Salary not disclosed')
    l.reasons.extend([f'Skills: {", ".join(l.skills) or "title match only"}',l.eligibility,l.pay_status])
    if not l.pay_status.startswith('meets target'):
        return 'review_pay'
    if not l.eligibility.startswith(('India listed', 'worldwide stated')):
        return 'review_location'
    if l.origin in ('search', 'forum'):
        return 'review_source'
    return 'ok'

def funding_article_date(url):
    """A dated article URL is a fallback age signal, not a verified funding date."""
    try:
        path = urlsplit(url).path
        match = re.search(r"/(20\d{2})/(\d{1,2})/(\d{1,2})(?:/|$)", path)
        if match:
            return datetime(*map(int, match.groups()), tzinfo=timezone.utc).isoformat()
    except ValueError:
        pass
    return ""


def funding_index_page(url):
    try:
        path = urlsplit(url).path.strip("/").lower()
    except ValueError:
        return True
    return not path or bool(re.search(
        r"(?:^|/)(?:tag|tags|category|categories|topic|topics|archive|archives|search|author|authors)(?:/|$)",
        path))


def score_funding(l):
    # A category or tag page is not an individual funding announcement.
    if l.origin == "search" and funding_index_page(l.url):
        l.score = 0
        return "unrelated"
    t=l.title+' '+l.description;l.flags=scam_flags(t);l.score=0
    if l.flags:return 'scam_or_closed'
    if not has('ai|artificial intelligence|llm|agentic|automation|developer tools|saas|machine learning|generative',t):return 'unrelated'
    if re.search(r'\b(?:how to raise|funding guide|top \d+|funding trends|list of startups|fundraising tips|fundraising guide|funding round.up|funding roundup|funding activity|venture capital fund|new fund|fund of funds|funding report)\b',l.title,re.I):return 'unrelated'
    if has('raising|fundraising|seeking funding|seeking investment|plans to raise|looking to raise',t):l.funding_status='fundraising signal; not secured';base=28
    elif re.search(r'\b(?:raises?|raised|secured|secures?|closes?|closed|announces?|announced|lands?|bags?|nabs?)\b.{0,100}\b(?:funding|round|investment|pre.seed|seed|series a)\b|\b(?:pre.seed|seed|series a)\b.{0,70}\b(?:raised|closed|funding round)\b|\b(?:raises?|raised|secures?|secured|lands?|bags?)\s+(?:[$€£₹]|USD |INR |EUR )\s*\d',t,re.I):l.funding_status='reported funding; verify primary announcement';base=43
    elif has('accelerator|cohort|demo day|yc batch',t):l.funding_status='accelerator signal; funding unknown';base=28
    elif has('launch|launched|launches|mvp|founding engineer|first engineer|stealth|launch hn',t):l.funding_status='product or hiring signal; funding unknown';base=25
    else:return 'unrelated'
    age=age_days(l.posted)
    url_age=age_days(funding_article_date(l.url))
    # An old article must not become fresh merely because it was re-indexed.
    ages=[value for value in (age, url_age) if value is not None]
    age=max(ages) if ages else None
    if age is not None and (age>120 or age < -1):return 'stale'
    if l.origin == 'search' and age is None:return 'undated_funding'
    l.score=base+(12 if has('pre.seed|seed round|seed funding|accelerator',t) else 0)+(10 if has('hiring|founding engineer|engineering team|first engineer',t) else 0)+(10 if has('india|remote|worldwide',t) else 0)+(8 if age is not None and 0<=age<=90 else 0)
    # News publication date is not necessarily the funding close date.
    # Search snippets without any age evidence are not eligible for alerts.
    if age is None:l.score=min(60,l.score)
    l.reasons=[l.funding_status,'No vacancy or future funding guaranteed','Announcement date unknown' if age is None else (f'Search result date: {l.posted[:10]}' if l.posted else 'Article URL date used for freshness; publication date unverified')]
    return 'ok'
