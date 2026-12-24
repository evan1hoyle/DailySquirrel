"""Write Chester's daily blog post with Gemini.

  update_blog.py                     add today's post if it is past 8 am Eastern and not written yet
  update_blog.py --date 2026-12-01   add a post for an earlier day
  update_blog.py --preview           print a post and save nothing

Runs every hour, so a failed attempt is tried again an hour later. The archive and lore.txt are
kept on the server and out of git, because the deploy script stops if tracked files change there.
"""
import json
import random
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import chester

MAX_POSTS = 365
RETRY_WAITS = [int(s) for s in os.environ.get('BLOG_RETRY_WAITS', '30,90,240').split(',')]  # seconds
# Each post follows one thread, and a thread is not reused until three others have had a turn.
THREADS = {
    'killer': 'Killer chases Chester and fails. Show the chase and exactly how she goes wrong, usually by misjudging a distance.',
    'willow': 'A close call with Willow. Less joking than usual; let it be tense, then end on relief or a new precaution.',
    'luna': 'Chester runs into Luna. Use one or two of her habits, not all of them: the shower, an opened door, a flipped bowl, a shoe from the sky.',
    'emily': 'Something ordinary Emily did, which Chester takes as an act of war, and his petty, harmless answer to it.',
    'peanut': 'A memory of Peanut when he was alive. Mostly warm and funny, with the loss felt at the end.',
    'acorns': 'The hunt for, hiding of or loss of one particular acorn. The dogs and Emily stay in the background.',
    'attic': 'A quiet day or night in the attic: weather, sounds from the house, a small discovery.',
}


def day(text):
    return datetime.strptime(text, '%B %d, %Y')


def write_post(when, earlier):
    """earlier: the posts before this one, newest first."""
    used = [p.get('thread') for p in earlier[:3]]
    thread = random.choice([t for t in THREADS if t not in used])
    recent = '\n\n'.join(f'{p["date"]}: {p["title"]}\n{p["content"]}' for p in reversed(earlier[:5]))
    titles = '; '.join(p['title'] for p in earlier[:30]) or 'none'
    system = chester.voice() + '''

You are writing one entry in your public diary.
- 90 to 150 words, in two or three short paragraphs. One event, with a beginning and an end.
- Stay consistent with the earlier entries. Refer back to one only when it helps.
- Do not reuse their openings, jokes, images or endings.
- The title is 2 to 6 words, with no date in it.'''
    prompt = (f'EARLIER ENTRIES, oldest first:\n{recent or "None. This is the first entry, so let Chester introduce himself briefly."}\n\n'
              f'TITLES ALREADY USED: {titles}\n\nToday is {when:%A, %B} {when.day}, {when.year}.'
              f'{" It is Tuesday, so the acorn for Peanut goes on the windowsill; a brief mention is enough." if when.weekday() == 1 else ""}\n'
              f'What today\'s entry is about: {THREADS[thread]}')
    post = chester.ask(system, prompt, ['title', 'content'])
    words = len(post['content'].split())
    if not 50 <= words <= 260 or len(post['title']) > 80:
        raise chester.GeminiError(f'Gemini wrote an unsuitable post ({words} words)')
    return {'date': f'{when:%B %d, %Y}', 'title': post['title'], 'content': post['content'], 'thread': thread}


def write_with_retries(when, earlier):
    """Gemini is sometimes too busy for a minute or two, and the daily email is waiting for this entry."""
    for wait in RETRY_WAITS:
        try:
            return write_post(when, earlier)
        except chester.GeminiError as e:
            print(f'{e}; trying again in {wait} seconds.', file=sys.stderr, flush=True)
            time.sleep(wait)
    return write_post(when, earlier)


def save(archive):
    archive.sort(key=lambda p: day(p['date']), reverse=True)
    temporary = chester.ARCHIVE.with_name(chester.ARCHIVE.name + '.tmp')
    temporary.write_text(json.dumps(archive[:MAX_POSTS], indent=2, ensure_ascii=False))
    temporary.chmod(0o644)
    temporary.replace(chester.ARCHIVE)


def main():
    args, now = sys.argv[1:], datetime.now(ZoneInfo('America/New_York')).replace(tzinfo=None)
    archive = chester.read_archive()  # stop rather than overwrite an archive that cannot be read
    if args == ['--preview']:
        return print(json.dumps(write_post(now, archive), indent=2, ensure_ascii=False))
    when = datetime.strptime(args[1], '%Y-%m-%d') if len(args) == 2 and args[0] == '--date' else now
    if args and when is now:
        sys.exit(__doc__)
    if when > now or any(p['date'] == f'{when:%B %d, %Y}' for p in archive) or (when is now and now.hour < 8):
        return
    archive.append(write_with_retries(when, [p for p in archive if day(p['date']) < when]))
    save(archive)
    print(f'{now:%F %H:%M} Posted {when:%F}.')


if __name__ == '__main__':
    try:
        main()
    except (chester.GeminiError, OSError, ValueError, KeyError) as e:
        sys.exit(f'{datetime.now():%F %H:%M} {type(e).__name__}: {e}')
