#!/usr/bin/env bash
# Offline credential-free setup; never accepts a token argument.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
command -v python3 >/dev/null
command -v ffmpeg >/dev/null || { echo 'Install ffmpeg first.'; exit 1; }
command -v ffprobe >/dev/null || { echo 'Install ffprobe first.'; exit 1; }
python3 -m venv venv
venv/bin/python -m pip install -r requirements-dev.txt
mkdir -p queue downloads ready logs
[ -f queue/queue.json ] || printf '[]\n' > queue/queue.json
[ -f queue/offset.json ] || printf '{"offset":0}\n' > queue/offset.json
[ -f queue/approvals.json ] || printf '[]\n' > queue/approvals.json
venv/bin/python -m pytest -q
venv/bin/python status.py
printf '\nSetup complete. Watcher remains disabled. Read README.md before connecting anything.\n'
