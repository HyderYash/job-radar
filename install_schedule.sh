#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$PWD"
[ -x .venv/bin/python ] && [ -f .env ] || { echo 'Run setup.sh first'; exit 1; }
mkdir -p "$HOME/Library/LaunchAgents" logs data
PLIST="$HOME/Library/LaunchAgents/com.local.jobradar.plist"
.venv/bin/python - "$ROOT" "$PLIST" <<'PY'
import plistlib,sys
from pathlib import Path
root=Path(sys.argv[1]);dest=sys.argv[2]
obj={'Label':'com.local.jobradar','ProgramArguments':[str(root/'.venv/bin/python'),str(root/'main.py'),'scan'],'WorkingDirectory':str(root),'StartCalendarInterval':[{'Hour':h,'Minute':7} for h in range(0,24,2)],'StandardOutPath':str(root/'logs/launchd.out.log'),'StandardErrorPath':str(root/'logs/launchd.err.log'),'RunAtLoad':False,'ProcessType':'Background'}
with open(dest,'wb') as f:plistlib.dump(obj,f)
PY
launchctl bootout "gui/$(id -u)/com.local.jobradar" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo 'Scheduled every two hours at :07, in Mac local timezone. Keep Mac awake and services running.'
