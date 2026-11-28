"""Only queues links and callback events. Never downloads or publishes."""
import re
from common import ROOT, init, lock, now, read, write
from telegram_api import api, allowed

LINK = re.compile(r'(?<![\w./-])(?:https?://)?(?:www\.)?instagram\.com/(?:reel|reels|p)/([A-Za-z0-9_-]+)(?:/)?', re.I)

def extract_links(text):
    return list(dict.fromkeys('https://www.instagram.com/' + m.group(0).lower().split('instagram.com/', 1)[-1].split('/', 1)[0] + '/' + m.group(1) + '/' for m in LINK.finditer(text)))

def ingest(updates):
    queue_path = ROOT / 'queue/queue.json'
    offset_path = ROOT / 'queue/offset.json'
    events_path = ROOT / 'queue/approvals.json'
    queue = read(queue_path, [])
    events = read(events_path, [])
    offset = read(offset_path, {'offset': 0})['offset']
    seen = {(i['chat_id'], i['message_id']) for i in queue}
    event_ids = {e['callback_id'] for e in events}
    for u in sorted(updates, key=lambda x: x['update_id']):
        if u['update_id'] < offset:
            continue
        message = u.get('message')
        if message and allowed(message['chat']['id'], message.get('from', {}).get('id')):
            key = (message['chat']['id'], message['message_id'])
            if key not in seen:
                text = message.get('text', message.get('caption', ''))
                # One row per link, same source message. Replayed messages create no new rows.
                for index, url in enumerate(extract_links(text)):
                    queue.append({'id': f'{key[0]}_{key[1]}_{index}', 'url': url,
                                  'message_id': key[1], 'chat_id': key[0],
                                  'from': message.get('from', {}).get('username', ''),
                                  'text': text, 'received_at': now(), 'status': 'queued'})
                seen.add(key)
        cb = u.get('callback_query')
        if cb:
            msg = cb.get('message', {})
            chat = msg.get('chat', {}).get('id')
            if allowed(chat, cb.get('from', {}).get('id')) and cb['id'] not in event_ids:
                events.append({'callback_id': cb['id'], 'data': cb.get('data', ''),
                               'chat_id': chat, 'user_id': cb['from']['id'],
                               'preview_message_id': msg.get('message_id'), 'received_at': now()})
                event_ids.add(cb['id'])
        # Persist data before acknowledging the update via the next offset.
        write(queue_path, queue)
        write(events_path, events)
        offset = max(offset, u['update_id'] + 1)
        write(offset_path, {'offset': offset})
    return len(queue)

def poll():
    init()
    # Never delete a webhook silently: operator must explicitly remove an old one.
    if api('getWebhookInfo').get('url'):
        raise RuntimeError('An existing Telegram webhook is configured. Remove it explicitly before polling.')
    offset = read(ROOT / 'queue/offset.json', {'offset': 0})['offset']
    updates = api('getUpdates', {'offset': offset, 'timeout': 0,
                                'allowed_updates': ['message', 'callback_query']})
    return ingest(updates)

if __name__ == '__main__':
    try:
        with lock():
            print(f'Queue entries: {poll()}')
    except Exception:
        print('Polling stopped safely. Check credential, allowlists, webhook, and connectivity. No secrets logged.')
        raise SystemExit(1)
