"""Small Resend client (standard library only). Settings come from environment variables."""
import json
import os
import time
import urllib.error
import urllib.request

API_URL = os.environ.get('RESEND_API_URL', 'https://api.resend.com')
API_KEY = os.environ.get('RESEND_API_KEY', '')
SEGMENT_ID = os.environ.get('RESEND_SEGMENT_ID', '')
MAIL_FROM = os.environ.get('MAIL_FROM', 'Chester Acornson <chester@chesteracornson.com>')
SITE_URL = os.environ.get('SITE_URL', 'https://chesteracornson.com').rstrip('/')
CLIENT_NAME = 'python-client/1.0'  # generic on purpose
RETRY_WAITS = (1, 3, 8)  # seconds


class ResendError(Exception):
    """Resend refused the request. The text leaves out Resend's message, which can contain an address."""

    def __init__(self, status, name, detail=''):
        super().__init__(f'Resend error {status} {name}')
        self.status, self.name, self.detail = status, name, detail


def _open(request):
    """Retry when the connection fails before Resend has the request, so nothing is ever sent twice."""
    for wait in (*RETRY_WAITS, None):
        try:
            return urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError:  # could not connect; a lost reply raises a different error
            if wait is None:
                raise
            time.sleep(wait)


def call(method, path, body=None, headers=None):
    request = urllib.request.Request(
        API_URL + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization': f'Bearer {API_KEY}', 'Content-Type': 'application/json',
                 'User-Agent': CLIENT_NAME, **(headers or {})})
    try:
        with _open(request) as response:
            return json.loads(response.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            info = json.loads(e.read())
        except ValueError:
            info = {}
        raise ResendError(e.code, str(info.get('name', '')), str(info.get('message', ''))) from None


def find_contact(email):
    """The contact's ID, or None. Reads the list so the address never goes into a URL."""
    after = ''
    while True:
        page = call('GET', f'/contacts?limit=100{after}')
        people = page.get('data', [])
        for person in people:
            if person['email'].lower() == email:
                return person['id']
        if not people or not page.get('has_more'):
            return None
        after = f'&after={people[-1]["id"]}'
