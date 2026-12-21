"""Small Resend client (standard library only). Settings come from environment variables."""
import json
import os
import urllib.error
import urllib.request

API_URL = os.environ.get('RESEND_API_URL', 'https://api.resend.com')
API_KEY = os.environ.get('RESEND_API_KEY', '')
SEGMENT_ID = os.environ.get('RESEND_SEGMENT_ID', '')
MAIL_FROM = os.environ.get('MAIL_FROM', 'Chester Acornson <chester@chesteracornson.com>')
SITE_URL = os.environ.get('SITE_URL', 'https://chesteracornson.com').rstrip('/')
CLIENT_NAME = 'python-client/1.0'  # generic on purpose


class ResendError(Exception):
    """Resend refused the request. The text leaves out Resend's message, which can contain an address."""

    def __init__(self, status, name, detail=''):
        super().__init__(f'Resend error {status} {name}')
        self.status, self.name, self.detail = status, name, detail


def call(method, path, body=None):
    request = urllib.request.Request(
        API_URL + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization': f'Bearer {API_KEY}', 'Content-Type': 'application/json',
                 'User-Agent': CLIENT_NAME})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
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
