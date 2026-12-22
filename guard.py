"""Keeps automated and throwaway sign-ups out. Runs entirely on this server.

A form asks for a challenge, does a second or so of work on it, and sends the answer back once. The key
is new on every start, so a used challenge can never be used again, even after a restart.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from accounts import Refused

KEY = secrets.token_bytes(32)
BITS, MIN_MS, MAX_MS = int(os.environ.get('SIGNUP_BITS', '15')), int(os.environ.get('SIGNUP_MIN_MS', '2500')), 2 * 3600 * 1000
# Google reCAPTCHA, on when the server's environment has all three. The site key is public; the API key is not.
SITE_KEY, PROJECT, API_KEY = (os.environ.get('RECAPTCHA_' + n, '') for n in ('SITE_KEY', 'PROJECT', 'API_KEY'))
GOOGLE, MIN_SCORE = bool(SITE_KEY and PROJECT and API_KEY), float(os.environ.get('RECAPTCHA_MIN_SCORE', '0.4'))
GOOGLE_API = os.environ.get('RECAPTCHA_API_URL', 'https://recaptchaenterprise.googleapis.com')
RESERVED = re.compile(r'(admin|administrator|owner|root|system|support|help|helpdesk|security|staff|team|mod|moderator|official|webmaster|'
                      r'postmaster|abuse|info|contact|noreply|no-reply|chester|squirrel)[0-9._-]*', re.I)
THROWAWAY = set('''10minutemail.com 20minutemail.com 33mail.com anonbox.net burnermail.io byom.de cock.li deadaddress.com discard.email
 discardmail.com dispostable.com dropmail.me emailondeck.com emailfake.com fakeinbox.com fakemail.net generator.email getairmail.com getnada.com
 grr.la guerrillamail.biz guerrillamail.com guerrillamail.de guerrillamail.info guerrillamail.net guerrillamail.org guerrillamailblock.com
 harakirimail.com inboxkitten.com inboxbear.com incognitomail.org jetable.org mail-temp.com mail.tm mailcatch.com maildrop.cc mailexpire.com
 mailinator.com mailinator.net mailnesia.com mailnull.com mailpoof.com mailsac.com mailtemp.net minuteinbox.com mintemail.com moakt.cc moakt.com
 mohmal.com mytemp.email mytrashmail.com nada.email nospamfor.us sharklasers.com spam4.me spambog.com spambox.us spamgourmet.com tempail.com
 temp-mail.io temp-mail.org tempinbox.com tempm.com tempmail.com tempmail.dev tempmail.net tempmail.plus tempmailo.com tempr.email
 throwawaymail.com trash-mail.com trashmail.com trashmail.de trashmail.me trashmail.net tmail.ws tmpmail.net tmpmail.org yopmail.com yopmail.fr
 yopmail.net'''.split())
_used, _lock = {}, threading.Lock()


def _sign(text):
    return base64.urlsafe_b64encode(hmac.digest(KEY, text.encode(), 'sha256')).decode().rstrip('=')


def challenge():
    body = f'{int(time.time() * 1000)}.{secrets.token_urlsafe(12)}'
    return {'token': f'{body}.{_sign(body)}', 'bits': BITS, **({'recaptcha': SITE_KEY} if GOOGLE else {})}


def human(body):
    """Refuses a form that no person seems to have filled in."""
    token, answer = str(body.get('token', '')), str(body.get('answer', ''))
    parts, now = token.split('.'), time.time() * 1000
    if (not token.isascii() or len(parts) != 3 or not re.fullmatch(r'[0-9]{1,12}', answer)
            or not hmac.compare_digest(parts[2], _sign(f'{parts[0]}.{parts[1]}'))):
        raise Refused("Couldn't check that you're a person. Please try again.")
    age = now - int(parts[0])
    if age < MIN_MS:
        raise Refused('That was very quick! Please wait a moment and try again.')
    if int.from_bytes(hashlib.sha256(f'{token}:{answer}'.encode()).digest()[:4], 'big') >> (32 - BITS):
        raise Refused("Couldn't check that you're a person. Please try again.")
    with _lock:
        for k in [k for k, expires in _used.items() if expires < now]:
            del _used[k]
        if age > MAX_MS or parts[1] in _used:
            raise Refused('This form is out of date. Please try again.')
        _used[parts[1]] = now + MAX_MS


def google(body):
    """Asks Google how likely this is a person. If Google can't be reached, the other checks have to do."""
    if not GOOGLE:
        return
    token = body.get('captcha')
    if not isinstance(token, str) or not 0 < len(token) <= 8000:
        raise Refused("Google's spam check didn't load. Turn off any blocker for this page and try again.")
    request = urllib.request.Request(
        f'{GOOGLE_API}/v1/projects/{urllib.parse.quote(PROJECT, safe="")}/assessments',
        data=json.dumps({'event': {'token': token, 'siteKey': SITE_KEY, 'expectedAction': 'signup'}}).encode(),
        headers={'Content-Type': 'application/json', 'X-Goog-Api-Key': API_KEY, 'User-Agent': 'python-client/1.0'})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.load(response)
    except (OSError, ValueError) as e:
        print('reCAPTCHA could not be checked:', getattr(e, 'code', 'no connection'), file=sys.stderr, flush=True)
        return
    found = result.get('tokenProperties', {})
    if not found.get('valid') or found.get('action') != 'signup':
        raise Refused("Google's spam check ran out. Please try again.")
    if result.get('riskAnalysis', {}).get('score', 1) < MIN_SCORE:
        raise Refused("This looks automated to Google's spam check. Try another browser, or ask an admin for an invitation.")


def check_email(email):
    parts = email.split('@')[1].split('.')
    if any('.'.join(parts[i:]) in THROWAWAY for i in range(len(parts))):
        raise Refused("Please use an email address you keep. Throwaway addresses aren't allowed.")


def network(ip):
    """One home connection can hold billions of IPv6 addresses, so those count by their /64 network."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 4:
        return ip
    return str(address.ipv4_mapped or ipaddress.ip_network(f'{ip.split("%")[0]}/64', strict=False))
