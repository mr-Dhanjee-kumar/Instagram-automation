"""Explicit local recovery only. Cannot approve or publish."""
import argparse
from common import ROOT, lock, now, read, write
from watcher import reconcile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('id')
p.add_argument('action', choices=['attach-prepared', 'new-preview', 'skip-reviewed'])
p.add_argument('--note', required=True, help='Non-secret evidence/review note; never put a token here')
a = p.parse_args()
with lock():
    queue = read(ROOT / 'queue/queue.json', [])
    item = next((i for i in queue if i['id'] == a.id), None)
    if not item:
        p.error('Queue id not found.')
    if item['status'] in ('posting', 'posted', 'youtube-uploading', 'youtube-verifying'):
        p.error('Cannot requeue or skip a posting/posted item.')
    if any(d.get('status') not in ('pending', 'posted') for d in item.get('destinations', {}).values()):
        p.error('Attempted destination requires manual remote reconciliation; this helper cannot reset it.')
    if item['status'] in ('publish-uncertain', 'declined', 'approval-expired', 'interrupted-needs-review'):
        reconcile(item)
        if 'destinations' in item and 'youtube_latest_checked_at' not in item:
            p.error('Latest YouTube uploads could not be checked. Resolve before recovery.')
        if 'latest_posts_checked_at' not in item:
            p.error('Latest account posts could not be checked. Fix adapter and inspect account before recovery.')
    item.setdefault('operator_reviews', []).append({'at': now(), 'action': a.action, 'note': a.note})
    if a.action == 'skip-reviewed':
        item['status'] = 'skipped-reviewed'
    else:
        path = ROOT / 'ready' / f'{item["id"]}.json'
        if not path.exists():
            p.error('Prepare with process_video.py --id <queue-id> first.')
        item.update(status='ready', meta_file=str(path))
        for field in ('approval_nonce', 'approval_state', 'approved_content_hash', 'preview_message_id', 'approved_at', 'approved_by_user_id'):
            item.pop(field, None)
    write(ROOT / 'queue/queue.json', queue)
print('Operator recovery recorded. A new preview always requires new approval.')
