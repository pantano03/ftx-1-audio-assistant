"""Generate wiki/ from docs/, the maintained source. Use --check to only compare."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
BLOB = 'https://github.com/pantano03/ftx-1-audio-assistant/blob/main/'


def page(name):
    stem = name.removesuffix('.md')
    return 'Home' if stem == 'README' else '-'.join(part.capitalize() for part in stem.split('_'))


def convert(text, names):
    def link(match):
        target = match[1]
        if re.match(r'[a-z]+:', target): return match[0]
        if target in names: return ']('+page(target)+')'
        return ']('+BLOB+(target[3:] if target.startswith('../') else 'docs/'+target)+')'
    return re.sub(r'\]\(([^)]+)\)', link, text)


def pages():
    sources = sorted((ROOT/'docs').glob('*.md'))
    names = {source.name for source in sources}
    return {page(source.name)+'.md': convert(source.read_text(), names) for source in sources}


def main():
    stale = [name for name, text in pages().items()
             if not (ROOT/'wiki'/name).exists() or (ROOT/'wiki'/name).read_text() != text]
    if '--check' in sys.argv:
        if stale: raise SystemExit('Run python scripts/build_wiki.py; out of date: '+', '.join(stale))
        return
    for name in stale: (ROOT/'wiki'/name).write_text(pages()[name])
    print('Updated:', ', '.join(stale) or 'nothing')


if __name__ == '__main__': main()
