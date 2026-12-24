"""Newsletter, account and squeak API for chesteracornson.com. Caddy forwards /api/* here.

Addresses are never written to disk or logged. Links in emails carry what they need in a signed
token, and only a confirmed address is saved, in Resend. Accounts are in accounts.py.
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
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import accounts
import codes
import guard
import play
import resend_api as resend
import visits
from accounts import Refused

PORT = int(os.environ.get('PORT', '4100'))
SECRET = os.environ.get('SIGNUP_SECRET', '').encode()
LINK_HOURS = 24
HOUR, DAY = 3600, 86400
INVITE_HOURS = 7 * 24
# Resend's free plan allows 100 single emails a day. Chester's replies use up to 30 and admins up to 25.
MAX_LINKS_PER_DAY = 25          # for forms anyone can send
MAX_TRUSTED_LINKS_PER_DAY = 15  # invitations and password resets, so a flood of sign-ups cannot use them up
MAX_WAITING = 60  # accounts that have not confirmed their email yet
COOKIE = 'chester'
EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")

_hits, _lock = {}, threading.Lock()


def allow(key, limit, seconds, count=True):
    """Rate limit, in memory only. Keys are hashed so no address or IP is kept as text.
    count=False only looks, without counting this as a try."""
    key, now = hmac.digest(SECRET, key.encode(), 'sha256'), time.time()
    with _lock:
        if len(_hits) > 5000:
            for k in [k for k, (_, expires) in _hits.items() if expires < now]:
                del _hits[k]
        times = [t for t in _hits.get(key, ([], 0))[0] if t > now - seconds]
        if len(times) >= limit:
            return False
        if not count:
            return True
        _hits[key] = (times + [now], now + seconds)
        return True


def sign(kind, data):
    return base64.urlsafe_b64encode(hmac.digest(SECRET, kind.encode() + b':' + data, hashlib.sha256)).decode().rstrip('=')


def make_token(kind, value, hours=LINK_HOURS):
    data = base64.urlsafe_b64encode(f'{int(time.time()) + hours * HOUR}|{value}'.encode()).rstrip(b'=')
    return f'{data.decode()}.{sign(kind, data)}'


def read_token(kind, token):
    """The value in a valid, unexpired token of this kind, otherwise None."""
    try:
        data, signature = token.encode('ascii').split(b'.')
        if not hmac.compare_digest(signature, sign(kind, data).encode()):
            return None
        expires, value = base64.urlsafe_b64decode(data + b'=' * (-len(data) % 4)).decode().split('|', 1)
        return value if int(expires) > time.time() else None
    except ValueError:
        return None


def send_link(to, page, token, subject, heading, words, button, hours=LINK_HOURS):
    # The token sits after the # so browsers never send it to the web server or its logs.
    link = f'{resend.SITE_URL}/{page}#{token}'
    lasts = f'{hours // 24} days' if hours > 48 else f'{hours} hours'
    end = f'The link works for {lasts}. If you did not ask for this, ignore this email.'
    resend.call('POST', '/emails', {
        'from': resend.MAIL_FROM, 'to': [to], 'subject': subject,
        'text': f'{heading}\n\n{words}\n{link}\n\n{end}',
        'html': f'''<div style="font-family:Arial,sans-serif;color:#333;max-width:500px">
<h2 style="color:#8B4513">🐿️ {html.escape(heading)}</h2><p>{html.escape(words)}</p>
<p><a href="{html.escape(link)}" style="display:inline-block;padding:12px 22px;background:#8B4513;color:#fff;text-decoration:none;border-radius:5px;font-weight:bold">{html.escape(button)}</a></p>
<p style="font-size:.85em;color:#777">{end}</p></div>'''})


def link_allowed(who, trusted=False, times=3):
    """Whether this person may be sent another link today. False means: say nothing and send nothing."""
    if not allow('to:' + who, times, DAY):
        return False
    if not (allow('trusted', MAX_TRUSTED_LINKS_PER_DAY, DAY) if trusted else allow('all', MAX_LINKS_PER_DAY, DAY)):
        raise Refused('The mail squirrels are worn out today. Please try again tomorrow.', 503)
    return True


def clean_email(body):
    email = str(body.get('email', '')).strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise Refused('That email address does not look right.')
    return email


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

    def reply(self, status, session=None, **body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(data)))
        if session is not None:
            age = accounts.SESSION_DAYS * DAY if session else 0
            self.send_header('Set-Cookie', f'{COOKIE}={session}; Path=/; Max-Age={age}; HttpOnly; Secure; SameSite=Strict')
        self.end_headers()
        self.wfile.write(data)

    def ip(self):
        # Caddy sets this header itself, so the last entry is the real visitor.
        return guard.network(self.headers.get('X-Forwarded-For', self.client_address[0]).split(',')[-1].strip())

    def limit(self, what, times):
        if not allow(f'{what}:{self.ip()}', times, HOUR):
            raise Refused('Too many tries. Please wait an hour.', 429)

    def session(self):
        try:
            found = SimpleCookie(self.headers.get('Cookie', '')).get(COOKIE)
        except CookieError:
            found = None
        return found.value if found else ''

    def user(self):
        user = accounts.current(self.session())
        if not user:
            raise Refused('Please log in first.', 401)
        return user

    def admin(self):
        if not accounts.READY:
            raise Refused('Accounts are not open yet. Please try again soon.', 503)
        user = self.user()
        if not accounts.is_admin(user):
            raise Refused('Only admins can do that.', 403)
        return user

    def too_many(self):
        if allow(f'any:{self.ip()}', 600, 60):
            return False
        self.close_connection = True
        self.reply(429, error='Too many requests. Please wait a minute.')
        return True

    def read_body(self, length):
        """Read it all within 10 seconds, so slow senders cannot tie the server up."""
        body, end = b'', time.monotonic() + 10
        while len(body) < length:
            self.connection.settimeout(max(.1, end - time.monotonic()))
            part = self.rfile.read1(length - len(body))
            if not part:
                break
            body += part
            if time.monotonic() > end:
                raise TimeoutError
        self.connection.settimeout(self.timeout)
        return body

    def do_GET(self):
        if self.too_many():
            return
        if self.path == '/api/health':
            return self.reply(200, ok=True, accounts=accounts.READY,
                              owner=bool(accounts.READY and accounts.one("SELECT 1 FROM users WHERE role = 'owner' AND contact IS NOT NULL")))
        if self.path == '/api/challenge':
            return self.reply(200, **guard.challenge())
        if self.path == '/api/me':
            user = accounts.READY and accounts.current(self.session())
            return self.reply(200, user={**accounts.public(user), **play.progress(user)} if user else None)
        if self.path == '/api/peanut':
            return self.reply(200, **(play.acorns(accounts.current(self.session())) if accounts.READY else {'total': 0, 'left_today': False}))
        if self.path == '/api/leaderboard':
            user = accounts.READY and accounts.current(self.session())
            if not user:
                return self.reply(401, error='Please log in to see the leaderboard.')
            return self.reply(200, boards=play.leaderboard(user))
        if self.path in ('/api/admin/users', '/api/admin/visits'):
            try:
                me = self.admin()
                if self.path == '/api/admin/visits':
                    return self.reply(200, **visits.stats(), accounts=accounts.totals())
                return self.reply(200, users=play.people(), owner=me['role'] == 'owner')
            except Refused as e:
                return self.reply(e.status, error=str(e))
        self.reply(404, error='Not found.')

    def do_POST(self):
        if self.too_many():
            return
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            length = -1
        # Requiring JSON stops other websites from submitting these forms from a visitor's browser.
        if not 0 <= length <= 32768 or self.headers.get_content_type() != 'application/json':
            return self.reply(400, error='Bad request.')
        try:
            body = json.loads(self.read_body(length))
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            return self.reply(400, error='Bad request.')
        name = self.path.removeprefix('/api/').replace('/', '_')
        if name not in ('visit', 'subscribe', 'confirm', 'register', 'accept', 'login', 'login_code', 'logout', 'forgot', 'reset', 'delete', 'squeak',
                        'play_start', 'play_finish', 'peanut_acorn', 'admin_role', 'admin_delete', 'admin_signup', 'admin_email'):
            return self.reply(404, error='Not found.')
        try:
            if name not in ('visit', 'subscribe', 'confirm') and not accounts.READY:
                raise Refused('Accounts are not open yet. Please try again soon.', 503)
            self.reply(200, **{'ok': True, **(getattr(self, 'post_' + name)(body) or {})})
        except Refused as e:
            self.reply(e.status, error=str(e))
        except Exception as e:
            reason = e if isinstance(e, resend.ResendError) else type(e).__name__
            print(f'{self.path}: {reason}', file=sys.stderr, flush=True)
            self.reply(502, error='Chester dropped his acorns. Please try again later.')

    def post_visit(self, body):
        user = accounts.READY and accounts.current(self.session())
        if not (user and accounts.is_admin(user)):
            visits.record(str(body.get('page', '')), body.get('from'), self.ip(), self.headers.get('User-Agent', ''))

    def post_subscribe(self, body):
        email = clean_email(body)
        if body.get('nickname'):  # hidden field that only bots fill in
            return
        guard.check_email(email)
        guard.human(body)
        self.limit('ip', 5)
        guard.google(body)
        # Same answer either way, so the form does not reveal anything about an address.
        if link_allowed(email):
            send_link(email, 'confirm.html', make_token('confirm', email), 'Confirm your Daily Squirrel 🐿️',
                      'One quick squeak...', 'Someone (hopefully you) asked Chester for a daily squirrel photo, a fact and his diary.', 'Yes, send me squirrels')

    def post_confirm(self, body):
        self.limit('confirm', 20)
        token = str(body.get('token', ''))
        email = read_token('confirm', token)
        if email:
            subscribe(email)
            return
        value = accounts.READY and read_token('account', token)
        if not value:
            raise Refused('This link has expired or is incomplete. Please sign up again.')
        user, daily, email = value.split('|', 2)
        accounts.activate(user, email, daily == '1')
        return {'account': True}

    def post_register(self, body):
        email = clean_email(body)
        if body.get('nickname'):
            return
        guard.check_email(email)
        if guard.RESERVED.fullmatch(str(body.get('username', '')).strip()):
            raise Refused('That username is taken.', 409)
        guard.human(body)
        # Mistakes (a taken username, a weak password) only count towards the high limit. The low one counts accounts made.
        self.limit('register', 30)
        made = [(f'made:{self.ip()}', 5, HOUR), (f'made-day:{self.ip()}', 10, DAY)]
        if not all(allow(*m, count=False) for m in made):
            raise Refused('Several accounts were just made from this network. Please try again later.', 429)
        if accounts.waiting() >= MAX_WAITING:
            raise Refused('Sign-ups are paused for today. Please try again tomorrow.', 503)
        guard.google(body)
        user = accounts.register(str(body.get('username', '')), str(body.get('name', '')), str(body.get('password', '')))
        try:
            # Say so when no email goes out, or they would wait for a link that never comes.
            if not link_allowed('join:' + email, times=6):
                raise Refused('We already sent this address several links today. Please check your spam folder, or try again tomorrow.', 429)
            send_link(email, 'confirm.html', make_token('account', f'{user}|{int(body.get("daily") is True)}|{email}'),
                      'Welcome to the Hollow: confirm your account 🐿️', 'Chester needs to know it was you',
                      'Confirm your email to finish making your account.', 'Confirm my account')
        except Exception:
            accounts.run('DELETE FROM users WHERE id = ?', user)  # so the username can be used again
            raise
        for m in made:
            allow(*m)

    def post_accept(self, body):
        """Make an account from an admin's invitation, or claim the owner account."""
        self.limit('accept', 10)
        token, details = str(body.get('token', '')), [str(body.get(k, '')) for k in ('username', 'name', 'password')]
        if read_token('owner', token):
            if accounts.one("SELECT 1 FROM users WHERE role = 'owner'"):
                raise Refused('The owner account already exists. Log in instead.', 409)
            session = accounts.promote_owner(details[2])
            return {'session': session or accounts.accept(accounts.OWNER, *details[1:], clean_email(body), False, 'owner')}
        value = read_token('invite', token)
        if not value:
            raise Refused('This invitation has expired or is incomplete. Please ask for a new one.')
        return {'session': accounts.accept(*details, value, False)}

    def post_admin_role(self, body):
        me, username, admin = self.admin(), str(body.get('username', '')), body.get('admin') is True
        accounts.set_admin(me, username, admin)
        print(f'{me["username"]} {"made" if admin else "removed"} admin: {username}', file=sys.stderr, flush=True)

    def post_admin_delete(self, body):
        me, username = self.admin(), str(body.get('username', ''))
        accounts.delete_other(me, username)
        print(f'{me["username"]} deleted {username}', file=sys.stderr, flush=True)

    def post_admin_signup(self, body):
        """Add people to the daily email straight away, invite them to make an account, or both."""
        me, daily, account = self.admin(), body.get('daily') is True, body.get('account') is True
        emails = list(dict.fromkeys(e for e in re.split(r'[\s,;]+', str(body.get('emails', '')).lower()) if e))
        if not daily and not account:
            raise Refused('Choose at least one thing to sign them up for.')
        if not 1 <= len(emails) <= 25:
            raise Refused('Enter between 1 and 25 email addresses.')
        done, problems = 0, []
        for email in emails:
            try:
                clean_email({'email': email})
                if daily:
                    accounts.add_to_daily(email)
                if account:
                    self.invite(me, email)
                done += 1
            except Refused as e:
                problems.append(f'{email}: {e}')
            except (resend.ResendError, OSError):
                problems.append(f'{email}: could not reach the mail service. Please try again.')
        print(f'{me["username"]} signed up {done}', file=sys.stderr, flush=True)
        return {'done': done, 'problems': problems}

    def invite(self, me, email):
        if not link_allowed(email, trusted=True):
            raise Refused('They have already been sent 3 emails today.', 429)
        send_link(email, 'account.html', 'invite=' + make_token('invite', email, INVITE_HOURS), 'Chester Acornson invites you to the Hollow 🐿️',
                  'You are invited', f'{me["name"]} invited you to make an account and write to Chester, a squirrel with opinions.',
                  'Make my account', INVITE_HOURS)

    def post_admin_email(self, body):
        me, to = self.admin(), body.get('to')
        names = [str(n) for n in to][:200] if isinstance(to, list) else []
        sent, failed = accounts.write_to(names, to == 'daily', str(body.get('subject', '')), str(body.get('message', '')))
        print(f'{me["username"]} emailed {"the daily list" if sent is None else f"{sent} account holders"}', file=sys.stderr, flush=True)
        return {'sent': sent, 'failed': failed}

    def post_login(self, body):
        username = str(body.get('username', ''))
        name = username.strip().lower()[:40]
        self.limit('login', 20)
        # Per account from one network, and a high limit per account, so nobody can easily lock someone else out.
        if not allow(f'login:{self.ip()}:{name}', 10, HOUR) or not allow('login-user:' + name, 100, HOUR):
            raise Refused('Too many tries. Please wait an hour.', 429)
        user = accounts.log_in(username, str(body.get('password', '')))
        if not accounts.needs_code(user):
            return {'session': accounts.start_session(user['id'])}
        if body.get('codes') is not True:  # a page from before login codes, kept by the browser
            raise Refused('This page is out of date. Please reload it and log in again.', 409)
        if not allow('code:' + user['id'], 10, HOUR) or not allow('code-day:' + user['id'], 20, DAY):
            raise Refused('Too many codes were sent. Please try again later.', 429)
        ticket, code = codes.create(user['id'], accounts.fingerprint(user))
        words = f'Your login code is {code}. It works once, for {codes.MINUTES} minutes.'
        warning = "If you didn't just log in, someone else knows your password. Change it now, and don't share this code with anyone."
        try:
            resend.call('POST', '/emails', {
                'from': resend.MAIL_FROM, 'to': [accounts.address(user)], 'subject': f'{code} is your Chester Acornson login code',
                'text': f'{words}\n\n{warning}',
                'html': f'<div style="font-family:Arial,sans-serif;color:#333;max-width:500px"><p>{words}</p><p>{warning}</p></div>'})
        except (resend.ResendError, OSError) as e:
            print('login code not sent:', e if isinstance(e, resend.ResendError) else type(e).__name__, file=sys.stderr, flush=True)
            raise Refused("We couldn't email your login code. Please try again in a few minutes.", 503) from None
        return {'code': True, 'ticket': ticket}

    def post_login_code(self, body):
        self.limit('code', 30)
        user_id, mark = codes.check(body.get('ticket'), body.get('code'))
        user = accounts.one('SELECT * FROM users WHERE id = ?', user_id)
        if not user or accounts.fingerprint(user) != mark:
            raise Refused('Please log in again.', 401)
        return {'session': accounts.start_session(user['id'], True)}

    def post_logout(self, body):
        accounts.log_out(self.session())
        return {'session': ''}

    def post_forgot(self, body):
        self.limit('forgot', 5)
        user = accounts.one('SELECT * FROM users WHERE username = ? AND contact IS NOT NULL', str(body.get('username', '')).strip().lower())
        if user and link_allowed('reset:' + user['id'], trusted=True):
            send_link(accounts.address(user), 'account.html', 'reset=' + make_token('reset', f'{user["id"]}|{accounts.fingerprint(user)}'),
                      'Reset your password 🐿️', 'Forgot where you buried it?', 'Choose a new password for your account.', 'Reset my password')

    def post_reset(self, body):
        self.limit('reset', 10)
        value = read_token('reset', str(body.get('token', '')))
        if not value:
            raise Refused('This link has expired or is incomplete. Please ask for a new one.')
        accounts.reset_password(*value.split('|'), str(body.get('password', '')))

    def post_delete(self, body):
        user = self.user()
        self.limit('delete', 10)
        accounts.delete(user, str(body.get('password', '')))
        return {'session': ''}

    def post_squeak(self, body):
        user = self.user()
        accounts.squeak(user, str(body.get('message', '')))
        return {'user': accounts.public(user), 'earned': play.award(user, play.SQUEAK_XP)}

    def post_play_start(self, body):
        user = self.user()
        if not allow('play:' + user['id'], 300, DAY):
            raise Refused('That is a lot of games for one day. Chester needs a nap; come back tomorrow.', 429)
        play.start(user, str(body.get('game', '')))

    def post_play_finish(self, body):
        user = self.user()
        return {**play.finish(user, str(body.get('game', '')), body.get('score')), 'user': play.progress(user)}

    def post_peanut_acorn(self, body):
        return play.leave_acorn(self.user())


if __name__ == '__main__':
    missing = [n for n, v in (('RESEND_API_KEY', resend.API_KEY), ('RESEND_SEGMENT_ID', resend.SEGMENT_ID),
                              ('SIGNUP_SECRET', len(SECRET) >= 32)) if not v]
    if missing:
        sys.exit('Missing or too short: ' + ', '.join(missing))
    if accounts.READY:
        accounts.start(play.SCHEMA)
    ThreadingHTTPServer.request_queue_size = 128  # the default of 5 makes visitors wait during a burst
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
