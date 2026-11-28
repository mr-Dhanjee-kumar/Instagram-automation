"""Read-only checks for configured Telegram, YouTube, and Instagram access."""
import json
import os
import shutil
import subprocess

from common import ACCOUNT_ID, child_env
from credentials import CredentialError
from telegram_api import TelegramError, api
from youtube_api import YouTube, YouTubeError


def instagram_recent_posts():
    try:
        argv = json.loads(os.environ.get('IG_LATEST_COMMAND_JSON', '[]'))
    except json.JSONDecodeError:
        return 'failed: IG_LATEST_COMMAND_JSON is not valid JSON'
    if not isinstance(argv, list) or not argv or not all(isinstance(arg, str) for arg in argv):
        return 'failed: configure IG_LATEST_COMMAND_JSON as a JSON argv array'
    if not shutil.which(argv[0]):
        return 'failed: Instagram recent-posts adapter executable is unavailable'
    try:
        result = subprocess.run(
            argv + ['--account-id', ACCOUNT_ID],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
            env=child_env(),
        )
    except subprocess.TimeoutExpired:
        return 'failed: Instagram recent-posts adapter timed out'
    except (OSError, subprocess.SubprocessError):
        return 'failed: Instagram recent-posts adapter command failed'
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError:
        return 'failed: Instagram recent-posts adapter returned invalid JSON'
    if not isinstance(response, dict) or not isinstance(response.get('posts'), list):
        return 'failed: Instagram adapter response must contain a posts array'
    return 'ok'


def main():
    results = {
        'telegram_bot_auth': 'not checked',
        'youtube_oauth_and_channel': 'not checked',
        'instagram_cli_available': 'available' if shutil.which('instagram-cli') else 'missing',
        'instagram_recent_posts_adapter': 'not checked',
        'instagram_contract_confirmed': 'confirmed' if os.environ.get('INSTAGRAM_CLI_CONTRACT_CONFIRMED') == 'true' else 'not confirmed',
        'publishing_test': 'not run; this checker is read-only',
    }

    try:
        api('getMe')
        results['telegram_bot_auth'] = 'ok'
    except CredentialError:
        results['telegram_bot_auth'] = 'failed: configure TELEGRAM_BOT_TOKEN'
    except TelegramError:
        results['telegram_bot_auth'] = 'failed: Telegram rejected the request or is unreachable'

    try:
        YouTube().channel()
        results['youtube_oauth_and_channel'] = 'ok'
    except YouTubeError:
        results['youtube_oauth_and_channel'] = 'failed: check YouTube OAuth secrets, consent, and target channel'

    results['instagram_recent_posts_adapter'] = instagram_recent_posts()
    print(json.dumps(results, indent=2))

    required = (
        results['telegram_bot_auth'] == 'ok',
        results['youtube_oauth_and_channel'] == 'ok',
        results['instagram_cli_available'] == 'available',
        results['instagram_recent_posts_adapter'] == 'ok',
    )
    return 0 if all(required) else 1


if __name__ == '__main__':
    raise SystemExit(main())
