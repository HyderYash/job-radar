from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import hashlib, re
from bs4 import BeautifulSoup

def text(value):
    if value is None: return ''
    if isinstance(value, dict): return ' '.join(text(v) for v in value.values())
    if isinstance(value, list): return ' '.join(text(v) for v in value)
    return re.sub(r'\s+', ' ', BeautifulSoup(str(value), 'html.parser').get_text(' ', strip=True)).strip()

def url_clean(url):
    try:
        p=urlsplit(str(url)); h=p.hostname
        if p.scheme not in ('https','http') or not h or p.username or p.password: return ''
        q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','ref','source')]
        return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(sorted(q)),''))
    except ValueError: return ''

def date_iso(v):
    if not v: return ''
    try:
        if isinstance(v,(int,float)): d=datetime.fromtimestamp(v/1000 if v>1e12 else v,timezone.utc)
        else:
            try: d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
            except ValueError:
                from email.utils import parsedate_to_datetime
                d=parsedate_to_datetime(str(v))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
    except (ValueError,TypeError,OverflowError,OSError): return ''

@dataclass
class Lead:
    title: str
    url: str
    source: str
    company: str = ''
    description: str = ''
    location: str = ''
    posted: str = ''
    salary: str = ''
    kind: str = 'job'
    origin: str = 'feed'
    evidence: list = field(default_factory=list)
    score: int = 0
    reasons: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    skills: list = field(default_factory=list)
    eligibility: str = 'unknown'
    pay_status: str = 'unknown'
    funding_status: str = 'unknown'
    analysis: dict = field(default_factory=dict)
    employment_type: str = ''
    monthly_inr: int | None = None
    minimum_inr: int = 0
    review_reason: str = ''
    @property
    def key(self): return hashlib.sha256((self.kind+'|'+url_clean(self.url)).encode()).hexdigest()[:24]
    @property
    def fingerprint(self):
        # Cross-source duplicate only for known company and role, not generic search titles.
        if self.kind!='job' or not self.company: return self.key
        norm=lambda s: re.sub(r'[^a-z0-9]+',' ',s.lower()).strip()
        return hashlib.sha256((norm(self.company)+'|'+norm(self.title)+'|'+norm(self.location)).encode()).hexdigest()[:24]
    def asdict(self): return asdict(self)
