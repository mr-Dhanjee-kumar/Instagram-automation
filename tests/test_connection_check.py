import json

import connection_check


def test_connection_check_uses_only_read_operations(monkeypatch, capsys):
    calls = []

    def telegram_api(method):
        calls.append(('telegram', method))
        return {}

    class FakeYouTube:
        def channel(self):
            calls.append(('youtube', 'channel'))
            return {'id': 'UC_TEST'}

    monkeypatch.setattr(connection_check, 'api', telegram_api)
    monkeypatch.setattr(connection_check, 'YouTube', FakeYouTube)
    monkeypatch.setattr(connection_check.shutil, 'which', lambda _: '/usr/bin/instagram-cli')
    monkeypatch.setattr(connection_check, 'instagram_recent_posts', lambda: 'ok')
    monkeypatch.setenv('INSTAGRAM_CLI_CONTRACT_CONFIRMED', 'true')

    assert connection_check.main() == 0
    result = json.loads(capsys.readouterr().out)

    assert calls == [('telegram', 'getMe'), ('youtube', 'channel')]
    assert result['publishing_test'] == 'not run; this checker is read-only'
    assert result['instagram_contract_confirmed'] == 'confirmed'
