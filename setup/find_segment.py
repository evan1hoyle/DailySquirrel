"""Used by install.sh: check the Resend key and domain, then print the list's segment ID."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import resend_api as resend  # noqa: E402

NAME = 'Daily Squirrel'
try:
    domain = resend.MAIL_FROM.rsplit('@', 1)[-1].strip('> ')
    status = {d['name']: d['status'] for d in resend.call('GET', '/domains').get('data', [])}.get(domain)
    if status != 'verified':
        sys.exit(f'{domain} is not verified in Resend yet (status: {status or "not added"}). See https://resend.com/domains')
    found = [s['id'] for s in resend.call('GET', '/segments?limit=100').get('data', []) if s['name'] == NAME]
    print(found[0] if found else resend.call('POST', '/segments', {'name': NAME})['id'])
except resend.ResendError as e:
    sys.exit(f'{e}: {e.detail}\nThe API key needs "Full access".')
except OSError as e:
    sys.exit(f'Could not reach Resend: {e}\nNothing was changed. Please run this again.')
