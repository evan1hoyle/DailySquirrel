"""Games, XP and Peanut's acorns. Uses the accounts database."""
import math
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from accounts import Refused, everyone, one, run

# XP per point, and the most points a second that real play can reach. Scores come from the browser,
# so a result is refused if it is faster than that.
GAMES = {'harvest': (2, 2.5), 'fence': (2, 2), 'feeder': (0.5, 7), 'luna': (4, 1), 'memory': (0.5, 12)}
XP_PER_GAME, XP_PER_DAY = 100, 600
ACORN_XP, SQUEAK_XP = 10, 25
LONGEST_GAME = 3600
TITLES = ['Newborn Kit', 'Twig Scout', 'Gutter Runner', 'Branch Corporal', 'Feeder Raider', 'Fence Sergeant',
          'Attic Captain', 'Oak Major', 'Tundra Colonel', "Chester's Right Paw"]

SCHEMA = '''
CREATE TABLE IF NOT EXISTS scores (user TEXT NOT NULL REFERENCES users ON DELETE CASCADE, game TEXT NOT NULL,
  best INTEGER NOT NULL DEFAULT 0, started REAL, PRIMARY KEY (user, game));
CREATE TABLE IF NOT EXISTS days (user TEXT NOT NULL REFERENCES users ON DELETE CASCADE, day TEXT NOT NULL,
  xp INTEGER NOT NULL DEFAULT 0, acorn INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user, day));
'''


def today():
    return datetime.now(ZoneInfo('America/New_York')).strftime('%Y-%m-%d')


def starts_at(level):
    """Total XP needed for a level: 0, 100, 300, 600, 1000..."""
    return 50 * level * (level - 1)


def progress(user):
    xp = one('SELECT xp FROM users WHERE id = ?', user['id'])['xp']
    level = int((1 + math.sqrt(1 + xp / 12.5)) / 2)
    return {'xp': xp, 'level': level, 'title': TITLES[min(level, len(TITLES)) - 1],
            'level_xp': xp - starts_at(level), 'level_size': starts_at(level + 1) - starts_at(level),
            'best': {r['game']: r['best'] for r in run('SELECT game, best FROM scores WHERE user = ? AND best > 0', user['id'])}}


def people():
    """Everyone's profile for the admin page. Never includes addresses or what they wrote to Chester."""
    profiles = []
    for person in everyone():
        activity = one('SELECT coalesce(sum(acorn), 0) AS acorns, max(day) AS last_active FROM days WHERE user = ?', person['id'])
        profiles.append({**person, **progress(person), **dict(activity)})
        del profiles[-1]['id']
    return profiles


def leaderboard(user):
    """The top ten by XP and for each game, and where this person stands. Shows usernames only, never names or addresses."""
    boards = {}
    for board in ('xp', *GAMES):
        if board == 'xp':
            rows = run('SELECT id, username, xp AS score FROM users WHERE contact IS NOT NULL AND xp > 0 ORDER BY xp DESC, username')
        else:
            rows = run('SELECT id, username, best AS score FROM scores JOIN users ON users.id = scores.user '
                       'WHERE game = ? AND contact IS NOT NULL AND best > 0 ORDER BY best DESC, username', board)
        ranked, place = [], 0
        for i, row in enumerate(rows, 1):
            if not ranked or row['score'] != ranked[-1]['score']:
                place = i  # equal scores share a place
            ranked.append({'place': place, 'username': row['username'], 'score': row['score'], 'you': row['id'] == user['id']})
        boards[board] = {'top': ranked[:10], 'you': next((r for r in ranked if r['you']), None), 'players': len(ranked)}
    return boards


def award(user, amount):
    """Add XP, up to the daily limit. Returns how much was added."""
    day = today()
    run('INSERT OR IGNORE INTO days (user, day) VALUES (?, ?)', user['id'], day)
    had = one('SELECT xp FROM days WHERE user = ? AND day = ?', user['id'], day)['xp']
    amount = max(0, min(round(amount), XP_PER_DAY - had))
    run('UPDATE days SET xp = xp + ? WHERE user = ? AND day = ?', amount, user['id'], day)
    run('UPDATE users SET xp = xp + ? WHERE id = ?', amount, user['id'])
    return amount


def start(user, game):
    if game not in GAMES:
        raise Refused('There is no such game.')
    run('INSERT INTO scores (user, game, started) VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET started = excluded.started', user['id'], game, time.time())


def finish(user, game, score):
    if game not in GAMES or type(score) is not int or score < 0:
        raise Refused('That score does not look right.')
    row = one('SELECT started, best FROM scores WHERE user = ? AND game = ?', user['id'], game)
    # Clearing the start time first means one game can only be counted once.
    if not row or not row['started'] or not run('UPDATE scores SET started = NULL WHERE user = ? AND game = ? AND started = ? RETURNING 1', user['id'], game, row['started']):
        raise Refused('That game was already counted.', 409)
    xp_each, fastest = GAMES[game]
    seconds = time.time() - row['started']
    if seconds > LONGEST_GAME or score > fastest * (seconds + 2):
        raise Refused('That score does not look right.')
    run('UPDATE scores SET best = max(best, ?) WHERE user = ? AND game = ?', score, user['id'], game)
    return {'earned': award(user, min(score * xp_each, XP_PER_GAME)), 'record': score > row['best']}


def acorns(user=None):
    left = user and one('SELECT 1 FROM days WHERE user = ? AND day = ? AND acorn = 1', user['id'], today())
    return {'total': one('SELECT coalesce(sum(acorn), 0) AS n FROM days')['n'], 'left_today': bool(left)}


def leave_acorn(user):
    day = today()
    run('INSERT OR IGNORE INTO days (user, day) VALUES (?, ?)', user['id'], day)
    if run('UPDATE days SET acorn = 1 WHERE user = ? AND day = ? AND acorn = 0 RETURNING 1', user['id'], day):
        award(user, ACORN_XP)
    return acorns(user)
