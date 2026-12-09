#!/bin/bash
# Non-destructive import from a stopped V1 install into a separate fresh V1.1 folder.
set -euo pipefail
cd "$(dirname "$0")"
[ "$#" = 1 ] || { echo 'Usage: bash migrate_from.sh /path/to/old/job-radar-python'; exit 1; }
python3 - "$1" <<'PY'
import sys, sqlite3, json, shutil, os, fcntl
from pathlib import Path
old=Path(sys.argv[1]).expanduser().resolve();new=Path.cwd().resolve()
if old==new or not (old/'main.py').is_file() or not (old/'profile.json').is_file():raise SystemExit('Choose the separate existing V1 project folder.')
if (new/'.env').exists() or (new/'data/radar.sqlite3').exists():raise SystemExit('Destination already contains credentials or production data. Refusing overwrite.')
if not (old/'data').exists(): (old/'data').mkdir()
with (old/'data/scan.lock').open('a') as lock:
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('Old scan still running. Stop it before migration.')
    cfg=json.loads((new/('config.json' if (new/'config.json').exists() else 'config.example.json')).read_text());prior=json.loads((old/'config.json').read_text())
    for k in ('searx_url','ollama_url','ollama_model','ai_enabled','ai_timeout_seconds','min_job_score','min_funding_score','daily_job_alerts','daily_funding_alerts','per_company_per_cycle','seed_boards','telegram_chat_id','disabled_sources'):
        if k in prior:cfg[k]=prior[k]
    (new/'config.json').write_text(json.dumps(cfg,indent=2)+'\n');shutil.copyfile(old/'profile.json',new/'profile.json')
    if (old/'data/radar.sqlite3').exists():
        (new/'data').mkdir(exist_ok=True)
        with sqlite3.connect(old/'data/radar.sqlite3') as src, sqlite3.connect(new/'data/radar.sqlite3') as dst:src.backup(dst)
    if (old/'.env').exists():
        os.umask(0o077)
        fd=os.open(new/'.env',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f:f.write((old/'.env').read_bytes())
print('Migration complete. Existing profile, personal settings, credential and production DB copied where available. Run setup.sh next.')
PY
