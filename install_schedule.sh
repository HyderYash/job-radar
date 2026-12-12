#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$PWD"
[ -x .venv/bin/python ] && { [ -f .env ] || [ -f .env.email ]; } || { echo 'Configure Python and a notification channel first'; exit 1; }
mkdir -p "$HOME/Library/LaunchAgents" logs data
PLIST="$HOME/Library/LaunchAgents/com.local.jobradar.plist"
.venv/bin/python - "$ROOT" "$PLIST" <<'PY'
import plistlib,sys
from pathlib import Path
root=Path(sys.argv[1]);dest=sys.argv[2]
obj={'Label':'com.local.jobradar','ProgramArguments':[str(root/'.venv/bin/python'),str(root/'main.py'),'scan'],'WorkingDirectory':str(root),'StartCalendarInterval':{'Minute':7},'StandardOutPath':str(root/'logs/launchd.out.log'),'StandardErrorPath':str(root/'logs/launchd.err.log'),'RunAtLoad':False,'ProcessType':'Background','EnvironmentVariables':{'PYTHONUNBUFFERED':'1'}}
with open(dest,'wb') as f:plistlib.dump(obj,f)
PY
plutil -lint "$PLIST"
launchctl bootout "gui/$(id -u)/com.local.jobradar" 2>/dev/null || true
launchctl enable "gui/$(id -u)/com.local.jobradar"
launchctl bootstrap "gui/$(id -u)" "$PLIST"
launchctl print "gui/$(id -u)/com.local.jobradar" >/dev/null
echo 'Scheduled every hour at :07, in Mac local timezone. Keep Mac awake and services running.'
