"""Build the standalone Hugging Face Space from the public catalogue."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from build_readme import sort_key, source_kind, unique_paper_links
from catalog import catalog, load

ROOT = Path(__file__).resolve().parents[1]


def public_work(work, site):
    row = {key: work[key] for key in
           ('id', 'title', 'section', 'type', 'date', 'tldr', 'tags', 'setup', 'aliases')
           if key in work}
    urls = dict.fromkeys([work['url'], work.get('demo'), *work['sources']])
    urls = [url for url in urls if url]
    if any(urlsplit(url).scheme not in {'https', 'http'} for url in urls):
        raise ValueError(f"Unsupported source URL in {work['id']}")
    row['links'] = [[url, source_kind(url, site, work.get('demo'))]
                    for url in unique_paper_links(urls, site)]
    return row


def build(output):
    site, works = load(ROOT)
    payload = {
        'repo': site['repo'], 'updated': site['updated'], 'tagline': site['text']['tagline'],
        'labels': site['source_labels'], 'sections': catalog(site),
        'stages': {str(s['id']): s['name'] for s in site['stages']},
        'works': [public_work(w, site) for w in sorted(works, key=sort_key)],
    }
    template = ROOT / 'space'
    page = (template / 'index.html').read_text(encoding='utf-8')
    # JSON inside a script element must never contain a literal closing HTML tag.
    data = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    page = page.replace('/* SPACE_STYLES */', (template / 'style.css').read_text())
    page = page.replace('/* SPACE_SCRIPT */', (template / 'app.js').read_text())
    page = page.replace('<!-- SPACE_DATA -->', data)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'index.html').write_text(page, encoding='utf-8')
    (output / 'README.md').write_bytes((template / 'README.md').read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output)
