"""Counts visits in one small JSON file in the state directory.

No cookies, and no IP address is ever saved: a visitor is recognised for one day by a hash made with
a random salt, and the salt and hashes are thrown away when the next day starts.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PAGES = {'/': 'Home', '/archives.html': 'Diary', '/games.html': 'Games', '/peanut.html': 'Peanut', '/account.html': 'Account',
         '/resume.html': 'Resume', '/confirm.html': 'Newsletter confirmation'}
BOTS = re.compile(r'bot|crawl|spider|slurp|headless|preview|monitor|curl|wget|python|^$', re.I)
SITE = re.compile(r'[a-z0-9-]+(\.[a-z0-9-]+)+')
DETAIL_DAYS, MAX_VISITORS, MAX_VIEWS_EACH, MAX_SITES = 30, 5000, 300, 50
FILE = Path(os.environ.get('STATE_DIRECTORY', '') or '/nonexistent') / 'visits.json'
_lock = threading.Lock()


def _load():
    try:
        return json.loads(FILE.read_text())
    except FileNotFoundError:
        pass
    except ValueError:
        print('visits: could not read the file, starting again', file=sys.stderr, flush=True)
        FILE.replace(FILE.with_name('visits.json.bad'))
    return {'days': {}}


_data = _load()


def _day(ago=0):
    return (datetime.now(ZoneInfo('America/New_York')).date() - timedelta(days=ago)).isoformat()


def record(page, site, ip, agent):
    if page not in PAGES or BOTS.search(agent) or not FILE.parent.is_dir():
        return
    with _lock:
        today = _day()
        if _data.get('today') != today:
            _data.update(today=today, salt=secrets.token_hex(16), seen={})
            for day, old in _data['days'].items():
                if day < _day(DETAIL_DAYS - 1):
                    old.pop('pages', None)
                    old.pop('from', None)
        seen = _data['seen']
        who = hmac.digest(_data['salt'].encode(), f'{ip}|{agent}'.encode(), hashlib.sha256).hex()[:16]
        new = who not in seen
        if len(seen) >= MAX_VISITORS if new else seen[who] >= MAX_VIEWS_EACH:
            return
        seen[who] = seen.get(who, 0) + 1
        now = _data['days'].setdefault(today, {'views': 0, 'visitors': 0, 'pages': {}, 'from': {}})
        now['views'] += 1
        now['visitors'] += new
        now['pages'][page] = now['pages'].get(page, 0) + 1
        if isinstance(site, str) and len(site) <= 80 and SITE.fullmatch(site):
            site = site.removeprefix('www.')
            if site in now['from'] or len(now['from']) < MAX_SITES:
                now['from'][site] = now['from'].get(site, 0) + 1
        temporary = FILE.with_name('visits.json.tmp')
        temporary.write_text(json.dumps(_data))
        temporary.replace(FILE)


def stats():
    with _lock:
        days = _data['days']
        since = min(days, default=None)

        def total(ago):
            chosen = [d for day, d in days.items() if day >= _day(ago)]
            return {'visitors': sum(d['visitors'] for d in chosen), 'views': sum(d['views'] for d in chosen)}
        shown = [day for day in map(_day, range(DETAIL_DAYS - 1, -1, -1)) if since and day >= since]
        recent = [days.get(day, {}) for day in shown]
        pages, sites = Counter(), Counter()
        for d in recent:
            pages.update(d.get('pages', {}))
            sites.update(d.get('from', {}))
        return {'since': since, 'days': [{'day': day, 'visitors': d.get('visitors', 0), 'views': d.get('views', 0)} for day, d in zip(shown, recent)],
                'periods': [['Today', total(0)], ['Last 7 days', total(6)], ['Last 30 days', total(29)], ['All time', total(36500)]],
                'pages': [[PAGES.get(p, p), n] for p, n in pages.most_common(10)], 'from': sites.most_common(10)}
