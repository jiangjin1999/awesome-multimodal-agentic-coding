"""Build the standalone Hugging Face Space from the public catalogue."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit

from build_readme import guide_value, index, source_kind, unique_paper_links
from catalog import LANGS, catalog, load

ROOT = Path(__file__).resolve().parents[1]


def public_work(work, site):
    row = {key: work[key] for key in
           ('id', 'title', 'section', 'sub', 'type', 'date', 'tldr', 'tags', 'setup', 'aliases')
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
    sections = catalog(site)
    counts = Counter(w['section'] for w in works)
    _, groups, _ = index(works)
    ordered = []
    for stage in site['stages']:
        for sec in stage['sections']:
            meta = site['sections'][sec]
            sections[sec].update(
                count=counts[sec],
                children=[{'id': sub, 'count': len(groups[sec, sub])}
                          for sub in meta.get('contents_subs', [])],
                guides=[{'title': g['title'], 'url': {lang: guide_value(g, 'url', lang) for lang in LANGS}}
                        for g in meta.get('guides', []) if g.get('in_contents', True)],
            )
            for sub in meta['subs']:
                ordered.extend(groups[sec, sub])
    ordered.extend(groups['SV', None])
    if Counter(w['id'] for w in ordered) != Counter(w['id'] for w in works):
        raise ValueError('The Space directory must place every catalog entry exactly once')
    sections['SV']['count'] = counts['SV']
    payload = {
        'repo': site['repo'], 'updated': site['updated'], 'tagline': site['text']['tagline'],
        'labels': site['source_labels'], 'sections': sections,
        'stages': {str(s['id']): s['name'] for s in site['stages']},
        'directory': [{'id': str(s['id']), 'sections': s['sections'],
                       'extras': [{k: e[k] for k in ('title', 'anchor')} for e in s.get('extras', [])]}
                      for s in site['stages']],
        'subs': site['text']['subs'], 'languages': site['languages'],
        'navigation': {k: site['text'][k] for k in
                       ('contents', 'back_to_contents', 'related_lists', 'contact_title', 'citation_title')},
        'related': site['related_lists'],
        'works': [public_work(w, site) for w in ordered],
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
