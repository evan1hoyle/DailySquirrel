"""Six-digit login codes, emailed to admins after their password.

They only live in memory, so a restart just means logging in again.
"""
import hashlib
import hmac
import secrets
import threading
import time

from accounts import Refused

MINUTES, TRIES = 10, 5
_waiting, _lock = {}, threading.Lock()


def _hash(ticket, code):
    return hashlib.sha256(f'{ticket}:{code}'.encode()).digest()


def create(user, mark):
    """mark is anything that changes with the password, so a code stops working when the password does."""
    ticket, code = secrets.token_urlsafe(24), f'{secrets.randbelow(10 ** 6):06}'
    with _lock:
        for t in [t for t, w in _waiting.items() if w['expires'] < time.time()]:
            del _waiting[t]
        _waiting[ticket] = {'user': user, 'mark': mark, 'hash': _hash(ticket, code), 'tries': 0, 'expires': time.time() + MINUTES * 60}
    return ticket, code


def check(ticket, code):
    """The (user, mark) this code was made for. Each code works once."""
    with _lock:
        entry = _waiting.get(ticket) if isinstance(ticket, str) else None
        if not entry or entry['expires'] < time.time():
            raise Refused('That code has expired. Log in again to get a new one.', 401)
        guess = ''.join(str(code).split())[:20].encode('utf-8', 'replace').decode()
        if hmac.compare_digest(entry['hash'], _hash(ticket, guess)):
            del _waiting[ticket]
            return entry['user'], entry['mark']
        entry['tries'] += 1
        if entry['tries'] < TRIES:
            raise Refused("That code isn't right. Check the newest email.", 401)
        del _waiting[ticket]
        raise Refused('Too many wrong codes. Log in again to get a new one.', 401)
