"""Send the Daily Squirrel, with Chester's diary entry, to the Resend list. The addresses stay in Resend.

  sender.py                  send today's email to the list (at most once a day)
  sender.py --test ADDRESS   send one sample to a single address
  sender.py --preview        print the email's HTML and send nothing
"""
import html
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import chester
import resend_api as resend
from squirrel_data import SQUIRREL_FACTS

UNSPLASH_ACCESS_KEY = os.environ.get('UNSPLASH_ACCESS_KEY', '')
STATE = Path(os.environ.get('STATE_DIRECTORY', '.'))
HISTORY_FILE, LAST_SENT_FILE = STATE / 'sent_squirrels.txt', STATE / 'last_sent.txt'
# The diary entry is written at the same hour as this email, so give it time to appear.
DIARY_WAIT = int(os.environ.get('DIARY_WAIT', '900'))  # seconds
SITE_PHOTOS = ['squirrel.jpg', 'squirrel1.jpg', 'squirrel2.jpg', 'squirrel3.jpg', 'squirrel4.jpg']


def read(path):
    return path.read_text() if path.exists() else ''


def get_photo():
    """A new Unsplash photo, or one of the site's own if Unsplash is unavailable: (id, url, credit)."""
    sent = read(HISTORY_FILE).split()
    for _ in range(5 if UNSPLASH_ACCESS_KEY else 0):
        try:
            request = urllib.request.Request(
                'https://api.unsplash.com/photos/random?query=squirrel&content_filter=high',
                headers={'Authorization': f'Client-ID {UNSPLASH_ACCESS_KEY}', 'User-Agent': resend.CLIENT_NAME})
            with urllib.request.urlopen(request, timeout=10) as response:
                photo = json.load(response)
            if photo['id'] not in sent:
                return photo['id'], photo['urls']['regular'], (photo['user']['name'], photo['user']['links']['html'])
        except Exception as e:
            print(f'Unsplash error: {type(e).__name__} {getattr(e, "code", "")}', file=sys.stderr)
            break
    return None, f'{resend.SITE_URL}/pics/{random.choice(SITE_PHOTOS)}', None


def latest_entry():
    try:
        return chester.read_archive()[0]
    except (OSError, ValueError, IndexError):
        return None


def todays_entry():
    """Today's diary entry, or None if it has not appeared in time. The email then goes out without one."""
    today, deadline = f'{datetime.now():%B %d, %Y}', time.monotonic() + DIARY_WAIT
    while True:
        entry = latest_entry()
        if entry and entry['date'] == today:
            return entry
        if time.monotonic() >= deadline:
            print("Today's diary entry is missing; sending without it.", file=sys.stderr)
            return None
        time.sleep(min(15, max(1, DIARY_WAIT)))


def build(image_url, credit, unsubscribe, entry):
    fact, img = random.choice(SQUIRREL_FACTS), html.escape(image_url)
    credit_html = credit_text = ''
    if credit:
        credit_html = (f'<p style="font-size:.75em;color:#888">Photo by <a href="{html.escape(credit[1])}">{html.escape(credit[0])}</a>'
                       ' on <a href="https://unsplash.com/">Unsplash</a></p>')
        credit_text = f'\nPhoto by {credit[0]} on Unsplash'
    diary_html = diary_text = ''
    if entry:
        # Resend fills in anything between triple braces, so keep them out of the entry.
        title, content = (entry[k].replace('{{{', '{').replace('}}}', '}') for k in ('title', 'content'))
        diary_html = (f'<div style="margin-top:25px;padding:4px 18px 10px;border:2px dashed #d2b48c;border-radius:20px 8px">'
                      f'<p style="margin:12px 0 0;font-size:.8em;color:#75614f">From Chester\'s diary, {html.escape(entry["date"])}</p>'
                      f'<h3 style="margin:2px 0 8px;color:#4e6e5d">{html.escape(title)}</h3>'
                      f'<p style="margin:0 0 10px;line-height:1.6">{html.escape(content).replace(chr(10), "<br>")}</p>'
                      f'<p style="margin:0 0 6px;font-size:.85em"><a href="{resend.SITE_URL}/archives.html" style="color:#4e6e5d">Read the whole diary</a></p></div>')
        diary_text = f'From Chester\'s diary, {entry["date"]}\n{title}\n\n{content}\n\n'
    return {
        'subject': f'Daily Squirrel: {datetime.now().strftime("%B %d")}',
        'text': f'Daily fact: {fact}\n\nToday\'s squirrel: {image_url}{credit_text}\n\n{diary_text}'
                f'Visit Chester: {resend.SITE_URL}\nUnsubscribe: {unsubscribe}',
        'html': f'''<div style="font-family:Arial,sans-serif;color:#333;max-width:500px">
<h2 style="color:#8B4513">🐿️ Your Daily Squirrel Dispatch</h2>
<div style="background:#f4f4f4;padding:15px;border-radius:8px;border-left:5px solid #8B4513"><strong>Did you know?</strong> {html.escape(fact)}</div>
<br><img src="{img}" alt="Today's squirrel" style="width:100%;max-width:500px;border-radius:15px">{credit_html}{diary_html}
<div style="margin-top:25px;padding-top:15px;text-align:center;border-top:1px solid #eee">
<p>Want more Chester Acornson?</p>
<a href="{resend.SITE_URL}" style="display:inline-block;padding:10px 20px;background:#8B4513;color:#fff;text-decoration:none;border-radius:5px;font-weight:bold">Visit the Squirrel HQ</a>
<p style="font-size:.85em;color:#888;margin-top:20px">Stay bright and bushy-tailed!</p>
<p style="font-size:.75em;color:#888"><a href="{unsubscribe}" style="color:#888">Unsubscribe</a></p></div></div>'''}


def send_daily():
    today = datetime.now().strftime('%Y-%m-%d')
    if read(LAST_SENT_FILE).strip() == today:
        return print('Already sent today.')
    people = resend.call('GET', f'/contacts?limit=1&segment_id={urllib.parse.quote(resend.SEGMENT_ID)}')
    if not people.get('data'):
        return print('No subscribers yet; nothing sent.')
    entry = todays_entry()
    photo_id, url, credit = get_photo()
    try:
        resend.call('POST', '/broadcasts', {
            'segment_id': resend.SEGMENT_ID, 'from': resend.MAIL_FROM, 'name': f'Daily Squirrel {today}',
            'send': True, **build(url, credit, '{{{RESEND_UNSUBSCRIBE_URL}}}', entry)})
    except urllib.error.URLError:
        raise  # never reached Resend, so it is safe to run again
    except OSError:
        LAST_SENT_FILE.write_text(today)  # no answer: it may have gone out, so do not risk a second copy
        raise
    LAST_SENT_FILE.write_text(today)
    if photo_id:
        with HISTORY_FILE.open('a') as f:
            f.write(photo_id + '\n')
    print('Squirrel dispatched.')


def main():
    args = sys.argv[1:]
    if args == ['--preview']:
        print(build(*get_photo()[1:], resend.SITE_URL, latest_entry())['html'])
    elif len(args) == 2 and args[0] == '--test':
        resend.call('POST', '/emails', {'from': resend.MAIL_FROM, 'to': [args[1]], **build(*get_photo()[1:], resend.SITE_URL, latest_entry())})
        print('Test email sent.')
    elif not args:
        send_daily()
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    try:
        main()
    except resend.ResendError as e:
        sys.exit(f'{e}' + (f': {e.detail}' if e.status in (401, 403) else ''))
    except OSError as e:
        sys.exit(f'Could not reach Resend: {e}')
