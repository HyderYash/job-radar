#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p data logs
umask 077
[ -f config.json ] || cp config.example.json config.json
[ -f profile.json ] || cp profile.example.json profile.json
python3 - <<'CONFIG'
import json
from pathlib import Path
p=Path('config.json');cfg=json.loads(p.read_text())
if not str(cfg.get('telegram_chat_id','')).lstrip('-').isdigit():
    with open('/dev/tty') as tty:
        print('Telegram chat ID: ',end='',flush=True)
        chat=tty.readline().strip()
    if not chat.lstrip('-').isdigit():raise SystemExit('Invalid chat ID; rerun setup.')
    cfg['telegram_chat_id']=chat;p.write_text(json.dumps(cfg,indent=2)+'\n')
CONFIG
chmod 600 config.json profile.json
if [ ! -f .env ]; then
  umask 077
  printf 'Paste your NEW Telegram bot token (hidden): '
  read -rs TOKEN; printf '\n'
  if [[ ! "$TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]+$ ]]; then echo 'Invalid token format. Re-run setup.'; exit 1; fi
  printf 'TELEGRAM_BOT_TOKEN=%s\n' "$TOKEN" > .env
  unset TOKEN
fi
chmod 600 .env
.venv/bin/python -m unittest discover -s tests -v
printf '\nSetup complete. Run: .venv/bin/python main.py doctor\n'
