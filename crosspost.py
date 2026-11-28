"""Explicit two-destination approval. Never re-upload an attempted destination."""
from common import now
from youtube_api import YouTube, prepare


def prepare_preview(item, meta):
    prepare(meta)
    destinations = item.setdefault('destinations', {})
    destinations.setdefault('instagram', {'status': 'pending'})
    destinations.setdefault('youtube', {'status': 'pending'})
    # Operator cannot use a new preview to replay an ambiguous attempted upload.
    if any(d['status'] not in ('pending', 'posted') for d in destinations.values()):
        raise RuntimeError('Reconcile attempted destinations before preparing any new approval.')
    item['publish_plan'] = [k for k in ('instagram', 'youtube') if destinations[k]['status'] == 'pending']
    if not item['publish_plan']:
        raise RuntimeError('Both destinations already posted; no new approval permitted.')


def reconcile_youtube(item):
    try:
        item['youtube_latest_links'] = YouTube().latest()
        item['youtube_latest_checked_at'] = now()
    except Exception:
        item.pop('youtube_latest_checked_at', None)
        item['youtube_reconciliation'] = 'required; authenticated latest-upload lookup failed'


def verify_uploaded(item, queue, save, notify):
    dest = item['destinations']['youtube']
    try:
        result = YouTube().verify(dest['video_id'], dest['channel_id'])
        if result['state'] == 'posted':
            dest.update(status='posted', live_url=result['live_url'], posted_at=now())
            ig_done = item['destinations']['instagram']['status'] == 'posted'
            item['status'] = 'posted' if ig_done else 'partial-posted'
            save(queue)
            dest['live_link_notified'] = notify(item, 'YouTube public upload verified:\n' + dest['live_url'] +
                '\nShorts classification is controlled by YouTube.')
        elif result['state'] == 'failed':
            dest['status'] = 'upload-failed'
            item['status'] = 'partial-posted'
        else:
            item['status'] = 'youtube-verifying'
            dest['status'] = 'uploaded-verifying'
    except Exception:
        item['status'] = 'youtube-verifying'  # Read-only verification is safe to repeat.
        dest['status'] = 'uploaded-verifying'
    save(queue)


def publish_both(item, meta, queue, *, save, notify, instagram, fingerprint):
    if (item.get('status') != 'approved' or item.get('approval_state') != 'approved'
        or fingerprint(meta) != item.get('approved_content_hash')):
        raise RuntimeError('Fresh matching two-destination approval is required.')
    plan = item.get('publish_plan', [])
    if not plan or any(p not in ('instagram', 'youtube') for p in plan):
        raise RuntimeError('No explicit destination plan.')
    if 'instagram' in plan:
        if item['destinations']['instagram']['status'] != 'pending':
            raise RuntimeError('Refusing to replay an attempted Instagram destination.')
        instagram(item, meta, queue)
        if item['destinations']['instagram']['status'] != 'posted':
            return  # Stop on uncertainty; never blindly continue/replay.
    if 'youtube' not in plan:
        item['status'] = 'posted'
        save(queue)
        return
    destination = item['destinations']['youtube']
    if destination['status'] != 'pending':
        raise RuntimeError('Refusing to replay an attempted YouTube destination.')
    # Write-ahead state before the first upload side effect.
    destination.update(status='uploading', channel_id=meta['youtube']['channel_id'], started_at=now())
    item['status'] = 'youtube-uploading'
    save(queue)
    try:
        destination['video_id'] = YouTube().upload(meta)
        destination['status'] = 'uploaded-verifying'
        item['status'] = 'youtube-verifying'
        save(queue)
    except Exception:
        destination['status'] = 'upload-uncertain'
        item['status'] = 'partial-posted'
        item['reason'] = 'YouTube upload uncertain; Instagram will NOT be replayed. Inspect latest YouTube uploads.'
        reconcile_youtube(item)
        save(queue)
        return
    verify_uploaded(item, queue, save, notify)
