"""Safe status report; optional bot identity lookup, never displays credentials."""
import argparse
import json
import os
from common import ROOT, ACCOUNT_ID, ACCOUNT_NAME, read
from telegram_api import api
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--telegram', action='store_true', help='Fetch bot name using the credential helper')
a = p.parse_args()
report = {'account_id': ACCOUNT_ID, 'account_name': ACCOUNT_NAME,
          'youtube_handle': '@Snakeva_blog', 'youtube_visibility': 'public',
          'watcher_enabled': os.environ.get('WATCHER_ENABLED', '').lower() == 'true',
          'bot_name': 'not connected / not checked',
          'queue': [{'id': i['id'], 'status': i['status'], 'live_url': i.get('live_url'), 'destinations': i.get('destinations', {})}
                    for i in read(ROOT / 'queue/queue.json', [])]}
if a.telegram:
    try:
        bot = api('getMe')
        report['bot_name'] = '@' + bot.get('username', '(unknown)')
    except Exception:
        report['bot_name'] = 'lookup failed safely'
print(json.dumps(report, indent=2))
