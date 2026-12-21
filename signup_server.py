"""Newsletter sign-up API for chesteracornson.com. Caddy forwards /api/* here.

Addresses are never written to disk or logged. The confirmation link carries the address in a
signed token, and only a confirmed address is saved, in Resend.
"""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import resend_api as resend

PORT = int(os.environ.get('PORT', '4100'))
SECRET = os.environ.get('SIGNUP_SECRET', '').encode()
LINK_HOURS = 24
HOUR, DAY = 3600, 86400
# Resend's free plan allows 100 single emails a day; stay below it.
MAX_CONFIRMATIONS_PER_DAY = 80
EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")

_hits, _lock = {}, threading.Lock()


def allow(key, limit, seconds):
    """Rate limit, in memory only. Keys are hashed so no address or IP is kept as text."""
    key, now = hmac.digest(SECRET, key.encode(), 'sha256'), time.time()
    with _lock:
        if len(_hits) > 5000:
            for k in [k for k, (_, expires) in _hits.items() if expires < now]:
                del _hits[k]
        times = [t for t in _hits.get(key, ([], 0))[0] if t > now - seconds]
        if len(times) >= limit:
            return False
        _hits[key] = (times + [now], now + seconds)
        return True


def sign(data):
    return base64.urlsafe_b64encode(hmac.digest(SECRET, b'confirm:' + data, hashlib.sha256)).decode().rstrip('=')


def make_token(email):
    data = base64.urlsafe_b64encode(f'{int(time.time()) + LINK_HOURS * HOUR}|{email}'.encode()).rstrip(b'=')
    return f'{data.decode()}.{sign(data)}'


def read_token(token):
    """The address in a valid, unexpired token, otherwise None."""
    try:
        data, signature = token.encode('ascii').split(b'.')
        if not hmac.compare_digest(signature, sign(data).encode()):
            return None
        expires, email = base64.urlsafe_b64decode(data + b'=' * (-len(data) % 4)).decode().split('|', 1)
        return email if int(expires) > time.time() else None
    except ValueError:
        return None


def send_confirmation(email):
    # The token sits after the # so browsers never send it to the web server or its logs.
    link = f'{resend.SITE_URL}/confirm.html#{make_token(email)}'
    resend.call('POST', '/emails', {
        'from': resend.MAIL_FROM, 'to': [email], 'subject': 'Confirm your Daily Squirrel 🐿️',
        'text': f'Chester needs to know it was you!\n\nConfirm your Daily Squirrel emails:\n{link}\n\n'
                f'The link works for {LINK_HOURS} hours. If you did not ask for this, ignore this email.',
        'html': f'''<div style="font-family:Arial,sans-serif;color:#333;max-width:500px">
<h2 style="color:#8B4513">🐿️ One quick squeak...</h2>
<p>Someone (hopefully you) asked Chester for a daily squirrel photo and fact.</p>
<p><a href="{html.escape(link)}" style="display:inline-block;padding:12px 22px;background:#8B4513;color:#fff;text-decoration:none;border-radius:5px;font-weight:bold">Yes, send me squirrels</a></p>
<p style="font-size:.85em;color:#777">The link works for {LINK_HOURS} hours. If you did not ask for this, ignore this email.</p></div>'''})


def subscribe(email):
    contact = None
    try:
        contact = resend.call('POST', '/contacts', {'email': email, 'unsubscribed': False,
                                                    'segments': [{'id': resend.SEGMENT_ID}]}).get('id')
    except resend.ResendError as e:
        if e.status in (401, 403, 429) or e.status >= 500:
            raise
        # Otherwise the contact probably exists already.
    contact = contact or resend.find_contact(email)
    if not contact:
        raise RuntimeError('contact was not saved')
    # Someone who unsubscribed earlier, or was added without the list, is put back on it.
    resend.call('PATCH', f'/contacts/{contact}', {'unsubscribed': False})
    resend.call('POST', f'/contacts/{contact}/segments/{resend.SEGMENT_ID}')


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = 'squirrel', ''
    timeout = 15

    def log_message(self, *args):
        pass  # no request logging

    def reply(self, status, **body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == '/api/health':
            return self.reply(200, ok=True)
        self.reply(404, error='Not found.')

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            length = -1
        # Requiring JSON stops other websites from submitting this form from a visitor's browser.
        if not 0 <= length <= 4096 or self.headers.get_content_type() != 'application/json':
            return self.reply(400, error='Bad request.')
        try:
            body = json.loads(self.rfile.read(length))
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.reply(400, error='Bad request.')
        route = {'/api/subscribe': self.subscribe, '/api/confirm': self.confirm}.get(self.path)
        if not route:
            return self.reply(404, error='Not found.')
        try:
            route(body)
        except Exception as e:
            reason = e if isinstance(e, resend.ResendError) else type(e).__name__
            print(f'{self.path}: {reason}', file=sys.stderr, flush=True)
            self.reply(502, error='Chester dropped his acorns. Please try again later.')

    def ip(self):
        # Caddy sets this header itself, so the last entry is the real visitor.
        return self.headers.get('X-Forwarded-For', self.client_address[0]).split(',')[-1].strip()

    def subscribe(self, body):
        email = str(body.get('email', '')).strip().lower()
        if len(email) > 254 or not EMAIL.fullmatch(email):
            return self.reply(400, error='That email address does not look right.')
        if body.get('nickname'):  # hidden field that only bots fill in
            return self.reply(200, ok=True)
        if not allow('ip:' + self.ip(), 5, HOUR):
            return self.reply(429, error='Too many tries. Please wait an hour.')
        # Same answer either way, so the form does not reveal anything about an address.
        if allow('to:' + email, 2, DAY):
            if not allow('all', MAX_CONFIRMATIONS_PER_DAY, DAY):
                return self.reply(503, error='The mail squirrels are worn out today. Please try again tomorrow.')
            send_confirmation(email)
        self.reply(200, ok=True)

    def confirm(self, body):
        if not allow('confirm:' + self.ip(), 20, HOUR):
            return self.reply(429, error='Too many tries. Please wait an hour.')
        email = read_token(str(body.get('token', '')))
        if not email:
            return self.reply(400, error='This link has expired or is incomplete. Please sign up again.')
        subscribe(email)
        self.reply(200, ok=True)


if __name__ == '__main__':
    missing = [n for n, v in (('RESEND_API_KEY', resend.API_KEY), ('RESEND_SEGMENT_ID', resend.SEGMENT_ID),
                              ('SIGNUP_SECRET', len(SECRET) >= 32)) if not v]
    if missing:
        sys.exit('Missing or too short: ' + ', '.join(missing))
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
