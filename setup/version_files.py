"""Adds a version to every script and style address in the pages, so browsers fetch a file again when it changes.

Run after changing a .js or .css file: python3 setup/version_files.py
"""
import hashlib
import re
from pathlib import Path

PAGES = Path(__file__).resolve().parent.parent / 'website' / 'html'


def version(match):
    file = PAGES / match[2]
    return f'{match[1]}="{match[2]}?v={hashlib.sha256(file.read_bytes()).hexdigest()[:8]}"' if file.is_file() else match[0]


for page in PAGES.glob('*.html'):
    text = page.read_text()
    new = re.sub(r'\b(src|href)="([\w-]+\.(?:js|css))(?:\?v=\w+)?"', version, text)
    if new != text:
        page.write_text(new)
