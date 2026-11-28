"""One FIFO item per run; explicit per-item owner approval is mandatory."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
from common import ROOT, ACCOUNT_ID, ACCOUNT_NAME, child_env, init, lock, now, read, write
from process_video import process, ProcessingError, CaptionRequired, sha
from telegram_api import api
from telegram_poll import poll

QUEUE = ROOT / 'queue/queue.json'
EVENTS = ROOT / 'queue/approvals.json'
TERMINAL = {'posted', 'declined-reviewed', 'skipped-reviewed'}
TTL_SECONDS = 24 * 3600

def fingerprint(meta):
    payload = [ACCOUNT_ID, meta['caption'], sha(meta['trimmed_file']), sha(meta['cover_file'])]
    if 'youtube' in meta:
        payload.append(meta['youtube'])
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()

def adapter(variable, extra):
    argv = json.loads(os.environ.get(variable, '[]'))
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        raise RuntimeError('Required CLI verification/reconciliation adapter is not configured.')
    result = subprocess.run(argv + extra, capture_output=True, timeout=120, env=child_env(), check=True)
    return json.loads(result.stdout)

def valid_permalink(url):
    return isinstance(url, str) and bool(re.fullmatch(r'https://(?:www\.)?instagram\.com/(?:reel|reels|p)/[A-Za-z0-9_-]+/?', url))

def reconcile(item):
    item.pop('latest_posts_checked_at', None)
    item.pop('latest_post_links', None)
    if 'destinations' in item:
        from crosspost import reconcile_youtube
        reconcile_youtube(item)
    # Reporting only. Never transitions back to approved or retries a post.
    try:
        result = adapter('IG_LATEST_COMMAND_JSON', ['--account-id', ACCOUNT_ID])
        posts = result.get('posts', [])
        item['latest_posts_checked_at'] = now()
        item['latest_post_links'] = [p['permalink'] for p in posts if valid_permalink(p.get('permalink'))][:10]
        item['reconciliation'] = 'latest-posts-fetched; operator-must-compare'
    except Exception:
        item['reconciliation'] = 'required; latest-posts adapter unavailable or failed'

def save(queue):
    write(QUEUE, queue)

def notify(item, text):
    try:
        api('sendMessage', {'chat_id': item['chat_id'], 'text': text})
        return True
    except Exception:
        return False

def preflight():
    if not shutil.which('instagram-cli'):
        raise RuntimeError('Authenticated instagram-cli is missing.')
    if os.environ.get('INSTAGRAM_CLI_CONTRACT_CONFIRMED') != 'true':
        raise RuntimeError('Confirm this CLI supports the supplied command and creates a Reel, not a feed-only post.')
    for name in ('IG_VERIFY_COMMAND_JSON', 'IG_LATEST_COMMAND_JSON'):
        argv = json.loads(os.environ.get(name, '[]'))
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv) or not shutil.which(argv[0]):
            raise RuntimeError('Install and configure the documented CLI adapters before requesting approval.')

def send_preview(item, meta, queue):
    preflight()
    from crosspost import prepare_preview
    try:
        prepare_preview(item, meta)
    except Exception:
        item['status'] = 'youtube-setup-required'
        item['reason'] = 'Check YouTube OAuth/channel, square/vertical <=180s, exact title (1–100 chars) and description. Fix setup/metadata, then request new-preview.'
        save(queue)
        notify(item, item['reason'])
        return
    write(item['meta_file'], meta)
    if len(meta['caption']) > 2200:
        item['status'] = 'needs-caption'
        item['reason'] = 'Caption exceeds 2200 characters. Owner must edit it; no automatic rewrite.'
        save(queue)
        return
    item['approval_nonce'] = secrets.token_urlsafe(18)
    item['approved_content_hash'] = fingerprint(meta)
    item['approval_expires_at'] = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + TTL_SECONDS, timezone.utc).isoformat()
    # Persist before side effects. Crash/network ambiguity never sends a second card.
    item['status'] = 'preview-sending'
    save(queue)
    try:
        api('sendMessage', {'chat_id': item['chat_id'], 'text':
            f'Destinations: Instagram @{ACCOUNT_NAME} ({ACCOUNT_ID}) + YouTube @Snakeva_blog ({meta["youtube"]["channel_id"]}), PUBLIC\nYouTube title: {meta["youtube"]["title"]}\nUpload plan: {", ".join(item["publish_plan"])}\nOriginal: {item["url"]}\n\nExact caption:\n{meta["caption"]}\n\nReview the following trimmed video. Approve only if this is your original video or you hold all rights. Approval expires in 24h.'})
        nonce = item['approval_nonce']
        result = api('sendVideo', {'chat_id': item['chat_id'], 'supports_streaming': True,
            'caption': f'@{ACCOUNT_NAME} • {meta["trimmed_duration_s"]:.3f}s • review before approval',
            'reply_markup': json.dumps({'inline_keyboard': [[
                {'text': 'Approve both • my original' if len(item['publish_plan']) == 2 else 'Approve shown plan • my original', 'callback_data': f'A:{nonce}'},
                {'text': 'Decline', 'callback_data': f'D:{nonce}'}]]})},
            file=('video', meta['trimmed_file']))
        item['preview_message_id'] = result['message_id']
        # Status stays ready until a valid callback. This is the requested ready state.
        item['status'] = 'ready'
        item['approval_state'] = 'pending'
    except Exception:
        item['status'] = 'preview-delivery-unknown'
        item['reason'] = 'No blind resend. Operator must inspect Telegram, invalidate old nonce, and recover manually.'
    save(queue)

def approved_event(item, events):
    for event in events:
        if event.get('consumed_at'):
            continue
        if (event['chat_id'] == item['chat_id'] and event.get('preview_message_id') == item.get('preview_message_id')
            and event.get('data') in ('A:' + item.get('approval_nonce', ''), 'D:' + item.get('approval_nonce', ''))):
            return event
    return None

def publish_instagram(item, meta, queue):
    preflight()
    if fingerprint(meta) != item.get('approved_content_hash'):
        item['status'] = 'content-changed'
        item['reason'] = 'Video, cover, or caption changed. Requires a new preview and new approval.'
        save(queue)
        return
    # This function is called only after consuming a validated, fresh callback.
    if item.get('approval_state') != 'approved' or item.get('status') != 'approved':
        raise RuntimeError('No valid per-post approval.')
    item['status'] = 'posting'
    if 'destinations' in item:
        item['destinations']['instagram']['status'] = 'posting'
    item['posting_started_at'] = now()
    save(queue)
    try:
        result = subprocess.run(['instagram-cli', 'post-feed', '--account-id', ACCOUNT_ID,
            '--file', meta['trimmed_file'], '--cover', meta['cover_file'], '--caption', meta['caption']],
            capture_output=True, timeout=300, env=child_env())
        # Never print potentially sensitive CLI output or confirm an unexpected CLI prompt.
        if result.returncode != 0:
            raise RuntimeError('CLI submission was unsuccessful or ambiguous.')
        verified = adapter('IG_VERIFY_COMMAND_JSON', ['--account-id', ACCOUNT_ID,
            '--metadata', item['meta_file'], '--since', item['posting_started_at']])
        if (verified.get('posted') is not True or str(verified.get('account_id')) != ACCOUNT_ID
            or verified.get('media_type') != 'REELS' or not valid_permalink(verified.get('permalink'))):
            raise RuntimeError('Live Reel verification failed.')
        item.update(status='partial-posted' if 'destinations' in item else 'posted', posted_at=now(), live_url=verified['permalink'])
        if 'destinations' in item:
            item['destinations']['instagram'].update(status='posted', live_url=verified['permalink'], posted_at=now())
        save(queue)  # Durable success before outbound Telegram notification.
        item['live_link_notified'] = notify(item, 'Live Reel confirmed on @' + ACCOUNT_NAME + ':\n' + item['live_url'])
    except Exception:
        item['status'] = 'publish-uncertain'
        if 'destinations' in item:
            item['destinations']['instagram']['status'] = 'publish-uncertain'
        item['reason'] = 'Never retry automatically. Check latest account posts before any operator recovery.'
        reconcile(item)
    save(queue)

def publish(item, meta, queue):
    if 'destinations' not in item:
        return publish_instagram(item, meta, queue)
    from crosspost import publish_both
    return publish_both(item, meta, queue, save=save, notify=notify,
        instagram=publish_instagram, fingerprint=fingerprint)

def tick():
    init()
    poll()  # Poller only queues; all side effects below belong to watcher.
    queue = read(QUEUE, [])
    events = read(EVENTS, [])
    item = next((x for x in queue if x['status'] not in TERMINAL), None)
    if not item:
        return
    state = item['status']
    if state == 'youtube-verifying':
        from crosspost import verify_uploaded
        verify_uploaded(item, queue, save, notify)
        return
    if state == 'youtube-uploading':
        from crosspost import reconcile_youtube
        item['status'] = 'partial-posted'
        item['destinations']['youtube']['status'] = 'upload-uncertain'
        reconcile_youtube(item)
        save(queue)
        return
    if state in ('posting', 'approved'):
        item['status'] = 'publish-uncertain'
        item['reason'] = 'Interrupted publication/approval; no replay allowed.'
        reconcile(item)
        save(queue)
        return
    if state in ('processing', 'preview-sending'):
        item['status'] = 'interrupted-needs-review'
        item['reason'] = 'Previous run interrupted. Operator review required; no automatic retry.'
        save(queue)
        return
    if state == 'queued':
        item['status'] = 'processing'
        save(queue)
        try:
            process(item['url'], item_id=item['id'])
            item['meta_file'] = str(ROOT / 'ready' / f'{item["id"]}.json')
            item['status'] = 'ready'
        except CaptionRequired as e:
            item.update(status='needs-caption', reason=str(e))
            notify(item, 'Caption missing. Please supply your exact caption to the operator; it will not be invented. Queue id: ' + item['id'])
        except ProcessingError as e:
            item.update(status='download-failed', reason=str(e))
            notify(item, 'Download/processing stopped; no automatic retry. Please supply your original video to the operator for --file processing. Queue id: ' + item['id'])
        except Exception:
            item.update(status='download-failed', reason='Unexpected processing failure; stopped safely.')
        save(queue)
    if item['status'] != 'ready':
        return  # FIFO: failed/uncertain items block later items until operator review.
    meta = read(item['meta_file'], None)
    if item.get('approval_nonce') and 'destinations' not in item:
        item['status'] = 'approval-upgrade-required'
        item['reason'] = 'Old Instagram-only card cannot authorize YouTube. Issue a new two-destination preview.'
        save(queue)
        return
    if not meta:
        raise RuntimeError('Metadata is missing.')
    if not item.get('approval_nonce'):
        send_preview(item, meta, queue)
        return
    if datetime.now(timezone.utc) >= datetime.fromisoformat(item['approval_expires_at']):
        item['status'] = 'approval-expired'
        item['approval_state'] = 'expired'
        reconcile(item)
        save(queue)
        return
    event = approved_event(item, events)
    if not event:
        return
    event['consumed_at'] = now()
    write(EVENTS, events)  # An event is single-use, even across crashes.
    try:
        api('answerCallbackQuery', {'callback_query_id': event['callback_id'], 'text': 'Decision received.'})
    except Exception:
        pass  # Old callback acknowledgement can expire before the next 10-minute poll.
    if event['data'].startswith('D:'):
        item['status'] = 'declined'
        item['approval_state'] = 'declined'
        reconcile(item)
        save(queue)
        return
    item['approval_state'] = 'approved'
    item['approved_by_user_id'] = event['user_id']
    item['approved_at'] = now()
    item['status'] = 'approved'
    save(queue)
    publish(item, meta, queue)

if __name__ == '__main__':
    if os.environ.get('WATCHER_ENABLED', '').lower() != 'true':
        print('ig-reel-automation-watcher: DISABLED. No network or posting calls.')
        raise SystemExit(0)
    try:
        with lock():
            tick()
        print('Watcher completed. Inspect private queue state for status; no secrets logged.')
    except Exception:
        print('Watcher stopped safely. Inspect setup/private state. Exception details intentionally suppressed.')
        raise SystemExit(1)
