"""Write Chester's daily blog post with Gemini.

  update_blog.py            add today's post if it is past 8 am Eastern and not written yet
  update_blog.py --preview  print a post and save nothing

Runs every hour, so a failed attempt is tried again an hour later. The archive and lore.txt are
kept on the server and out of git, because the deploy script stops if tracked files change there.
"""
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
LORE = HERE / 'lore.txt'
ARCHIVE = Path(os.environ.get('BLOG_ARCHIVE', HERE / 'website/html/blog_archive.json'))
API_URL = os.environ.get('GEMINI_API_URL', 'https://generativelanguage.googleapis.com')
MODEL = os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')
MAX_POSTS = 365


def write_post(today, archive):
    recent = '\n\n'.join(html.unescape(p['content'].replace('<br>', '\n')) for p in reversed(archive[:5]))
    prompt = (
        f'CONTEXT (The World of Chester Acornson):\n{LORE.read_text().strip()}\n\n'
        f'PREVIOUS POSTS, oldest first:\n{recent or "This is the start of a new chapter."}\n\n'
        f'TASK: Write a short, slightly whimsical blog entry (max 100 words) for {today}. '
        'Continue the narrative from the previous posts while respecting the lore, but bring in something new: '
        'do not repeat their phrases or jokes. Use squirrel-centric humor and a first-person perspective. '
        'Reply with plain text only: no title, date or markdown.')
    request = urllib.request.Request(
        f'{API_URL}/v1beta/models/{MODEL}:generateContent',
        data=json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode(),
        headers={'Content-Type': 'application/json', 'x-goog-api-key': os.environ['GEMINI_API_KEY'],
                 'User-Agent': 'python-client/1.0'})
    with urllib.request.urlopen(request, timeout=90) as response:
        parts = json.load(response)['candidates'][0]['content']['parts']
    text = ''.join(p.get('text', '') for p in parts if not p.get('thought')).strip()
    if not text:
        raise ValueError('Gemini sent an empty post')
    return html.escape(text, quote=False).replace('\n', '<br>')


def main():
    now = datetime.now(ZoneInfo('America/New_York'))
    today = f'{now:%B %d, %Y}'
    archive = json.loads(ARCHIVE.read_text())  # stop rather than overwrite an archive that cannot be read
    if sys.argv[1:] == ['--preview']:
        return print(write_post(today, archive))
    if now.hour < 8 or (archive and archive[0]['date'] == today):
        return
    archive.insert(0, {'date': today, 'content': write_post(today, archive)})
    temporary = ARCHIVE.with_name(ARCHIVE.name + '.tmp')
    temporary.write_text(json.dumps(archive[:MAX_POSTS], indent=2))
    temporary.chmod(0o644)
    temporary.replace(ARCHIVE)
    print(f'{now:%F %H:%M} Posted {today}.')


if __name__ == '__main__':
    try:
        main()
    except urllib.error.HTTPError as e:
        sys.exit(f'{datetime.now():%F %H:%M} Gemini error {e.code}')
    except (OSError, ValueError, KeyError, IndexError) as e:
        sys.exit(f'{datetime.now():%F %H:%M} {type(e).__name__}: {e}')
