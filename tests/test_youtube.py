import json
from unittest.mock import Mock
import pytest
from test_automation import state, source, setup_ready
import common
import crosspost
import watcher
import youtube_api as yt

class FakeYouTube:
    uploads = 0
    def channel(self):
        return {'id': 'UC_SYNTHETIC_TEST_ONLY'}
    def upload(self, meta):
        type(self).uploads += 1
        return 'TestVideo01'
    def verify(self, video_id, expected_channel):
        return {'state': 'posted', 'live_url': 'https://www.youtube.com/watch?v=TestVideo01'}
    def latest(self):
        return []

@pytest.fixture
def fake(monkeypatch):
    FakeYouTube.uploads = 0
    monkeypatch.setattr(yt, 'YouTube', FakeYouTube)
    monkeypatch.setattr(crosspost, 'YouTube', FakeYouTube)
    return FakeYouTube

def approved(state, source):
    item, meta = setup_ready(state, source, dual=True)
    crosspost.prepare_preview(item, meta)
    item.update(status='approved', approval_state='approved', approved_content_hash=watcher.fingerprint(meta))
    common.write(item['meta_file'], meta)
    common.write(watcher.QUEUE, [item])
    return item, meta

def options(instagram):
    return dict(save=watcher.save, notify=lambda *a: True, instagram=instagram, fingerprint=watcher.fingerprint)

def successful_ig(item, meta, queue):
    item['destinations']['instagram'].update(status='posted', live_url='https://www.instagram.com/reel/TestOnly/')
    item['status'] = 'partial-posted'
    watcher.save(queue)

def test_dual_upload_records_both(state, source, fake):
    item, meta = approved(state, source)
    crosspost.publish_both(item, meta, [item], **options(successful_ig))
    assert item['status'] == 'posted'
    assert all(d['status'] == 'posted' for d in item['destinations'].values())
    assert fake.uploads == 1

def test_no_approval_no_youtube_upload(state, source, fake):
    item, meta = approved(state, source)
    item['approval_state'] = 'pending'
    with pytest.raises(RuntimeError):
        crosspost.publish_both(item, meta, [item], **options(Mock()))
    assert fake.uploads == 0

def test_channel_or_visibility_change_invalidates_approval(state, source, fake):
    item, meta = approved(state, source)
    meta['youtube']['privacy_status'] = 'private'
    with pytest.raises(RuntimeError):
        crosspost.publish_both(item, meta, [item], **options(Mock()))
    assert fake.uploads == 0

def test_youtube_timeout_preserves_instagram_no_replay(state, source, fake, monkeypatch):
    item, meta = approved(state, source)
    def fail(self, meta):
        type(self).uploads += 1
        raise yt.YouTubeError('Synthetic timeout')
    monkeypatch.setattr(fake, 'upload', fail)
    crosspost.publish_both(item, meta, [item], **options(successful_ig))
    assert item['status'] == 'partial-posted'
    assert item['destinations']['instagram']['status'] == 'posted'
    assert item['destinations']['youtube']['status'] == 'upload-uncertain'
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    watcher.tick()
    assert fake.uploads == 1

def test_pending_verification_only_reads(state, source, fake, monkeypatch):
    item, meta = approved(state, source)
    monkeypatch.setattr(fake, 'verify', lambda *args: {'state': 'pending'})
    crosspost.publish_both(item, meta, [item], **options(successful_ig))
    assert item['status'] == 'youtube-verifying'
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    watcher.tick()
    watcher.tick()
    assert fake.uploads == 1
    assert common.read(watcher.QUEUE, [])[0]['status'] == 'youtube-verifying'

def test_successful_instagram_is_skipped_on_remaining_plan(state, source, fake):
    item, meta = approved(state, source)
    item['destinations']['instagram']['status'] = 'posted'
    crosspost.prepare_preview(item, meta)
    assert item['publish_plan'] == ['youtube']
    item['approved_content_hash'] = watcher.fingerprint(meta)
    ig = Mock()
    crosspost.publish_both(item, meta, [item], **options(ig))
    ig.assert_not_called()
    assert fake.uploads == 1
    assert item['status'] == 'posted'

def test_old_approval_cannot_gain_youtube(state, source, monkeypatch):
    item, meta = setup_ready(state, source)
    monkeypatch.setattr(watcher, 'poll', lambda: None)
    watcher.tick()
    assert common.read(watcher.QUEUE, [])[0]['status'] == 'approval-upgrade-required'

def test_title_is_exact_caption_line_no_invention(state, source, fake):
    item, meta = setup_ready(state, source)
    meta['caption'] = 'My title\nMy exact description'
    yt.prepare(meta)
    assert meta['youtube']['title'] == 'My title'
    assert meta['youtube']['description'] == meta['caption']
    assert meta['youtube']['privacy_status'] == 'public'

def test_long_title_is_not_silently_truncated(state, source, fake):
    item, meta = setup_ready(state, source)
    meta['caption'] = 'X' * 101
    with pytest.raises(yt.YouTubeError, match='title'):
        yt.prepare(meta)

@pytest.mark.parametrize('width,height,duration', [(1920,1080,10), (1080,1920,181)])
def test_no_unauthorized_extra_crop_or_trim(width, height, duration, fake):
    with pytest.raises(yt.YouTubeError, match='No extra crop or trim'):
        yt.prepare({'width': width, 'height': height, 'trimmed_duration_s': duration, 'caption': 'Own'})

def test_attempted_upload_cannot_get_new_preview(state, source, fake):
    item, meta = approved(state, source)
    item['destinations']['youtube']['status'] = 'upload-uncertain'
    with pytest.raises(RuntimeError, match='Reconcile'):
        crosspost.prepare_preview(item, meta)

def test_subprocesses_never_inherit_youtube_secrets(monkeypatch):
    for name in yt.SECRET_NAMES:
        monkeypatch.setenv(name, 'synthetic-placeholder-not-a-credential')
    assert all(name not in common.child_env() for name in yt.SECRET_NAMES)

def test_oauth_wrong_channel_fails(monkeypatch):
    obj = yt.YouTube.__new__(yt.YouTube)
    def get(resource, **params):
        return {'items': [{'id': 'UC_OTHER' if 'mine' in params else 'UC_TARGET'}]}
    monkeypatch.setattr(obj, 'get', get)
    with pytest.raises(yt.YouTubeError, match='does not uniquely match'):
        obj.channel()

def test_public_verification_rejects_private(monkeypatch):
    obj = yt.YouTube.__new__(yt.YouTube)
    monkeypatch.setattr(obj, 'get', lambda *a, **k: {'items': [{'snippet': {'channelId': 'UC_EXPECTED'},
                       'status': {'uploadStatus': 'processed', 'privacyStatus': 'private'}}]})
    assert obj.verify('TestVideo01', 'UC_EXPECTED')['state'] == 'pending'

def test_resumable_upload_sends_public_metadata(state, source, monkeypatch):
    import secrets
    item, meta = setup_ready(state, source)
    meta['youtube'] = {'channel_id': 'UC_EXPECTED', 'privacy_status': 'public',
                       'title': 'Exact title', 'description': 'Exact description'}
    obj = yt.YouTube.__new__(yt.YouTube)
    obj._token = secrets.token_hex(16)  # runtime-only synthetic bearer
    monkeypatch.setattr(obj, 'channel', lambda: {'id': 'UC_EXPECTED'})
    captured = {}
    class InitResponse:
        headers = {'Location': 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=synthetic-test'}
        def __enter__(self): return self
        def __exit__(self, *args): pass
    def initiate(req, **kwargs):
        captured['body'] = json.loads(req.data)
        return InitResponse()
    class UploadResponse:
        status = 200
        def read(self): return b'{"id":"TestVideo01"}'
    class Connection:
        def __init__(self, *args, **kwargs): captured['bytes'] = 0
        def putrequest(self, *args): pass
        def putheader(self, *args): pass
        def endheaders(self): pass
        def send(self, chunk): captured['bytes'] += len(chunk)
        def getresponse(self): return UploadResponse()
        def close(self): pass
    monkeypatch.setattr(yt.urllib.request, 'urlopen', initiate)
    monkeypatch.setattr(yt.http.client, 'HTTPSConnection', Connection)
    assert obj.upload(meta) == 'TestVideo01'
    assert captured['body']['status']['privacyStatus'] == 'public'
    assert captured['body']['snippet']['title'] == 'Exact title'
    assert captured['bytes'] == __import__('pathlib').Path(meta['trimmed_file']).stat().st_size

def test_read_api_errors_hide_sensitive_headers(monkeypatch):
    import secrets
    runtime_token = secrets.token_hex(16)
    def fail(*args, **kwargs):
        raise RuntimeError(runtime_token)
    monkeypatch.setattr(yt.urllib.request, 'urlopen', fail)
    with pytest.raises(yt.YouTubeError) as error:
        yt._json('https://www.googleapis.com/youtube/v3/channels', headers={'Authorization': runtime_token})
    assert runtime_token not in str(error.value)
