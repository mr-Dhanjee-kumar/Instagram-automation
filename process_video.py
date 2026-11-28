"""Download/process only. No Telegram calls and no publishing code."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from common import ROOT, child_env, init, now, write

class ProcessingError(RuntimeError):
    pass

class CaptionRequired(ProcessingError):
    pass

def run(args):
    try:
        return subprocess.run(args, check=True, capture_output=True, timeout=1800,
                              env=child_env()).stdout
    except (subprocess.SubprocessError, OSError):
        raise ProcessingError('Media command failed; processing stopped, no automatic retry.') from None

def probe(path):
    data = json.loads(run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)]))
    video = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
    if not video:
        raise ProcessingError('Source has no video stream.')
    return float(video.get('duration') or data['format']['duration']), video

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def process(url, local_file=None, caption=None, item_id=None):
    init()
    match = re.fullmatch(r'https?://(?:www\.)?instagram\.com/(?:reel|reels|p)/([A-Za-z0-9_-]+)/?(?:\?[^\s]*)?', url, re.I)
    if not match:
        raise ProcessingError('Use an Instagram reel, reels, or p link.')
    ident = item_id or match.group(1)
    if not re.fullmatch(r'[A-Za-z0-9_-]+', ident):
        raise ProcessingError('Unsafe item id.')
    dest = ROOT / 'downloads'
    info_path = dest / f'{ident}.info.json'
    if local_file:
        source = Path(local_file).expanduser().resolve()
        if not source.is_file():
            raise ProcessingError('Original local video file not found.')
        target = dest / f'{ident}_original{source.suffix or ".mp4"}'
        if source != target.resolve():
            shutil.copyfile(source, target)
        source = target
        info = {'original_url': url, 'source': 'owner-supplied-file'}
        if caption is not None:
            info['description'] = caption
        write(info_path, info)
    else:
        try:
            run([sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-playlist',
                 '--retries', '0', '--fragment-retries', '0', '--extractor-retries', '0',
                 '-f', 'bestvideo[height=1080]+bestaudio/bestvideo[height<=1080]+bestaudio/best',
                 '--merge-output-format', 'mp4', '--write-info-json', '--no-write-playlist',
                 '-o', str(dest / f'{ident}.%(ext)s'), '--', url])
        except ProcessingError:
            raise ProcessingError('Instagram download failed (private/login-required/blocked/unavailable). STOP. Supply your original with --file; no blind retry.') from None
        info = json.loads(info_path.read_text()) if info_path.exists() else {}
        candidates = [p for p in dest.glob(f'{ident}.*') if p.suffix.lower() in ('.mp4', '.mkv', '.webm', '.mov')]
        if len(candidates) != 1:
            raise ProcessingError('Could not uniquely identify downloaded video.')
        source = candidates[0]
    if caption is None:
        caption = info.get('description')
    if caption is None:
        raise CaptionRequired('Caption unavailable. Provide --caption explicitly; nothing was invented.')
    duration, before = probe(source)
    if duration <= 0.6:
        raise ProcessingError('Video is 0.6 seconds or shorter; refusing to trim 0.5 seconds.')
    output = ROOT / 'ready' / f'{ident}_trimmed.mp4'
    cover = ROOT / 'ready' / f'{ident}_cover.jpg'
    target_duration = duration - 0.5
    run(['ffmpeg', '-v', 'error', '-y', '-i', str(source), '-t', f'{target_duration:.9f}',
         '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
         '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(output)])
    actual, after = probe(output)
    # No scaling. Account for display rotation, which ffmpeg autorotates by default.
    def dimensions(stream):
        w, h = stream['width'], stream['height']
        rotation = next((s.get('rotation', 0) for s in stream.get('side_data_list', []) if 'rotation' in s), 0)
        if abs(int(rotation)) % 180 == 90:
            w, h = h, w
        return w, h
    if dimensions(before) != dimensions(after):
        output.unlink(missing_ok=True)
        raise ProcessingError('Display resolution changed unexpectedly; refusing output.')
    fps = float(Fraction(before.get('avg_frame_rate', '30/1')) or 30)
    if abs(actual - target_duration) > max(1 / fps + 0.025, 0.05):
        raise ProcessingError('Trim duration is outside one-frame/container tolerance; stopped.')
    seek = 1.0 if actual > 1.05 else actual / 2
    run(['ffmpeg', '-v', 'error', '-y', '-ss', str(seek), '-i', str(output),
         '-frames:v', '1', '-q:v', '2', str(cover)])
    if not cover.exists() or not cover.stat().st_size:
        raise ProcessingError('Cover generation failed.')
    meta = {'original_url': url, 'caption': caption, 'original_duration_s': duration,
            'trimmed_duration_s': actual, 'trimmed_file': str(output), 'cover_file': str(cover),
            'original_file': str(source), 'target_duration_s': target_duration,
            'cover_timestamp_s': seek, 'width': after['width'], 'height': after['height'],
            'sha256': sha(output), 'cover_sha256': sha(cover), 'prepared_at': now()}
    write(ROOT / 'ready' / f'{ident}.json', meta)
    return meta

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url', required=True)
    p.add_argument('--file')
    p.add_argument('--caption', default=None)
    p.add_argument('--id', help='Queue item id for operator recovery')
    args = p.parse_args()
    try:
        result = process(args.url, args.file, args.caption, args.id)
        print(json.dumps(result, indent=2))
    except ProcessingError as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print('Unexpected media failure; stopped safely. No automatic retry.', file=sys.stderr)
        raise SystemExit(1)
