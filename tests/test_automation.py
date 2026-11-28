import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common
import process_video as media
import telegram_poll as poller
import watcher
import telegram_api

@pytest.fixture
def state(tmp_path, monkeypatch):
    for module in (common, media, poller, watcher):
        monkeypatch.setattr(module, 'ROOT', tmp_path)
    monkeypatch.setattr(watcher, 'QUEUE', tmp_path / 'queue/queue.json')
    monkeypatch.setattr(watcher, 'EVENTS', tmp_path / 'queue/approvals.json')
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHAT_IDS', '100')
    monkeypatch.setenv('TELEGRAM_ALLOWED_USER_IDS', '200')
    common.init()
    return tmp_path

@pytest.fixture(scope='session')
def source(tmp_path_factory):
    path = tmp_path_factory.mktemp('source') / 'test.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=c=blue:s=1080x1920:r=30:d=4', '-f', 'lavfi', '-i',
                    'sine=frequency=440:duration=4', '-c:v', 'libx264', '-preset', 'ultrafast',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(path)], check=True)
    return path

URL = 'https://www.instagram.com/reel/Original123/'

def message(update=1, msg=5, text=URL, chat=100, user=200):
    return {'update_id': update, 'message': {'message_id': msg, 'chat': {'id': chat},
            'from': {'id': user, 'username': 'owner'}, 'text': text}}

def test_real_hd_processing(state, source):
    meta = media.process(URL, str(source), 'My exact original caption')
    assert meta['original_duration_s'] == 4.0
    assert meta['trimmed_duration_s'] == 3.5
    assert meta['original_duration_s'] - meta['trimmed_duration_s'] == 0.5
    assert (meta['width'], meta['height']) == (1080, 1920)
    assert Path(meta['cover_file']).stat().st_size > 0
    saved = json.loads((state / 'ready/Original123.json').read_text())
    assert set(('original_url', 'caption', 'original_duration_s', 'trimmed_duration_s',
                'trimmed_file', 'cover_file', 'original_file')) <= saved.keys()
    assert saved['caption'] == 'My exact original caption'

@pytest.mark.parametrize('duration', [0.5, 0.6])
def test_short_source_refused(state, tmp_path, duration):
    src = tmp_path / 'short.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    f'color=s=160x240:r=30:d={duration}', str(src)], check=True)
    with pytest.raises(media.ProcessingError, match='0.6 seconds'):
        media.process(URL, str(src), 'Own original')

def test_missing_caption_never_invented(state, source):
    with pytest.raises(media.CaptionRequired):
        media.process(URL, str(source))

def test_empty_caption_is_explicit(state, source):
    assert media.process(URL, str(source), '')['caption'] == ''

def test_subsecond_cover(state, tmp_path):
    src = tmp_path / 'brief.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=s=160x240:r=30:d=0.8', str(src)], check=True)
    meta = media.process(URL, str(src), 'Own')
    assert 0 < meta['cover_timestamp_s'] < meta['trimmed_duration_s']
    assert Path(meta['cover_file']).exists()

def test_links_and_replay_dedupe(state):
    text = URL + ' https://www.instagram.com/p/Other123/?x=y https://evilinstagram.com/reel/No/ https://example.org'
    poller.ingest([message(text=text), message(update=2, text=text)])
    queue = common.read(state / 'queue/queue.json', [])
    assert len(queue) == 2
    assert all(x['status'] == 'queued' for x in queue)
    assert common.read(state / 'queue/offset.json', {})['offset'] == 3
    assert queue[0]['from'] == 'owner'

def test_message_ids_are_per_chat(state, monkeypatch):
    monkeypatch.setenv('TELEGRAM_ALLOWED_CHAT_IDS', '100,101')
    poller.ingest([message(), message(update=2, chat=101)])
    assert len(common.read(state / 'queue/queue.json', [])) == 2

def test_unauthorized_messages_ignored(state):
    poller.ingest([message(user=999), message(update=2, chat=999)])
    assert common.read(state / 'queue/queue.json', []) == []
    assert common.read(state / 'queue/offset.json', {})['offset'] == 3

def test_callback_is_only_queued(state):
    callback = {'update_id': 3, 'callback_query': {'id': 'event1', 'from': {'id': 200},
                'message': {'message_id': 8, 'chat': {'id': 100}}, 'data': 'A:nonce'}}
    poller.ingest([callback, callback])
    events = common.read(state / 'queue/approvals.json', [])
    assert len(events) == 1
    assert events[0]['data'] == 'A:nonce'

def test_callback_requires_matching_preview():
    item = {'chat_id': 100, 'preview_message_id': 8, 'approval_nonce': 'nonce'}
    assert watcher.approved_event(item, [{'chat_id': 100, 'preview_message_id': 7, 'data': 'A:nonce'}]) is None
    assert watcher.approved_event(item, [{'chat_id': 101, 'preview_message_id': 8, 'data': 'A:nonce'}]) is None
    assert watcher.approved_event(item, [{'chat_id': 100, 'preview_message_id': 8, 'data': 'A:nonce', 'consumed_at': 'earlier'}]) is None

def test_download_failure_has_no_retry(state, monkeypatch):
    calls = []
    def fail(args):
        calls.append(args)
        raise media.ProcessingError('failed')
    monkeypatch.setattr(media, 'run', fail)
    with pytest.raises(media.ProcessingError, match='STOP'):
        media.process(URL)
    assert len(calls) == 1
    assert '--retries' in calls[0] and '--extractor-retries' in calls[0]

def setup_ready(state, source, dual=False):
    meta = media.process(URL, str(source), 'Original')
    item = {'id': 'Original123', 'url': URL, 'chat_id': 100, 'status': 'ready',
            'meta_file': str(state / 'ready/Original123.json'), 'approval_nonce': 'nonce',
            'approval_expires_at': '2099-01-01T00:00:00+00:00', 'preview_message_id': 8,
            'approval_state': 'pending', 'approved_content_hash': watcher.fingerprint(meta)}
    if dual:
        item['destinations'] = {'instagram': {'status': 'pending'}, 'youtube': {'status': 'pending'}}
        item['publish_plan'] = ['instagram', 'youtube']
    common.write(watcher.QUEUE, [item])
    return item, meta

def test_no_callback_no_post(state, source, monkeypatch):
    setup_ready(state, source)
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    publish = Mock()
    monkeypatch.setattr(watcher, 'publish', publish)
    watcher.tick()
    publish.assert_not_called()

def test_decline_never_posts_and_checks_latest(state, source, monkeypatch):
    item, meta = setup_ready(state, source, dual=True)
    common.write(watcher.EVENTS, [{'callback_id': 'one', 'chat_id': 100, 'user_id': 200,
                                 'preview_message_id': 8, 'data': 'D:nonce'}])
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    monkeypatch.setattr(watcher, 'api', lambda *a, **k: {})
    monkeypatch.setattr(watcher, 'adapter', lambda *a: {'posts': []})
    publish = Mock()
    monkeypatch.setattr(watcher, 'publish', publish)
    watcher.tick()
    saved = common.read(watcher.QUEUE, [])[0]
    assert saved['status'] == 'declined'
    assert 'latest_posts_checked_at' in saved
    publish.assert_not_called()

def test_fresh_callback_publishes_once(state, source, monkeypatch):
    setup_ready(state, source, dual=True)
    common.write(watcher.EVENTS, [{'callback_id': 'one', 'chat_id': 100, 'user_id': 200,
                                 'preview_message_id': 8, 'data': 'A:nonce'}])
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    monkeypatch.setattr(watcher, 'api', lambda *a, **k: {})
    published = []
    def publish(item, meta, queue):
        published.append(item['id'])
        item['status'] = 'posted'
        watcher.save(queue)
    monkeypatch.setattr(watcher, 'publish', publish)
    watcher.tick()
    watcher.tick()
    assert published == ['Original123']
    assert common.read(watcher.EVENTS, [])[0]['consumed_at']

def test_changed_caption_invalidates_approval(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    monkeypatch.setattr(watcher, 'preflight', lambda: None)
    item.update(status='approved', approval_state='approved')
    meta['caption'] = 'Changed'
    watcher.publish(item, meta, [item])
    assert item['status'] == 'content-changed'

def test_expiry_requires_latest_check(state, source, monkeypatch):
    item, meta = setup_ready(state, source, dual=True)
    item['approval_expires_at'] = '2000-01-01T00:00:00+00:00'
    common.write(watcher.QUEUE, [item])
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    monkeypatch.setattr(watcher, 'adapter', lambda *a: {'posts': []})
    watcher.tick()
    saved = common.read(watcher.QUEUE, [])[0]
    assert saved['status'] == 'approval-expired'
    assert 'latest_posts_checked_at' in saved

def test_interrupted_publish_never_retried(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    item['status'] = 'posting'
    common.write(watcher.QUEUE, [item])
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    monkeypatch.setattr(watcher, 'adapter', lambda *a: {'posts': []})
    publish = Mock()
    monkeypatch.setattr(watcher, 'publish', publish)
    watcher.tick()
    watcher.tick()
    assert common.read(watcher.QUEUE, [])[0]['status'] == 'publish-uncertain'
    publish.assert_not_called()

def test_publish_timeout_never_retries(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    item.update(status='approved', approval_state='approved')
    monkeypatch.setattr(watcher, 'preflight', lambda: None)
    monkeypatch.setattr(watcher, 'adapter', lambda *a: {'posts': []})
    def timeout(*a, **k):
        raise subprocess.TimeoutExpired('instagram-cli', 300)
    monkeypatch.setattr(watcher.subprocess, 'run', timeout)
    watcher.publish(item, meta, [item])
    assert item['status'] == 'publish-uncertain'
    assert 'latest_posts_checked_at' in item

def test_cli_success_requires_live_reel_verification(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    item.update(status='approved', approval_state='approved')
    monkeypatch.setattr(watcher, 'preflight', lambda: None)
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(watcher, 'adapter', lambda *a: {'posted': True, 'account_id': common.ACCOUNT_ID,
                         'media_type': 'REELS', 'permalink': 'https://www.instagram.com/reel/Verified123/'})
    monkeypatch.setattr(watcher, 'notify', lambda *a: True)
    watcher.publish(item, meta, [item])
    assert item['status'] == 'posted'
    assert item['live_url'].endswith('/Verified123/')

def test_telegram_exception_never_exposes_url(monkeypatch):
    import secrets
    runtime_dummy = secrets.token_hex(20)  # Synthetic, generated in memory; not a real token.
    monkeypatch.setattr(telegram_api, 'telegram_token', lambda: runtime_dummy)
    def fail(req, **kwargs):
        raise RuntimeError(req.full_url)
    monkeypatch.setattr(telegram_api.urllib.request, 'urlopen', fail)
    with pytest.raises(telegram_api.TelegramError) as err:
        telegram_api.api('getMe')
    assert runtime_dummy not in str(err.value)

def test_disabled_watcher_no_credentials_needed(state):
    script = Path(watcher.__file__)
    env = dict(os.environ, WATCHER_ENABLED='false', REEL_DATA_DIR=str(state))
    env.pop('TELEGRAM_BOT_TOKEN', None)
    result = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert 'DISABLED' in result.stdout

def test_link_case_preserves_shortcode():
    assert poller.extract_links('HTTPS://WWW.INSTAGRAM.COM/REEL/AbC_123/') == ['https://www.instagram.com/reel/AbC_123/']

def test_first_blocked_item_stops_fifo(state, monkeypatch):
    common.write(watcher.QUEUE, [{'id': 'first', 'status': 'download-failed'},
                                 {'id': 'second', 'status': 'queued', 'url': URL}])
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    process = Mock()
    monkeypatch.setattr(watcher, 'process', process)
    watcher.tick()
    process.assert_not_called()
    assert common.read(watcher.QUEUE, [])[1]['status'] == 'queued'

def test_failed_latest_lookup_clears_stale_success(monkeypatch):
    item = {'latest_posts_checked_at': 'old', 'latest_post_links': ['old']}
    def fail(*args):
        raise RuntimeError('failure')
    monkeypatch.setattr(watcher, 'adapter', fail)
    watcher.reconcile(item)
    assert 'latest_posts_checked_at' not in item
    assert 'latest_post_links' not in item

def test_no_forged_internal_approval_flag(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    monkeypatch.setattr(watcher, 'preflight', lambda: None)
    with pytest.raises(RuntimeError, match='No valid per-post approval'):
        watcher.publish(item, meta, [item])

def test_feed_only_result_not_marked_posted(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    item.update(status='approved', approval_state='approved')
    monkeypatch.setattr(watcher, 'preflight', lambda: None)
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0))
    def adapter(name, args):
        if name == 'IG_LATEST_COMMAND_JSON':
            return {'posts': []}
        return {'posted': True, 'account_id': common.ACCOUNT_ID, 'media_type': 'FEED',
                'permalink': 'https://www.instagram.com/p/Feed123/'}
    monkeypatch.setattr(watcher, 'adapter', adapter)
    watcher.publish(item, meta, [item])
    assert item['status'] == 'publish-uncertain'
