"""Run on YOUR trusted desktop, not Actions/Arena. Browser OAuth -> GitHub Secrets.
Requires a Google Desktop OAuth client, Python, gh, and an authenticated gh session.
No token files, pasted auth codes, or credential stdout.
"""
import argparse
import base64
import getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import secrets
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from common import child_env
from youtube_api import YouTube, _json

SCOPES = 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='owner/private-repo; not a credential')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo):
        raise RuntimeError('Invalid repository name.')
    if not sys.stdin.isatty() or not shutil.which('gh'):
        raise RuntimeError('Use an interactive terminal on your trusted desktop with gh installed.')
    subprocess.run(['gh', 'auth', 'status'], check=True, capture_output=True, env=child_env())
    client_id = getpass.getpass('Google Desktop OAuth client ID (hidden): ').strip()
    client_secret = getpass.getpass('Google Desktop OAuth client secret (hidden): ').strip()
    if not client_id or not client_secret:
        raise RuntimeError('OAuth client credentials missing.')
    csrf = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    result = {}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # callback query contains sensitive code; never log it
        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            values = urllib.parse.parse_qs(parsed.query)
            if parsed.path != '/oauth/callback' or values.get('state', [''])[0] != csrf:
                self.send_response(400)
                self.end_headers()
                return
            result['code'] = values.get('code', [''])[0]
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b'Authorization received. Return to your terminal. No credentials are displayed here.')
    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        server.timeout = 180
        redirect = f'http://127.0.0.1:{server.server_port}/oauth/callback'
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urllib.parse.urlencode({
            'client_id': client_id, 'redirect_uri': redirect, 'response_type': 'code',
            'scope': SCOPES, 'state': csrf, 'code_challenge': challenge, 'code_challenge_method': 'S256',
            'access_type': 'offline', 'prompt': 'consent select_account'})
        if not webbrowser.open(url):
            raise RuntimeError('Cannot open local browser. Use a desktop with a working browser.')
        print('Complete Google consent in your local browser. Select the @Snakeva_blog channel.')
        server.handle_request()
    if not result.get('code'):
        raise RuntimeError('Consent failed or timed out; no credentials saved.')
    tokens = _json('https://oauth2.googleapis.com/token', urllib.parse.urlencode({
        'client_id': client_id, 'client_secret': client_secret, 'code': result['code'],
        'code_verifier': verifier, 'redirect_uri': redirect, 'grant_type': 'authorization_code'}).encode(),
        {'Content-Type': 'application/x-www-form-urlencoded'})
    if not tokens.get('refresh_token') or not tokens.get('access_token'):
        raise RuntimeError('Offline OAuth credentials missing. No credentials saved.')
    session = YouTube.__new__(YouTube)
    session._token = tokens['access_token']
    channel = session.channel()  # Must match public handle AND authorized channel before saving.
    for name, value in {'YOUTUBE_CLIENT_ID': client_id, 'YOUTUBE_CLIENT_SECRET': client_secret,
                        'YOUTUBE_REFRESH_TOKEN': tokens['refresh_token']}.items():
        subprocess.run(['gh', 'secret', 'set', name, '--repo', args.repo], input=value.encode(),
                       capture_output=True, check=True, env=child_env())
    print('Verified @Snakeva_blog channel: ' + channel['id'])
    print('Three encrypted GitHub Secrets saved via stdin. Watcher remains disabled. No tokens displayed.')

if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt):
        print('OAuth setup stopped safely. Check local browser, gh authentication, Google client/scopes and channel selection. No credential details logged.')
        raise SystemExit(1)
