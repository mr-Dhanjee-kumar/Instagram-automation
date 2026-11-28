"""YouTube Data API v3. Secrets and resumable session URLs stay in process memory.
No network operation retries an upload. Read-only verification may be repeated.
"""
import http.client
import json
import os
from pathlib import Path
import re
import urllib.parse
import urllib.request

HANDLE = '@Snakeva_blog'
VISIBILITY = 'public'
BASE = 'https://www.googleapis.com/youtube/v3/'
SECRET_NAMES = ('YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN')

class YouTubeError(RuntimeError):
    pass

def _json(url, data=None, headers=None, method=None):
    try:
        req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
        with urllib.request.urlopen(req, timeout=120) as response:
            return json.load(response)
    except Exception:
        raise YouTubeError('YouTube/OAuth request failed safely; no credentials or raw response logged.') from None

class YouTube:
    def __init__(self):
        if not all(os.environ.get(k) for k in SECRET_NAMES):
            raise YouTubeError('Configure the three YouTube OAuth GitHub Secrets. Never paste credentials in chat.')
        self._token = _json('https://oauth2.googleapis.com/token',
            urllib.parse.urlencode({'client_id': os.environ['YOUTUBE_CLIENT_ID'],
                'client_secret': os.environ['YOUTUBE_CLIENT_SECRET'],
                'refresh_token': os.environ['YOUTUBE_REFRESH_TOKEN'], 'grant_type': 'refresh_token'}).encode(),
            {'Content-Type': 'application/x-www-form-urlencoded'}).get('access_token')
        if not self._token:
            raise YouTubeError('OAuth did not return an access token.')

    def get(self, resource, **params):
        return _json(BASE + resource + '?' + urllib.parse.urlencode(params),
                     headers={'Authorization': 'Bearer ' + self._token})

    def channel(self):
        own = self.get('channels', part='id,contentDetails', mine='true').get('items', [])
        target = self.get('channels', part='id', forHandle=HANDLE).get('items', [])
        if len(own) != 1 or len(target) != 1 or own[0]['id'] != target[0]['id']:
            raise YouTubeError('OAuth channel does not uniquely match @Snakeva_blog. No upload allowed.')
        return own[0]

    def upload(self, meta):
        details = meta['youtube']
        channel = self.channel()
        if channel['id'] != details['channel_id'] or details['privacy_status'] != VISIBILITY:
            raise YouTubeError('Approved destination/visibility changed.')
        body = {'snippet': {'title': details['title'], 'description': details['description']},
                'status': {'privacyStatus': VISIBILITY}}
        # Audience/made-for-kids is inherited from channel defaults; never guessed.
        path = Path(meta['trimmed_file'])
        headers = {'Authorization': 'Bearer ' + self._token, 'Content-Type': 'application/json; charset=UTF-8',
                   'X-Upload-Content-Type': 'video/mp4', 'X-Upload-Content-Length': str(path.stat().st_size)}
        connection = None
        try:
            request = urllib.request.Request(
                'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status',
                data=json.dumps(body).encode(), headers=headers, method='POST')
            with urllib.request.urlopen(request, timeout=120) as response:
                session = response.headers['Location']
            parsed = urllib.parse.urlsplit(session)
            if parsed.scheme != 'https' or parsed.netloc not in ('www.googleapis.com', 'youtube.googleapis.com'):
                raise YouTubeError('Untrusted upload endpoint; stopped.')
            connection = http.client.HTTPSConnection(parsed.netloc, timeout=300)
            route = parsed.path + ('?' + parsed.query if parsed.query else '')
            connection.putrequest('PUT', route)
            connection.putheader('Authorization', 'Bearer ' + self._token)
            connection.putheader('Content-Type', 'video/mp4')
            connection.putheader('Content-Length', str(path.stat().st_size))
            connection.endheaders()
            with path.open('rb') as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b''):
                    connection.send(chunk)
            response = connection.getresponse()
            if response.status not in (200, 201):
                raise YouTubeError('Upload returned an unsuccessful/uncertain response; do not retry.')
            result = json.loads(response.read())
            video_id = result.get('id', '')
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
                raise YouTubeError('Upload did not return a valid video id; do not retry.')
            return video_id
        except YouTubeError:
            raise
        except Exception:
            raise YouTubeError('YouTube upload uncertain. Check channel uploads; no automatic retry.') from None
        finally:
            if connection:
                connection.close()

    def verify(self, video_id, expected_channel):
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            raise YouTubeError('Invalid video id.')
        videos = self.get('videos', part='snippet,status,processingDetails', id=video_id).get('items', [])
        if len(videos) != 1:
            return {'state': 'pending'}
        video = videos[0]
        if video.get('snippet', {}).get('channelId') != expected_channel:
            raise YouTubeError('Uploaded video channel mismatch.')
        status = video.get('status', {})
        if status.get('uploadStatus') in ('failed', 'rejected', 'deleted'):
            return {'state': 'failed'}
        if status.get('uploadStatus') == 'processed' and status.get('privacyStatus') == 'public':
            return {'state': 'posted', 'live_url': 'https://www.youtube.com/watch?v=' + video_id}
        return {'state': 'pending', 'privacy_status': status.get('privacyStatus')}

    def latest(self):
        channel = self.channel()
        playlist = channel['contentDetails']['relatedPlaylists']['uploads']
        result = self.get('playlistItems', part='contentDetails', playlistId=playlist, maxResults=10)
        ids = [i.get('contentDetails', {}).get('videoId', '') for i in result.get('items', [])]
        return ['https://www.youtube.com/watch?v=' + i for i in ids if re.fullmatch(r'[A-Za-z0-9_-]{11}', i)]

def prepare(meta):
    """No title is invented: use an explicit title or the exact first caption line."""
    if meta.get('width', 0) > meta.get('height', 0) or meta.get('trimmed_duration_s', 999) > 180:
        raise YouTubeError('Shorts preparation requires square/vertical output <=180s. No extra crop or trim was authorized.')
    old = meta.get('youtube', {})
    title = old.get('title')
    if title is None:
        title = meta['caption'].splitlines()[0] if meta['caption'].splitlines() else ''
    if not title.strip() or len(title) > 100 or any(c in title for c in '<>'):
        raise YouTubeError('Provide an exact YouTube title (1–100 characters, no angle brackets) in ready metadata; it will not be invented/truncated.')
    if len(meta['caption'].encode('utf-8')) > 5000:
        raise YouTubeError('YouTube description too long; owner must edit it.')
    if any(c in meta['caption'] for c in '<>'):
        raise YouTubeError('YouTube description contains unsupported angle brackets; owner must edit it.')
    channel = YouTube().channel()
    meta['youtube'] = {'handle': HANDLE, 'channel_id': channel['id'], 'privacy_status': VISIBILITY,
                       'title': title, 'description': meta['caption']}
    return meta
