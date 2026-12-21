"""Keep the owner dashboard session stable across local service restarts."""
import re
import secrets
from urllib.parse import urlsplit

KEY_PATTERN=re.compile(r'[A-Za-z0-9_-]{43,128}')

def dashboard_key(data,port):
    path=data/'dashboard-key.txt'
    if path.exists():
        key=path.read_text(encoding='utf-8').strip()
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError('Invalid dashboard-key.txt; restore or explicitly reset the owner key.')
        return key
    # Preserve the currently valid session when upgrading an existing installation.
    key=None
    previous=data/'dashboard-url.txt'
    if previous.exists():
        parsed=urlsplit(previous.read_text(encoding='utf-8').strip())
        if parsed.scheme=='http' and parsed.netloc==f'127.0.0.1:{port}' and parsed.path=='/' and KEY_PATTERN.fullmatch(parsed.fragment):
            key=parsed.fragment
    key=key or secrets.token_urlsafe(32)
    try:
        with path.open('x',encoding='utf-8') as stream: stream.write(key)
    except FileExistsError:
        return dashboard_key(data,port)
    return key
