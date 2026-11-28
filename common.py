"""Atomic private state. No credentials are persisted."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import tempfile
from datetime import datetime, timezone

ROOT = Path(os.environ.get('REEL_DATA_DIR', Path(__file__).resolve().parent)).resolve()
ACCOUNT_ID = '17841428375147150'
ACCOUNT_NAME = 'wb_themes'

def init():
    os.umask(0o077)
    for name in ('queue', 'downloads', 'ready', 'logs'):
        (ROOT / name).mkdir(parents=True, exist_ok=True)

def now():
    return datetime.now(timezone.utc).isoformat()

def read(path, default):
    return json.loads(Path(path).read_text()) if Path(path).exists() else default

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.atomic-')
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(value, out, indent=2, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

@contextlib.contextmanager
def lock():
    init()
    with (ROOT / 'queue/.lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

def child_env():
    # Do not let ffmpeg, yt-dlp, or the Instagram CLI inherit the Telegram secret.
    return {k: v for k, v in os.environ.items() if k not in ('TELEGRAM_BOT_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN',
        'YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN')}
