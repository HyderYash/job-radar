#!/bin/bash
# Local shortlist, with an optional --telegram flag for an already configured bot.
set -euo pipefail
cd "$(dirname "$0")"
umask 077

if [ ! -x .venv/bin/python ]; then
  selected_python=""
  for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
      selected_python="$candidate"
      break
    fi
  done
  if [ -z "$selected_python" ]; then
    echo "Job Radar needs Python 3.10 or newer." >&2
    exit 1
  fi
  "$selected_python" -m venv .venv
fi

if ! .venv/bin/python -c 'import httpx, bs4' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
fi
[ -f config.json ] || cp config.example.json config.json
[ -f profile.json ] || cp profile.example.json profile.json
.venv/bin/python main.py jobs "$@"
if [ "$(uname -s)" = "Darwin" ] && [ -t 1 ]; then
  open data/jobs.html
fi
