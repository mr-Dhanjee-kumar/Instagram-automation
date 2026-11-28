import json
from pathlib import Path
import secrets
import urllib.request
import urllib.parse
from credentials import telegram_token

class TelegramError(RuntimeError):
    pass

def api(method, data=None, file=None):
    # urllib errors can contain the token-bearing URL. Never propagate/print them.
    payload = dict(data or {})
    try:
        if file:
            field, path = file
            path = Path(path)
            if path.stat().st_size > 49 * 1024 * 1024:
                raise TelegramError('Preview exceeds safe Telegram upload limit; no approval card was sent.')
            boundary = secrets.token_hex(24)
            chunks = []
            for k, v in payload.items():
                chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="preview.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode())
            chunks.extend([path.read_bytes(), f'\r\n--{boundary}--\r\n'.encode()])
            body = b''.join(chunks)
            content_type = f'multipart/form-data; boundary={boundary}'
        else:
            body = json.dumps(payload).encode()
            content_type = 'application/json'
        request = urllib.request.Request('https://api.telegram.org/bot' + telegram_token() + '/' + method,
                                         data=body, headers={'Content-Type': content_type})
        with urllib.request.urlopen(request, timeout=180 if file else 40) as res:
            response = json.load(res)
        if not response.get('ok'):
            raise TelegramError('Telegram request failed; inspect configuration, not raw network traces.')
        return response['result']
    except TelegramError:
        raise
    except Exception:
        raise TelegramError('Telegram request failed or timed out; request delivery may be uncertain.') from None

def allowed(chat_id, user_id):
    import os
    chats = {x.strip() for x in os.environ.get('TELEGRAM_ALLOWED_CHAT_IDS', '').split(',') if x.strip()}
    users = {x.strip() for x in os.environ.get('TELEGRAM_ALLOWED_USER_IDS', '').split(',') if x.strip()}
    return str(chat_id) in chats and str(user_id) in users
