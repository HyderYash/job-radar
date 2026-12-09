import sqlite3, json, time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from .models import url_clean


# A feed can supply 40 links, a publisher excerpt and three follow-up results.
MAX_SAVED_LINKS = 48
REVIEW_FIELDS = (
    'description', 'location', 'salary', 'posted', 'eligibility',
    'pay_status', 'funding_status', 'flags',
)


def merge_research(current, previous):
    # The same URL can be reused for a different opening.
    if any(current[k] != previous.get(k) for k in ('title', 'company', 'kind')):
        return

    if not current['analysis'] and all(current[k] == previous.get(k) for k in REVIEW_FIELDS):
        current['analysis'] = previous.get('analysis') or {}

    links = {}
    for item in current['evidence'] + (previous.get('evidence') or []):
        url = url_clean(item.get('url'))
        if url:
            links.setdefault(url, item)
        if len(links) >= MAX_SAVED_LINKS:
            break
    current['evidence'] = list(links.values())


class Store:
    def __init__(self,path):
        Path(path).parent.mkdir(parents=True,exist_ok=True) if path!=':memory:' else None
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript('''PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS leads(key TEXT PRIMARY KEY, fingerprint TEXT, kind TEXT, title TEXT, company TEXT, score INTEGER, payload TEXT, first_seen REAL, last_seen REAL);
        CREATE INDEX IF NOT EXISTS lead_score ON leads(kind,score);
        CREATE TABLE IF NOT EXISTS alerts(key TEXT PRIMARY KEY, fingerprint TEXT, kind TEXT, day TEXT, sent REAL);
        CREATE TABLE IF NOT EXISTS boards(provider TEXT, slug TEXT, last_poll REAL DEFAULT 0, PRIMARY KEY(provider,slug));
        CREATE TABLE IF NOT EXISTS health(source TEXT PRIMARY KEY, attempted REAL, success REAL, count INTEGER, error TEXT);
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS applications(key TEXT PRIMARY KEY,status TEXT,notes TEXT,updated REAL);
        CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, started REAL, finished REAL, report TEXT);
        ''')
    def get(self,key,default=None):
        r=self.db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone();return json.loads(r[0]) if r else default
    def set(self,key,value):
        with self.db:self.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(key,json.dumps(value)))
    def due(self,source,hours):
        r=self.db.execute('SELECT attempted FROM health WHERE source=?',(source,)).fetchone();return not r or time.time()-r[0]>=hours*3600
    def health(self,source,count,error=''):
        now=time.time()
        with self.db:self.db.execute('''INSERT INTO health VALUES(?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET attempted=excluded.attempted,success=COALESCE(excluded.success,health.success),count=excluded.count,error=excluded.error''',(source,now,None if error else now,count,error[:500]))
    def save(self, l):
        key = l.key
        payload = l.asdict()
        with self.db:
            # Lock before reading so a second writer cannot overwrite newer research.
            if not self.db.in_transaction:
                self.db.execute('BEGIN IMMEDIATE')
            row = self.db.execute('SELECT payload FROM leads WHERE key=?', (key,)).fetchone()
            if row:
                merge_research(payload, json.loads(row['payload']))
            now = time.time()
            self.db.execute('''
                INSERT INTO leads VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET
                    fingerprint=excluded.fingerprint, title=excluded.title,
                    company=excluded.company, score=excluded.score,
                    payload=excluded.payload, last_seen=excluded.last_seen
            ''', (key, l.fingerprint, l.kind, l.title, l.company, l.score,
                  json.dumps(payload, ensure_ascii=False), now, now))
    def seen(self,l):
        return bool(self.db.execute('SELECT 1 FROM alerts WHERE key=? OR fingerprint=?',(l.key,l.fingerprint)).fetchone())
    def day(self):return datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
    def count(self,kind):return self.db.execute('SELECT count(*) FROM alerts WHERE kind=? AND day=?',(kind,self.day())).fetchone()[0]
    def delivered(self,l):
        with self.db:self.db.execute('INSERT OR IGNORE INTO alerts VALUES(?,?,?,?,?)',(l.key,l.fingerprint,l.kind,self.day(),time.time()))
    def handled(self,l):
        return bool(self.db.execute("SELECT 1 FROM applications JOIN leads USING(key) WHERE (leads.key=? OR leads.fingerprint=?) AND applications.status IN ('applied','replied','interview','rejected','offer','skipped')",(l.key,l.fingerprint)).fetchone())
    def add_board(self,provider,slug,limit=1200):
        if self.db.execute('SELECT count(*) FROM boards').fetchone()[0]>=limit:return
        with self.db:self.db.execute('INSERT OR IGNORE INTO boards(provider,slug) VALUES(?,?)',(provider,slug))
    def boards(self,limit):return self.db.execute('SELECT provider,slug FROM boards WHERE last_poll<? ORDER BY last_poll LIMIT ?',(time.time()-7200,limit)).fetchall()
    def mark_board(self,p,s):
        with self.db:self.db.execute('UPDATE boards SET last_poll=? WHERE provider=? AND slug=?',(time.time(),p,s))
    def report(self,started,report):
        with self.db:self.db.execute('INSERT INTO runs(started,finished,report) VALUES(?,?,?)',(started,time.time(),json.dumps(report,ensure_ascii=False)))
