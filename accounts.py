"""Accounts and squeaks (letters to Chester).

The database holds a username, first name, scrambled password and Resend contact ID. Email addresses
stay in Resend and are looked up only when an email has to be sent. A squeak's text is erased once
Chester has answered it.
"""
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from pathlib import Path

import chester
import resend_api as resend

DAY = 86400
SESSION_DAYS = 30
SQUEAKS_PER_DAY, ALL_SQUEAKS_PER_DAY, SQUEAK_LENGTH = 3, 30, 600
ADMIN_EMAILS_PER_DAY = 25  # single emails to account holders; the daily list does not count
OWNER = os.environ.get('OWNER_USERNAME', 'evan1hoyle')  # reserved; claimed with the link from setup/install.sh
USERNAME = re.compile(r'[a-z0-9_.-]{3,20}')
STATE = os.environ.get('STATE_DIRECTORY', '')
READY = bool(STATE)
CODES = os.environ.get('ADMIN_CODES') != 'off'  # admins also need an emailed code; turn off only to get in when email is broken

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, name TEXT NOT NULL, pw TEXT NOT NULL,
  contact TEXT UNIQUE, created INTEGER NOT NULL, role TEXT NOT NULL DEFAULT 'user',
  xp INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user TEXT NOT NULL REFERENCES users ON DELETE CASCADE, expires INTEGER NOT NULL,
  proof INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS squeaks (id TEXT PRIMARY KEY, user TEXT NOT NULL REFERENCES users ON DELETE CASCADE, message TEXT NOT NULL,
  created INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'waiting', tries INTEGER NOT NULL DEFAULT 0, next_try INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS admin_emails (sent INTEGER NOT NULL);
'''


class Refused(Exception):
    """A message to show the visitor."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def db():
    connection = sqlite3.connect(Path(STATE) / 'chester.db', timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    connection.execute('PRAGMA secure_delete = ON')  # erased text is really gone
    return connection


def run(sql, *values):
    connection = db()
    try:
        return connection.execute(sql, values).fetchall()
    finally:
        connection.close()


def one(sql, *values):
    rows = run(sql, *values)
    return rows[0] if rows else None


# ---- passwords ----
_hashing = threading.BoundedSemaphore(2)  # each hash needs 32 MB


def scramble(password, salt):
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f'{salt.hex()}:{scramble(password, salt).hex()}'


_DUMMY = f'{"00" * 16}:{"00" * 32}'


def password_ok(password, stored):
    salt, digest = stored.split(':')
    return len(password) <= 200 and hmac.compare_digest(scramble(password, bytes.fromhex(salt)), bytes.fromhex(digest))


def check_password(password):
    if not 8 <= len(password) <= 200:
        raise Refused('Passwords need at least 8 characters.')


# ---- accounts ----
def register(username, name, password, role='user'):
    """Create an account that cannot log in until its email is confirmed. Returns its ID."""
    username, name = username.strip().lower(), ' '.join(name.split())
    if not USERNAME.fullmatch(username):
        raise Refused('Usernames are 3 to 20 characters: letters, numbers, dots, dashes or underscores.')
    if not name or len(name) > 40 or not all(c.isalpha() or c in " .'’-" for c in name):
        raise Refused('Please enter your name, using letters only.')
    check_password(password)
    run('DELETE FROM users WHERE contact IS NULL AND created < ?', int(time.time()) - DAY)  # never confirmed
    if (username == OWNER and role != 'owner') or one('SELECT 1 FROM users WHERE username = ?', username):
        raise Refused('That username is taken.', 409)
    user = secrets.token_hex(8)
    try:
        run('INSERT INTO users (id, username, name, pw, created, role) VALUES (?, ?, ?, ?, ?, ?)',
            user, username, name, hash_password(password), int(time.time()), role)
    except sqlite3.IntegrityError:
        raise Refused('That username is taken.', 409) from None
    return user


def activate(user, email, subscribe):
    """Called when the link in the confirmation email is used."""
    row = one('SELECT contact FROM users WHERE id = ?', user)
    if not row:
        raise Refused('This link has expired. Please sign up again.')
    if row['contact']:
        return
    contact = resend.find_contact(email)
    if contact and one('SELECT 1 FROM users WHERE contact = ?', contact):
        raise Refused('There is already an account with this email. Try logging in, or reset the password.', 409)
    if not contact:
        # Not on any list, and marked unsubscribed, so newsletters never go to people who only wanted an account.
        contact = resend.call('POST', '/contacts', {'email': email, 'unsubscribed': True}).get('id')
    if not contact:
        raise RuntimeError('contact was not saved')
    try:
        run('UPDATE users SET contact = ? WHERE id = ?', contact, user)
    except sqlite3.IntegrityError:
        raise Refused('There is already an account with this email.', 409) from None
    if subscribe:
        resend.call('PATCH', f'/contacts/{contact}', {'unsubscribed': False})
        resend.call('POST', f'/contacts/{contact}/segments/{resend.SEGMENT_ID}')


def accept(username, name, password, email, subscribe, role='user'):
    """Create a ready-to-use account from an invitation, which already proves the email. Returns a session."""
    user = register(username, name, password, role)
    try:
        activate(user, email, subscribe)
    except Exception:
        run('DELETE FROM users WHERE id = ?', user)
        raise
    return start_session(user, role == 'owner')


def promote_owner(password):
    """If the owner's username was registered before it was reserved, upgrade it. Returns a session, or None."""
    user = one('SELECT * FROM users WHERE username = ? AND contact IS NOT NULL', OWNER)
    if not user:
        run('DELETE FROM users WHERE username = ?', OWNER)  # never confirmed, so free the name
        return None
    if not password_ok(password, user['pw']):
        raise Refused(f'{OWNER} already has an account. Enter the password you chose for it.', 403)
    run("UPDATE users SET role = 'owner' WHERE id = ?", user['id'])
    return start_session(user['id'], True)


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def log_in(username, password):
    """Checks the password and returns the account. Admins still need a code before they get a session."""
    row = one('SELECT * FROM users WHERE username = ?', username.strip().lower())
    good = password_ok(password, row['pw'] if row else _DUMMY)  # same work either way
    if not row or not good:
        raise Refused('Wrong username or password.', 401)
    if not row['contact']:
        raise Refused('Please use the link in your confirmation email first.', 403)
    return row


def start_session(user, proof=False):
    token, now = secrets.token_urlsafe(32), int(time.time())
    run('DELETE FROM sessions WHERE expires < ?', now)
    run('INSERT INTO sessions (token, user, expires, proof) VALUES (?, ?, ?, ?)', _token_hash(token), user, now + SESSION_DAYS * DAY, int(proof))
    return token


def log_out(token):
    run('DELETE FROM sessions WHERE token = ?', _token_hash(token))


def current(token):
    user = token and one('SELECT users.*, proof FROM sessions JOIN users ON users.id = sessions.user WHERE token = ? AND expires > ?',
                         _token_hash(token), int(time.time()))
    # An admin's older login, or one from before they became an admin, does not count.
    return None if user and needs_code(user) and not user['proof'] else user


def needs_code(user):
    return CODES and is_admin(user)


def public(user):
    sent = one('SELECT count(*) AS n FROM squeaks WHERE user = ? AND created > ?', user['id'], int(time.time()) - DAY)['n']
    return {'username': user['username'], 'name': user['name'], 'admin': is_admin(user), 'squeaks_left': max(0, SQUEAKS_PER_DAY - sent)}


def is_admin(user):
    return user['role'] in ('admin', 'owner')


def address(user):
    return resend.call('GET', f'/contacts/{user["contact"]}')['email']


def fingerprint(user):
    """Changes with the password, so a reset link works only once."""
    return hashlib.sha256(user['pw'].encode()).hexdigest()[:16]


def reset_password(user_id, mark, password):
    user = one('SELECT * FROM users WHERE id = ?', user_id)
    if not user or not hmac.compare_digest(mark, fingerprint(user)):
        raise Refused('This link has already been used or has expired.')
    check_password(password)
    run('UPDATE users SET pw = ? WHERE id = ?', hash_password(password), user_id)
    run('DELETE FROM sessions WHERE user = ?', user_id)


def delete(user, password):
    if not password_ok(password, user['pw']):
        raise Refused('That password is not right.', 403)
    erase(user)


def erase(user):
    if user['contact']:
        try:
            lists = resend.call('GET', f'/contacts/{user["contact"]}/segments').get('data', [])
            if not lists:  # keep the contact if they still get the daily email
                resend.call('DELETE', f'/contacts/{user["contact"]}')
        except resend.ResendError as e:
            if e.status != 404:  # already gone from Resend is fine
                raise
    run('DELETE FROM users WHERE id = ?', user['id'])


# ---- admin ----
def everyone():
    return [{'id': u['id'], 'username': u['username'], 'name': u['name'], 'role': u['role'], 'joined': u['created'],
             'confirmed': bool(u['contact']), 'squeaks': u['squeaks']} for u in
            run('SELECT users.*, (SELECT count(*) FROM squeaks WHERE user = users.id) AS squeaks FROM users ORDER BY created DESC')]


def waiting():
    return one('SELECT count(*) AS n FROM users WHERE contact IS NULL AND created > ?', int(time.time()) - DAY)['n']


def totals():
    return {'total': one('SELECT count(*) AS n FROM users')['n'],
            'recent': one('SELECT count(*) AS n FROM users WHERE created > ?', int(time.time()) - 30 * DAY)['n']}


def delete_other(by, username):
    user = one('SELECT * FROM users WHERE username = ?', username)
    if not user:
        raise Refused('There is no such user.', 404)
    if user['role'] == 'owner':
        raise Refused("The owner's account cannot be deleted here.", 403)
    if user['role'] == 'admin' and by['role'] != 'owner':
        raise Refused('Only the owner can delete an admin.', 403)
    erase(user)


def set_admin(by, username, admin):
    user = one('SELECT * FROM users WHERE username = ?', username)
    if not user:
        raise Refused('There is no such user.', 404)
    if user['role'] == 'owner':
        raise Refused("The owner's role cannot be changed.", 403)
    if not admin and by['role'] != 'owner':
        raise Refused('Only the owner can remove an admin.', 403)
    if admin and not user['contact']:
        raise Refused('They have to confirm their email first.')
    run('UPDATE users SET role = ? WHERE id = ?', 'admin' if admin else 'user', user['id'])


def add_to_daily(email):
    """Put someone on the daily list, unless they were on it and unsubscribed."""
    contact = resend.find_contact(email)
    if contact:  # checked first, because adding again must not undo an unsubscribe
        on_list = any(s['id'] == resend.SEGMENT_ID for s in resend.call('GET', f'/contacts/{contact}/segments').get('data', []))
        if on_list:
            if resend.call('GET', f'/contacts/{contact}').get('unsubscribed'):
                raise Refused('They unsubscribed from the Daily Squirrel. They can rejoin with the form on the home page.', 409)
            return
        resend.call('PATCH', f'/contacts/{contact}', {'unsubscribed': False})
        resend.call('POST', f'/contacts/{contact}/segments/{resend.SEGMENT_ID}')
    else:
        resend.call('POST', '/contacts', {'email': email, 'unsubscribed': False, 'segments': [{'id': resend.SEGMENT_ID}]})


def write_to(usernames, everyone_daily, subject, message):
    """Send an admin's email to chosen account holders, or to the daily list. Returns (sent, failed usernames)."""
    subject, message = ' '.join(subject.split()), message.strip()
    if not subject or len(subject) > 120 or not message or len(message) > 5000:
        raise Refused('Write a subject (up to 120 characters) and a message (up to 5,000).')
    def content(why, link=''):
        body = html.escape(message).replace('\n', '<br>')
        return {'from': resend.MAIL_FROM, 'subject': subject, 'text': f'{message}\n\n{why}{" " + link if link else ""}',
                'html': f'''<div style="font-family:Arial,sans-serif;color:#333;max-width:520px;line-height:1.6"><p>{body}</p>
<p style="margin-top:24px;font-size:.75em;color:#888">{why}{f' <a href="{link}" style="color:#888">Unsubscribe</a>' if link else ''}</p></div>'''}
    if everyone_daily:
        # Resend fills in anything between triple braces, so only the unsubscribe link may use them.
        subject, message = (t.replace('{{{', '{').replace('}}}', '}') for t in (subject, message))
        resend.call('POST', '/broadcasts', {'segment_id': resend.SEGMENT_ID, 'name': subject, 'send': True, **content(
            'You get this because you signed up for the Daily Squirrel.', '{{{RESEND_UNSUBSCRIBE_URL}}}')})
        return None, []
    people = [u for u in (one('SELECT * FROM users WHERE username = ? AND contact IS NOT NULL', n) for n in dict.fromkeys(usernames)) if u]
    if not people:
        raise Refused('Choose at least one person with a confirmed account.')
    now = int(time.time())
    left = ADMIN_EMAILS_PER_DAY - one('SELECT count(*) AS n FROM admin_emails WHERE sent > ?', now - DAY)['n']
    if len(people) > left:
        raise Refused(f'Only {max(0, left)} more emails to account holders can go out today.', 429)
    failed = []
    for person in people:
        try:
            resend.call('POST', '/emails', {'to': [address(person)], **content(f'You get this because you have an account at {resend.SITE_URL}.')})
            run('INSERT INTO admin_emails VALUES (?)', now)
        except (resend.ResendError, OSError):
            failed.append(person['username'])
    return len(people) - len(failed), failed


# ---- squeaks ----
_new_squeak = threading.Event()


def squeak(user, message):
    message = message.strip()
    if not 2 <= len(message) <= SQUEAK_LENGTH:
        raise Refused(f'Squeaks can be up to {SQUEAK_LENGTH} characters.')
    since = int(time.time()) - DAY
    if public(user)['squeaks_left'] < 1:
        raise Refused(f'Chester answers {SQUEAKS_PER_DAY} squeaks a day from each friend. Try again tomorrow.', 429)
    if one('SELECT count(*) AS n FROM squeaks WHERE created > ?', since)['n'] >= ALL_SQUEAKS_PER_DAY:
        raise Refused("Chester's paw is cramped from writing. Please try again tomorrow.", 429)
    run('INSERT INTO squeaks (id, user, message, created) VALUES (?, ?, ?, ?)', secrets.token_hex(8), user['id'], message, int(time.time()))
    _new_squeak.set()


def answer(row):
    user = one('SELECT * FROM users WHERE id = ?', row['user'])
    letter = chester.reply_to(user['name'], row['message'])
    esc = lambda text: html.escape(text).replace('\n', '<br>')
    footer = f'Chester is a character written by AI. To write again, visit {resend.SITE_URL}/#squeak (replies to this email are not read).'
    try:
        resend.call('POST', '/emails', {
            'from': resend.MAIL_FROM, 'to': [address(user)], 'subject': ' '.join(letter['subject'].split())[:120],
            'text': f'{letter["reply"]}\n\n- Chester Acornson\n\nYou wrote:\n{row["message"]}\n\n{footer}',
            'html': f'''<div style="font-family:Georgia,serif;color:#3d2b1f;max-width:520px;line-height:1.6">
<p>{esc(letter["reply"])}</p><p><em>Chester Acornson</em> 🐿️</p>
<blockquote style="margin:24px 0;padding-left:12px;border-left:3px solid #d2b48c;color:#777;font-size:.9em">You wrote:<br>{esc(row["message"])}</blockquote>
<p style="font-size:.75em;color:#888">Chester is a character written by AI. <a href="{resend.SITE_URL}/#squeak" style="color:#888">Write to him again</a> on the site; replies to this email are not read.</p></div>'''},
                    headers={'Idempotency-Key': f'squeak-{row["id"]}'})
    except resend.ResendError as e:
        if e.status != 409:  # 409: an earlier try with this key already went out
            raise


def work():
    """Answer waiting squeaks one at a time, retrying later if Gemini or Resend is down."""
    while True:
        _new_squeak.clear()
        row = one("SELECT * FROM squeaks WHERE status = 'waiting' AND next_try <= ? ORDER BY created LIMIT 1", int(time.time()))
        if not row:
            _new_squeak.wait(30)
            continue
        try:
            answer(row)
            run("UPDATE squeaks SET status = 'answered', message = '' WHERE id = ?", row['id'])
        except Exception as e:
            print(f'squeak: {e if isinstance(e, (chester.GeminiError, resend.ResendError)) else type(e).__name__}', file=sys.stderr, flush=True)
            tries = row['tries'] + 1
            if tries >= 6:
                run("UPDATE squeaks SET status = 'failed', message = '', tries = ? WHERE id = ?", tries, row['id'])
            else:
                run('UPDATE squeaks SET tries = ?, next_try = ? WHERE id = ?', tries, int(time.time()) + 60 * 4 ** (tries - 1), row['id'])


def start(more_tables=''):
    connection = db()
    connection.execute('PRAGMA journal_mode = WAL')
    connection.executescript(SCHEMA + more_tables)
    columns = [c['name'] for c in connection.execute('PRAGMA table_info(users)')]
    for name, kind in (('role', "TEXT NOT NULL DEFAULT 'user'"), ('xp', 'INTEGER NOT NULL DEFAULT 0')):
        if name not in columns:
            connection.execute(f'ALTER TABLE users ADD COLUMN {name} {kind}')
    if 'proof' not in [c['name'] for c in connection.execute('PRAGMA table_info(sessions)')]:
        connection.execute('ALTER TABLE sessions ADD COLUMN proof INTEGER NOT NULL DEFAULT 0')
    # The owner's username is reserved, so a confirmed account with it was made by the owner before that.
    connection.execute("UPDATE users SET role = 'owner' WHERE username = ? AND contact IS NOT NULL", (OWNER,))
    connection.commit()
    connection.close()
    threading.Thread(target=work, daemon=True).start()
