#!/usr/bin/env python3
import utils.net
import utils.clients
import utils.http_session
import utils.transport
import utils.session
import argparse, asyncio, csv, fcntl, json, logging, os, sys, time
from logging.handlers import RotatingFileHandler
from pathlib import Path
import httpx
from radar.store import Store
from radar.report import write_report
from radar.engine import Engine
from radar.sources import FEEDS, parse_feed, hn_jobs
from radar.net import Network
from radar.mail import load_settings, send_mail, error_label
from radar.expanded import RSS_FEEDS, parse_rss, hn_signals, github_hiring

ROOT=Path(__file__).resolve().parent

def settings():
    def read(name):
        defaults = json.loads((ROOT / f"{name}.example.json").read_text())
        private = ROOT / f"{name}.json"
        if private.exists():
            defaults.update(json.loads(private.read_text()))
        return defaults

    cfg, profile = read("config"), read("profile")
    cfg["_email"] = load_settings(ROOT)
    token=os.environ.get('TELEGRAM_BOT_TOKEN','')
    path=ROOT/'.env'
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith('TELEGRAM_BOT_TOKEN=') and not token:token=line.split('=',1)[1].strip().strip('"').strip("'")
    return cfg,profile,token

def client():return httpx.AsyncClient(timeout=httpx.Timeout(25,connect=10),follow_redirects=False,headers={'User-Agent':'JobRadarPersonal/1.0'},trust_env=False)

async def doctor(cfg,profile,token):
    async with client() as c:
        net=Network(c)
        async def probe(name,fn):
            try: print(f'PASS | {name} | {await fn()}');return True
            except Exception as e: print(f'FAIL | {name} | {str(e).replace(token,"[redacted]") if token else str(e)}');return False
        async def feed(n,u):return f'{len(parse_feed(n,await net.get(u,as_json=n!="We Work Remotely")))} parsed jobs'
        async def search():
            rows,down=await net.search(cfg['searx_url'],'remote AI engineer India hiring');
            if not rows:raise RuntimeError('no search results')
            return f'{len(rows)} results; unavailable engines: {down}'
        async def ollama():
            r=await net.get(cfg['ollama_url'].rstrip('/')+'/api/tags');models=[m.get('name') or m.get('model') for m in r['models']]
            if cfg['ollama_model'] not in models:raise RuntimeError(f'configured model missing; installed: {models}')
            return ', '.join(models)
        async def telegram():
            if not token:raise RuntimeError('set TELEGRAM_BOT_TOKEN in .env')
            r=await c.get(f'https://api.telegram.org/bot{token}/getMe');
            if r.status_code!=200 or not r.json().get('ok'):raise RuntimeError(f'bot rejected (HTTP {r.status_code})')
            return 'token accepted; test delivery separately'
        async def hn():return f'{len(await hn_jobs(net))} employer comments'
        disabled=set(cfg.get('disabled_sources',[]))
        tasks=[probe(n,lambda n=n,u=u:feed(n,u)) for n,(u,_) in FEEDS.items() if n not in disabled]
        if 'Hacker News' not in disabled:tasks.append(probe('Hacker News',hn))
        async def rss(n,u,k):return f'{len(parse_rss(n,await net.get(u,as_json=False),k))} parsed records'
        async def hn_extra(k):return f'{len(await hn_signals(net,k))} parsed records'
        async def gh():return f'{len(await github_hiring(net))} parsed records'
        if cfg.get('expanded_sources',True):
            tasks.extend(probe(n,lambda n=n,u=u,k=k:rss(n,u,k)) for n,(u,_,k) in RSS_FEEDS.items() if n not in disabled)
            for n,k in [('Hacker News / Launch HN','funding'),('Hacker News / hiring stories','job')]:
                if n not in disabled:tasks.append(probe(n,lambda k=k:hn_extra(k)))
            if 'GitHub public issues' not in disabled:tasks.append(probe('GitHub public issues',gh))
        async def email_config():
            return 'local Gmail credentials configured; run email-test to check delivery'
        channel = probe('Email', email_config) if cfg.get('_email') is not None else probe('Telegram', telegram)
        results=await asyncio.gather(*tasks,probe('SearXNG',search),probe('Ollama',ollama),channel)
        return 0 if all(results) else 1

def scan_exit_code(report):
    if report["report_delivered"] is False:
        return 1
    if report["report_delivered"] and report["delivered"] < report["selected"]:
        return 1
    return 0 if report["raw_records"] else 2


async def execute(args,cfg,profile,token,store):
    async with client() as c:
        jobs_only = args.command == "jobs"
        email = cfg.get("_email")
        if jobs_only and getattr(args, "email", False) and email is None:
            print("Run setup_email.py first.");return 1
        if jobs_only and getattr(args, "telegram", False) and email is not None:
            print("Email-only mode is active; use --email instead.");return 1
        dry = not (args.telegram or getattr(args, "email", False)) if jobs_only else getattr(args, "dry_run", False)
        engine = Engine(store, c, cfg, profile, token, dry=dry, jobs_only=jobs_only)
        if args.command=='email-test':
            if email is None:
                print('Run setup_email.py first.');return 1
            try:
                await asyncio.to_thread(send_mail, email, 'JOB RADAR | Email delivery test', 'Your Gmail notification channel is working.')
            except Exception as exc:
                print('FAIL: ' + error_label(exc));return 1
            print('PASS: accepted by Gmail');return 0
        if args.command=='telegram-test':
            if email is not None:
                print('Email-only mode is active; use email-test.');return 1
            if not token:print('No bot token. Run ./setup.sh or edit .env.');return 1
            ok=await engine.send('JOB RADAR PYTHON ONLINE — Telegram test');print('PASS: delivered' if ok else 'FAIL: not delivered');return 0 if ok else 1
        if getattr(args, 'no_ai', False):cfg['ai_enabled']=False
        if not dry and email is None and (not token or not str(cfg.get("telegram_chat_id", "")).lstrip("-").isdigit()):
            print("Configure Telegram with bash setup.sh or run the jobs command for local results.")
            return 1
        report = await engine.run()
        filename = "jobs-preview.html" if args.command == "scan" and dry else "jobs.html"
        dest = ROOT / "data" / filename
        write_report(dest, engine.jobs, engine.review, report)
        if jobs_only:
            print(f"{len(engine.jobs)} matches · {len(engine.review)} need review · "
                  f"{report['raw_records']} records · {len(report['warnings'])} warnings")
            for job in engine.jobs[:10]:
                print(f"₹{job.monthly_inr:,}/month · {job.title} · {job.company}\n{job.url}")
        else:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        print(f"Shortlist: {dest}")
        return scan_exit_code(report)

def main():
    parser=argparse.ArgumentParser(description='JOB RADAR Python — no paid APIs')
    sub=parser.add_subparsers(dest='command',required=True)
    jobs = sub.add_parser("jobs", help="Find jobs and save a local shortlist without paid services")
    delivery = jobs.add_mutually_exclusive_group()
    delivery.add_argument("--telegram", action="store_true", help="Send via Telegram in legacy mode")
    delivery.add_argument("--email", action="store_true", help="Send new, qualifying matches by Gmail")
    scan=sub.add_parser('scan');scan.add_argument('--dry-run',action='store_true',help='no Telegram; uses separate preview database');scan.add_argument('--no-ai',action='store_true')
    sub.add_parser('doctor');sub.add_parser('telegram-test');sub.add_parser('email-test');sub.add_parser('status');sub.add_parser('export')
    a=sub.add_parser('mark');a.add_argument('key');a.add_argument('status',choices=['saved','applied','replied','interview','rejected','offer','skipped']);a.add_argument('--notes',default='')
    args=parser.parse_args();(ROOT/'data').mkdir(exist_ok=True);(ROOT/'logs').mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.StreamHandler(),RotatingFileHandler(ROOT/'logs/radar.log',maxBytes=5_000_000,backupCount=3,encoding='utf-8')]);logging.getLogger('httpx').setLevel(logging.WARNING)
    try:
        cfg,profile,token=settings()
    except (ValueError, OSError) as exc:
        print('Configuration error: ' + str(exc));return 1
    if args.command=='doctor':return asyncio.run(doctor(cfg,profile,token))
    store=Store(ROOT/'data'/('radar-preview.sqlite3' if args.command=='scan' and args.dry_run else 'radar.sqlite3'))
    if args.command=='status':
        r=store.db.execute('SELECT report FROM runs ORDER BY id DESC LIMIT 1').fetchone();print(r[0] if r else 'No research runs yet.')
        for row in store.db.execute('SELECT source,count,error,success FROM health ORDER BY source'):print(dict(row))
        return 0
    if args.command=='export':
        dest=ROOT/'data/opportunities.csv';rows=store.db.execute('SELECT leads.*, applications.status FROM leads LEFT JOIN applications USING(key) ORDER BY score DESC')
        def safe(v):
            v=str(v or '');return "'"+v if v.startswith(('=','+','-','@','\t','\r')) else v
        with dest.open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.writer(f);writer.writerow(['key','kind','score','title','company','source','url','eligibility','salary','pay_status','funding_status','status','flags','employment_type','monthly_inr','minimum_inr','review_reason'])
            for row in rows:
                p=json.loads(row['payload']);writer.writerow([safe(v) for v in [row['key'],row['kind'],row['score'],row['title'],row['company'],p['source'],p['url'],p['eligibility'],p['salary'],p['pay_status'],p['funding_status'],row['status'],', '.join(p['flags']),p.get('employment_type'),p.get('monthly_inr'),p.get('minimum_inr'),p.get('review_reason')]])
        print(dest);return 0
    if args.command=='mark':
        if not store.db.execute('SELECT 1 FROM leads WHERE key=?',(args.key,)).fetchone():print('Unknown key. Run export first.');return 1
        with store.db:store.db.execute('INSERT OR REPLACE INTO applications VALUES(?,?,?,?)',(args.key,args.status,args.notes,time.time()))
        print('Updated',args.key,args.status);return 0
    with (ROOT/'data/scan.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('Another research cycle is running; skipping overlap.');return 0
        return asyncio.run(execute(args,cfg,profile,token,store))

if __name__=='__main__':sys.exit(main())
