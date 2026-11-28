"""GitHub Actions decrypts the Secret into this process's transient environment.
Never write it, print it, return it in diagnostics, or pass it to a subprocess.
"""
import os

class CredentialError(RuntimeError):
    pass

def telegram_token():
    value = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    if not value or ':' not in value or any(c.isspace() for c in value):
        raise CredentialError('Configure TELEGRAM_BOT_TOKEN in GitHub Actions Secrets.')
    return value
