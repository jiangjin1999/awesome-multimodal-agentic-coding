#!/usr/bin/env python3
"""Generate README.md, README.zh-CN.md and README.ja.md from data/site.yaml and data/works.yaml.

Usage:
  python scripts/build_readme.py           # write the three READMEs
  python scripts/build_readme.py --check   # validate data and fail if a README is out of date
"""
import argparse
from html import escape
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import yaml

import engine_map
import eval_ladder
import robotics_map
import triage
import stage_chart
from catalog import LAYOUT, anchors_in, validate_catalog, check_local_links

ROOT = Path(__file__).resolve().parent.parent
LANGS = ['en', 'zh', 'ja']


def load():
    site = yaml.safe_load((ROOT / 'data/site.yaml').read_text(encoding='utf-8'))
    works = yaml.safe_load((ROOT / 'data/works.yaml').read_text(encoding='utf-8'))
    return site, works


# ------------------------------------------------------------------ validation
def validate(site, works, strict_ja):
    errors, warnings = validate_catalog(site, works, strict_ja=strict_ja)
    ids = Counter(w['id'] for w in works)
    for k, n in ids.items():
        if n > 1:
            errors.append(f'duplicate id: {k}')
    byid = {w['id']: w for w in works}
    secs = site['sections']
    for w in works:
        where = f"{w.get('id')}"
        for f in ('id', 'title', 'url', 'section', 'type', 'tldr'):
            if not w.get(f):
                errors.append(f'{where}: missing {f}')
        if w.get('section') not in secs and w.get('section') != 'SV':
            errors.append(f"{where}: unknown section {w.get('section')}")
        elif w.get('section') in secs and w.get('sub') not in secs[w['section']]['subs']:
            errors.append(f"{where}: sub {w.get('sub')!r} not allowed in {w['section']}")
        if w.get('type') not in ('paper', 'resource', 'demo', 'reading'):
            errors.append(f"{where}: bad type {w.get('type')}")
        if not re.match(r'^https?://', w.get('url', '')):
            errors.append(f'{where}: url is not http(s)')
        if w.get('date') and not re.match(r'^20\d\d\.(0[1-9]|1[0-2])$', str(w['date'])):
            errors.append(f"{where}: date must be YYYY.MM, got {w['date']}")
        for s in w.get('see_also') or []:
            if s not in secs:
                errors.append(f'{where}: see_also section {s} unknown')
    for sec, meta in secs.items():
        # A walkthrough is an interactive page kept in this repository (`page`) and served by GitHub Pages (`url`).
        for g in meta.get('guides') or []:
            for lang in LANGS:
                page = guide_value(g, 'page', lang)
                url = guide_value(g, 'url', lang)
                if not page or re.match(r'^[a-z]+:', page) or not (ROOT / page).is_file():
                    errors.append(f'{sec}: guide page {page!r} for {lang} must be a file in this repository')
                served = page[:-len('index.html')] if page.endswith('index.html') else page
                if not url.startswith('https://') or not url.endswith(served):
                    errors.append(f'{sec}: guide url {url!r} for {lang} must be the https address that serves {page!r}')
                if not (g.get('title') or {}).get(lang) or not (g.get('note') or {}).get(lang):
                    errors.append(f'{sec}: guide {page!r} missing title/note for {lang}')
        for sub in meta.get('contents_subs') or []:
            if not sub or sub not in meta['subs']:
                errors.append(f'{sec}: contents_subs {sub!r} is not a subgroup of the section')
        for sub, ks in (meta.get('sub_see_also') or {}).items():
            if sub not in meta['subs']:
                errors.append(f'{sec}: sub_see_also {sub!r} is not a subgroup of the section')
            for k in ks:
                if k not in byid:
                    errors.append(f'{sec}/{sub}: sub_see_also id {k} not found')
                elif (byid[k]['section'], byid[k].get('sub')) == (sec, sub):
                    errors.append(f'{sec}/{sub}: sub_see_also id {k} is already listed there')
    for st in site['stages']:
        for k in st['start_with']:
            if k not in byid:
                errors.append(f"stage {st['id']}: start_with id {k} not found")
        for extra in st.get('extras') or []:
            if not re.fullmatch(r'[a-z0-9-]+', extra.get('anchor') or '') or extra['anchor'] in {sec_anchor(s) for s in secs}:
                errors.append(f"stage {st['id']}: invalid extra anchor {extra.get('anchor')!r}")
            for lang in LANGS:
                if not (extra.get('title') or {}).get(lang) or not (extra.get('body') or {}).get(lang, '').strip():
                    errors.append(f"stage {st['id']}: extra {extra.get('anchor')} missing title/body for {lang}")
    for sec, ks in (site.get('see_also') or {}).items():
        for k in ks:
            if k not in byid:
                errors.append(f'see_also {sec}: id {k} not found')
    dates = [str(n.get('date')) for n in site.get('news') or []]
    for n, date in zip(site.get('news') or [], dates):
        if not re.fullmatch(r'20\d\d-\d\d-\d\d', date):
            errors.append(f'news: date must be YYYY-MM-DD, got {date}')
        for lang in LANGS:
            if not str(n.get(lang) or '').strip():
                errors.append(f'news {date}: missing {lang}')
    if dates != sorted(dates, reverse=True):
        errors.append('news: items must be listed newest first')
    errors += engine_map.validate_all(site)
    errors += eval_ladder.validate(site, works)
    errors += stage_chart.validate(site, byid)
    errors += stage_chart.validate_full(site, byid)
    errors += robotics_map.validate(site)
    return errors, warnings


# ------------------------------------------------------------------ helpers
def anchor(wid):
    return 'paper-' + re.sub(r'[^0-9a-zA-Z]+', '-', wid).strip('-').lower()


def sec_anchor(sec):
    return 's' + sec.replace('.', '-')


def guide_label(site, lang):
    """('Walkthrough:', ' ') or ('导读：', ''): the label before a walkthrough page title, and the gap after it."""
    return (t(site, 'walkthrough', lang) + ':', ' ') if lang == 'en' else (t(site, 'walkthrough', lang) + '：', '')


def guide_value(guide, field, lang):
    """A shared destination or an explicit destination for each language."""
    value = guide.get(field)
    if isinstance(value, dict):
        value = value.get(lang)
    return value if isinstance(value, str) else ''


def sub_anchor(sec, sub):
    return f'{sec_anchor(sec)}-{sub}'


def news_lines(site, lang):
    """Dated announcements, newest first, under a localized heading; nothing when there are none."""
    items = site.get('news') or []
    if not items:
        return []
    return [f"## {t(site, 'news_title', lang)}\n"] + [f"- **{n['date']}** · {n[lang].strip()}" for n in items] + ['']


def short_title(title):
    head = title.split(':')[0].strip()
    if len(head) > 48:
        head = ' '.join(head.split()[:6]) + '…'
    return head


def t(site, key, lang):
    v = site['text'][key]
    return v.get(lang) or v.get('en')


def sort_key(w):
    d = str(w.get('date') or '0000.00')
    return (-int(d.replace('.', '')), w['title'].lower())


def source_kind(url, site, demo_url=None):
    override = site.get('source_kind_overrides', {}).get(url)
    if override:
        return override
    parsed = urlsplit(url)
    host = parsed.hostname
    path = parsed.path.lower().rstrip('/')
    if host == 'arxiv.org' or path.endswith('.pdf') or host in {
        'aclanthology.org', 'doi.org', 'journals.aps.org', 'openaccess.thecvf.com',
        'openreview.net', 'pmc.ncbi.nlm.nih.gov', 'proceedings.neurips.cc',
        'www.cambridge.org', 'www.mdpi.com', 'www.nature.com', 'www.repository.cam.ac.uk',
    }:
        return 'paper'
    if host == 'huggingface.co':
        if path.startswith('/datasets/'):
            return 'dataset'
        if path.startswith('/collections/'):
            return 'collection'
        if path.startswith('/papers/'):
            return 'paper'
        if path.startswith('/spaces/'):
            return 'demo'
        return 'model'
    if '/docs/' in path or path.endswith('/skill.md'):
        return 'docs'
    if '/blog/' in path or '/news/' in path or path.startswith('/index/'):
        return 'article'
    if path.endswith('/leaderboard'):
        return 'leaderboard'
    if host == 'github.com':
        if '/awesome-' in path:
            return 'collection'
        return 'code' if path.count('/') >= 2 else 'repository'
    if url == demo_url or host in {'youtube.com', 'www.youtube.com', 'youtu.be'}:
        return 'demo'
    return 'project'


def paper_key(url, site):
    """Identify interchangeable entry points while retaining deep links."""
    if urlsplit(url).fragment:
        return None
    canonical = site.get('paper_url_aliases', {}).get(url, url)
    parsed = urlsplit(canonical)
    path = parsed.path.rstrip('/')
    if parsed.hostname == 'arxiv.org':
        match = re.fullmatch(r'/(?:abs|html|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?', path)
        if match:
            return 'arxiv:' + match[1]
    if source_kind(canonical, site) == 'paper':
        return parsed.netloc.lower(), path
    return None


def unique_paper_links(urls, site):
    seen = set()
    for url in urls:
        key = paper_key(url, site)
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        yield url


def setup_line(w, lang, site):
    """One line: simulators (+ robots simulated in them), then real robots; missing parts are omitted."""
    s = w.get('setup') or {}
    sep, op, cl = (', ', ' (', ')') if lang == 'en' else ('、', '（', '）')
    engines, sim_robots = ' + '.join(s.get('engines', [])), sep.join(s.get('sim_robots', []))
    parts = []
    if engines or sim_robots:
        sim = f'{engines}{op}{sim_robots}{cl}' if engines and sim_robots else engines or sim_robots
        parts.append(f"🖥️ **{t(site, 'setup_sim', lang)}** {sim}")
    if s.get('real_robots'):
        parts.append(f"🦾 **{t(site, 'setup_real', lang)}** {sep.join(s['real_robots'])}")
    return ' · '.join(parts)


def entry(w, lang, site):
    date = f"`{w['date']}` " if w.get('date') else ''
    tl = (w['tldr'].get(lang) or w['tldr']['en']).strip()
    setup = setup_line(w, lang, site)
    if setup:
        tl += f'<br>\n  > {setup}'
    target = anchor(w['id'])
    aliases = ''.join(f'<a id="{a}"></a>\n' for a, dest in site.get('anchor_aliases', {}).items() if dest == target)
    metadata = {'id': w['id'], 'scope': w['scope'].title(), 'primary': w['section'],
                'stage': int(w['section'][0]) if w['section'] != 'SV' else None, 'type': w['type']}
    urls = dict.fromkeys([w['url'], w.get('demo'), *w.get('sources', [])])
    sources = unique_paper_links((url for url in urls if url), site)
    next(sources)  # The title already links to the first destination.
    labels = site['source_labels']
    extra = ''.join(
        f' [[{labels[source_kind(url, site, w.get("demo"))][lang]}]]({url})'
        for url in sources
    )
    return (f'{aliases}<!-- mmac-record: {json.dumps(metadata, ensure_ascii=False)} -->\n\n'
            f'- <a id="{target}"></a>{date}**[{w["title"]}]({w["url"]})**{extra}\n'
            f'  > {tl}\n')


def link_list(ids, byid):
    return ' · '.join(f'[{short_title(byid[k]["title"])}](#{anchor(k)})' for k in ids if k in byid)


def anchor_lines(site, target):
    """The anchor for a target, preceded by the retired anchors that now lead to it."""
    lines = [f'<a id="{old}"></a>' for old, dest in site.get('anchor_aliases', {}).items() if dest == target]
    return lines + [f'<a id="{target}"></a>\n']


def index(works):
    """Works by ID, each (section, subgroup) newest first, and the sections that link back to a work."""
    byid = {w['id']: w for w in works}
    groups = defaultdict(list)
    for w in works:
        groups[(w['section'], w.get('sub'))].append(w)
    for g in groups.values():
        g.sort(key=sort_key)
    stage_see = defaultdict(list)          # stage-3 sections pointing back to Plan-B works
    for w in works:
        for s in w.get('see_also') or []:
            stage_see[s].append(w['id'])
    for s in stage_see:
        stage_see[s].sort(key=lambda k: sort_key(byid[k]))
    return byid, groups, stage_see


def back_link(site, lang):
    """A right-aligned button badge (GitHub pins <kbd> at 11px, so a badge is the way to make it larger)."""
    back_label = '↑ ' + t(site, 'back_to_contents', lang)
    back_badge = 'https://img.shields.io/badge/' + quote(back_label.replace('-', '--').replace('_', '__')) + '-30363d?style=flat-square'
    return f'<p align="right"><a href="#contents"><img src="{back_badge}" alt="{back_label}" height="24"></a></p>\n'


def contents_lines(site, sec, lang, groups, count):
    meta = site['sections'][sec]
    lines = [f"  - [{sec} {meta[lang]}](#{sec_anchor(sec)}) ({count})"]
    # Walkthroughs can opt out of the contents and stay in the section.
    for g in meta.get('guides') or []:
        if not g.get('in_contents', True):
            continue
        label, gap = guide_label(site, lang)
        lines.append(f"    - 📖 [{label}{gap}{g['title'][lang]}]({guide_value(g, 'url', lang)})")
    # Selected subgroups are also listed in the contents, indented under their section.
    for sub in meta.get('contents_subs') or []:
        lines.append(f"    - [{site['text']['subs'][sub][lang]}](#{sub_anchor(sec, sub)}) ({len(groups.get((sec, sub), []))})")
    return lines


def section_lines(site, sec, lang, byid, groups, stage_see, all_subs=False):
    meta = site['sections'][sec]
    out = anchor_lines(site, sec_anchor(sec))
    o = out.append
    o(f'### {sec} {meta[lang]}\n')
    if meta.get('engines'):
        eng = ' · '.join(f'[{e}]({site["engines"][e]})' for e in meta['engines'])
        o(f"*{t(site, 'engines', lang)}:* {eng}\n")
    for g in meta.get('guides') or []:
        label, gap = guide_label(site, lang)
        o(f"📖 **{label}**{gap}[{g['title'][lang]}]({guide_value(g, 'url', lang)}){gap}{g['note'][lang]}\n")
    if meta.get('guide'):
        guide = meta['guide'][lang].strip()
        if '{stage_chart}' in guide:
            guide = guide.replace('{stage_chart}', stage_chart.picture(site, lang))
        o(guide + '\n')
    for sub in meta['subs']:
        items = groups.get((sec, sub), [])
        if not items:
            continue
        if sub and (all_subs or sub in (meta.get('contents_subs') or [])):
            out += anchor_lines(site, sub_anchor(sec, sub))
        if sub:
            o(f"#### {site['text']['subs'][sub][lang]}\n")
        o('\n'.join(entry(w, lang, site) for w in items))
        # Works whose primary entry lives in another section but belong to this subgroup's topic.
        sub_see = sorted((meta.get('sub_see_also') or {}).get(sub, []), key=lambda k: sort_key(byid[k]))
        if sub_see:
            o(f"*{t(site, 'see_also', lang)}:* {link_list(sub_see, byid)}\n")
    see = list((site.get('see_also') or {}).get(sec, [])) + stage_see.get(sec, [])
    if see:
        o(f"*{t(site, 'see_also', lang)}:* {link_list(see, byid)}\n")
    o(back_link(site, lang))
    return out


def stage_lines(site, st, lang, byid, groups, stage_see, note=None, all_subs=False):
    out = anchor_lines(site, f'stage-{st["id"]}')
    o = out.append
    o(f'## Stage {st["id"]} · {st["name"][lang]}\n')
    o(st['intro'][lang].strip() + '\n')
    if note:
        o(note + '\n')
    o(f"**{t(site, 'start_with', lang)}:** {link_list(st['start_with'], byid)}\n")
    for sec in st['sections']:
        out += section_lines(site, sec, lang, byid, groups, stage_see, all_subs)
    # Unnumbered reference blocks: listed in the contents, but hold no entries.
    for extra in st.get('extras') or []:
        out += anchor_lines(site, extra['anchor'])
        o(f"### {extra['title'][lang]}\n")
        o(engine_map.fill_placeholders(site, lang, extra['body'][lang].strip()) + '\n')
        o(back_link(site, lang))
    return out


def closing_lines(site, lang, note=None, credit=True):
    """Contact, citation, license and acknowledgments."""
    out = anchor_lines(site, 'contact')
    o = out.append
    o(f'## {t(site, "contact_title", lang)}\n')
    if note:
        o(note + '\n')
    o(t(site, 'contact', lang).strip() + '\n')
    o(f'<img src="{site["contact"]["wechat_image"]}" alt="WeChat QR code" width="200">\n')
    out += anchor_lines(site, 'citation')
    o(f'## {t(site, "citation_title", lang)}\n')
    o(f"{t(site, 'citation', lang)}:\n\n```bibtex\n{site['citation'].rstrip()}\n```\n")
    o(f"## {t(site, 'license_title', lang)}\n")
    o(t(site, 'license', lang) + (' ' + t(site, 'hero_credit', lang) if credit else '') + '\n')
    o(f"## {t(site, 'acknowledgments_title', lang)}\n")
    o(t(site, 'acknowledgments', lang) + '\n')
    return out


def language_links(site, lang):
    L = site['languages']
    return ' · '.join((f'**{L[x]["label"]}**' if x == lang else f'[{L[x]["label"]}](./{L[x]["file"]})') for x in LANGS)


def finish(out):
    text = '\n'.join(out)
    return re.sub(r'\n{3,}', '\n\n', text).rstrip() + '\n'


# ------------------------------------------------------------------ render
def render(site, works, lang):
    byid, groups, stage_see = index(works)
    sec_count = Counter(w['section'] for w in works)
    rb = site.get('robotics')
    out = []
    o = out.append
    repo = site['repo']
    n_total = len(works)

    # header
    o(f'<!-- Generated by scripts/build_readme.py from data/*.yaml — edit the data, not this file. -->\n')
    o(f'<!-- mmac-layout: {LAYOUT} -->\n')
    o('<div align="center">\n')
    o('# Awesome Multimodal Agentic Coding\n')
    announcement = site.get('announcement')
    if announcement:
        o(f'[![{announcement[lang]}](assets/x-project-intro.svg)]({announcement["url"]})\n')
    h = site['hero']
    o(f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="{h["dark"]}">\n'
      f'  <img src="{h["light"]}" alt="{h["alt"]}" width="100%">\n</picture>\n')
    o(f"{t(site, 'tagline', lang)}\n")
    upd = site['updated']
    branch_badge = (f'[![Robotics branch](https://img.shields.io/badge/branch-robotics-{GIT_COLOR}?logo=git&logoColor=white)]'
                    f'(https://github.com/{rb["repo"]}) ' if rb else '')
    o(f'[![Awesome](https://awesome.re/badge.svg)](https://awesome.re) '
      f'[![Works](https://img.shields.io/badge/works-{n_total}-blue.svg)](#contents) '
      f'[![Last updated](https://img.shields.io/badge/updated-{upd.replace("-", "--")}-brightgreen.svg)](https://github.com/{repo}/commits/main) '
      f'{branch_badge}'
      f'[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)\n')
    o(f'{language_links(site, lang)}\n')
    o('</div>\n')
    if lang == 'ja':
        o(f"> [!NOTE]\n> {t(site, 'machine_note', lang)}\n")
    out += news_lines(site, lang)

    # vision
    o(f"## {t(site, 'vision_title', lang)}\n")
    o(t(site, 'vision', lang).strip() + '\n')

    # contents
    out += anchor_lines(site, 'contents')
    o(f'## {t(site, "contents", lang)}\n')
    for st in site['stages']:
        o(f"- [Stage {st['id']} · {st['name'][lang]}](#stage-{st['id']})")
        for sec in st['sections']:
            out += contents_lines(site, sec, lang, groups, sec_count.get(sec, 0))
        for extra in st.get('extras') or []:
            o(f"  - [{extra['title'][lang]}](#{extra['anchor']})")
    o(f"- [{t(site, 'related_title', lang)}](#related)")
    o(f"- [{t(site, 'contact_title', lang)}](#contact) · [{t(site, 'citation_title', lang)}](#citation)\n")

    # stages; the stage that also lives as the robotics branch says so under its intro
    for st in site['stages']:
        note = robotics_text(site, 'main_note', lang) if rb and st['id'] == rb['stage'] else None
        out += stage_lines(site, st, lang, byid, groups, stage_see, note)

    # surveys & related
    out += anchor_lines(site, 'related')
    o(f'## {t(site, "related_title", lang)}\n')
    o('\n'.join(entry(w, lang, site) for w in sorted(groups.get(('SV', None), []), key=sort_key)))
    o(f"\n**{t(site, 'related_lists', lang)}**\n")
    for r in site['related_lists']:
        o(f"- [{r['name']}]({r['url']}) — {r.get(lang) or r['en']}")
    o('')

    out += closing_lines(site, lang)
    return finish(out)


# ------------------------------------------------------------------ robotics branch
# A second repository publishes one stage of this map, plus cherry-picked sections, as its own list.
# It is generated here from the same data into `robotics.dir` and copied over by that repository's sync workflow.
GIT_COLOR = 'f05032'
IMAGE_SUFFIXES = ('.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp')
# Published next to the branch READMEs, so links to them stay local; every other local link goes upstream.
BRANCH_LOCAL_FILES = {'LICENSE'}


def robotics_text(site, key, lang=None):
    """A robotics text in one language, with {upstream} and {branch} expanded to repository URLs."""
    rb = site['robotics']
    value = rb['text'][key]
    if lang is not None and isinstance(value, dict):
        value = value.get(lang) or value['en']
    return (value.replace('{upstream}', f"https://github.com/{site['repo']}")
                 .replace('{branch}', f"https://github.com/{rb['repo']}"))


def hero_alt(site):
    """The branch hero's alt text: the fixed description, then the loop spelled out from the same labels the image uses."""
    rb = site['robotics']
    labels = rb['hero'].get('labels') or {}
    where = {'real': 'in the real world', 'sim': 'in simulation'}
    steps = []
    for step in rb['taxonomy']['steps']:
        names = ', '.join(f"{sec} {labels.get(sec) or site['sections'][sec]['en']}" for sec in step['sections'])
        steps.append(f"{step['label']['en']} ({names}) {where[step['world']]}")
    loop = ', '.join(steps[:-1]) + ', and ' + steps[-1] if len(steps) > 1 else steps[0]
    return f"{rb['hero']['alt'].strip()} The loop runs {loop}."


def robotics_scope(site):
    """(the checked-out stage, the cherry-picked section IDs)."""
    rb = site['robotics']
    stage = next(st for st in site['stages'] if st['id'] == rb['stage'])
    return stage, list(rb.get('cherry_pick') or [])


def sync_stamp(site):
    """The footer link that the branch's sync workflow pins to the upstream commit it copied."""
    return f'<a href="https://github.com/{site["repo"]}/tree/main"><code>upstream@main</code></a>'


def branch_graph(site, lang, stage, picks, n_here, n_upstream):
    """A Mermaid git graph: the upstream stages on main, and this branch leaving the checked-out stage."""
    def commit(label, extra=''):
        return f'  commit id: "{label.replace(chr(34), chr(39))}"{extra}'
    names = site['sections']
    lines = ['```mermaid', 'gitGraph']
    # Short labels: rotated long ones on main run into the branch's name tag.
    lines += [commit(f"Stage {st['id']}") for st in site['stages'] if st['id'] <= stage['id']]
    lines.append('  branch robotics')
    lines += [commit(f'{sec} {names[sec][lang]}') for sec in stage['sections']]
    lines += [commit(f'cherry-pick {sec} {names[sec][lang]}', ' type: HIGHLIGHT') for sec in picks]
    lines[-1] += f' tag: "{robotics_text(site, "graph_here", lang).format(n=n_here)}"'
    lines += ['  checkout main', commit('…', f' tag: "{robotics_text(site, "graph_upstream", lang).format(n=n_upstream)}"')]
    lines.append('```')
    return '\n'.join(lines)


def upstream_links(text, site, lang):
    """Point every link that has no target in the branch README at the upstream repository."""
    up = site['repo']
    here = anchors_in(text)

    def fix(url):
        parts = urlsplit(url)
        if parts.scheme or parts.netloc:
            return url
        if not parts.path:
            if unquote(parts.fragment) in here:
                return url
            return f"https://github.com/{up}/blob/main/{site['languages'][lang]['file']}#{parts.fragment}"
        path = parts.path[2:] if parts.path.startswith('./') else parts.path
        if path in BRANCH_LOCAL_FILES or path in {site['languages'][x]['file'] for x in LANGS}:
            return url
        if path.lower().endswith(IMAGE_SUFFIXES):
            return f'https://raw.githubusercontent.com/{up}/main/{path}'
        return f'https://github.com/{up}/blob/main/{path}' + (f'#{parts.fragment}' if parts.fragment else '')

    text = re.sub(r'\]\(([^)\s]+)', lambda m: '](' + fix(m[1]), text)
    return re.sub(r'\b(src|srcset|href)="([^"]+)"', lambda m: f'{m[1]}="{fix(m[2])}"', text)


def taxonomy_lines(site, lang, groups, sec_count):
    """The branch's contents: one table row per loop step, linking its sections and their subgroups."""
    rb = site['robotics']
    tx = rb['taxonomy']
    text = tx['text']
    picked = set(rb.get('cherry_pick') or [])
    lines = [f"| {text['step_head'][lang]} | {text['sections_head'][lang]} |", '|---|---|']
    for i, step in enumerate(tx['steps'], 1):
        cells = []
        for sec in step['sections']:
            meta = site['sections'][sec]
            cell = f"**[{sec} {meta[lang]}](#{sec_anchor(sec)})** ({sec_count.get(sec, 0)})"
            if sec in picked:
                cell += f" <sub>⤴ {text['picked'][lang]}</sub>"
            subs = [sub for sub in meta['subs'] if sub and groups.get((sec, sub))]
            links = [f"[{site['text']['subs'][sub][lang]}](#{sub_anchor(sec, sub)}) ({len(groups[(sec, sub)])})"
                     for sub in subs] if len(subs) > 1 else []
            for g in meta.get('guides') or []:
                if g.get('in_contents', True):
                    label, gap = guide_label(site, lang)
                    links.append(f"📖 [{label}{gap}{g['title'][lang]}]({guide_value(g, 'url', lang)})")
            cells.append(cell + (f"<br>{' · '.join(links)}" if links else ''))
        lines.append(f"| **{robotics_map.step_chip(step, i, lang)}**<br>{step['title'][lang]} | {'<br>'.join(cells)} |")
    return lines


def render_robotics(site, works, lang):
    rb = site['robotics']
    up, repo = site['repo'], rb['repo']
    stage, picks = robotics_scope(site)
    # A new repository has no retired anchors to keep, so render without them.
    site = {**site, 'anchor_aliases': {}}
    byid, groups, stage_see = index(works)
    here = [w for w in works if w['section'] in set(stage['sections']) | set(picks)]
    sec_count = Counter(w['section'] for w in here)
    out = []
    o = out.append

    # header: the branch's own hero; without one, the taxonomy figure takes its place
    hero = rb.get('hero')
    o(f'<!-- Generated by scripts/build_readme.py in {up} from data/*.yaml — edit the data upstream, not this file. -->\n')
    o('<div align="center">\n')
    o(f"# {rb['title']}\n")
    if hero:
        o(f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="{hero["dark"]}">\n'
          f'  <img src="{hero["light"]}" alt="{escape(hero_alt(site), quote=True)}" width="100%">\n</picture>\n')
    else:
        o(robotics_map.picture(site, lang) + '\n')
    o(f"{robotics_text(site, 'tagline', lang)}\n")
    upd = site['updated']
    o(f'[![Awesome](https://awesome.re/badge.svg)](https://awesome.re) '
      f'[![Branched from](https://img.shields.io/badge/branched_from-{up.split("/")[1].replace("-", "--")}-{GIT_COLOR}?logo=git&logoColor=white)](https://github.com/{up}) '
      f'[![Works](https://img.shields.io/badge/works-{len(here)}-blue.svg)](#contents) '
      f'[![Last updated](https://img.shields.io/badge/updated-{upd.replace("-", "--")}-brightgreen.svg)](https://github.com/{repo}/commits/main) '
      f'[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)\n')
    o(f'{language_links(site, lang)}\n')
    o('</div>\n')
    o(f"```console\n{rb['console'].strip()}\n```\n")
    if lang == 'ja':
        o(f"> [!NOTE]\n> {t(site, 'machine_note', lang)}\n")
    out += news_lines(site, lang)

    # what the list is about, then its taxonomy, which doubles as the contents
    o(f"## {robotics_text(site, 'overview_title', lang)}\n")
    o(robotics_text(site, 'overview', lang).strip() + '\n')
    out += anchor_lines(site, 'contents')
    o(f"## {robotics_text(site, 'taxonomy_title', lang)}\n")
    if hero:
        o(robotics_map.picture(site, lang) + '\n')
    o(robotics_text(site, 'taxonomy_intro', lang).strip() + '\n')
    o('\n'.join(taxonomy_lines(site, lang, groups, sec_count)) + '\n')
    extras = ' · '.join(f"[{x['title'][lang]}](#{x['anchor']})" for x in stage.get('extras') or [])
    if extras:
        o(f"🧭 {extras}\n")
    o(f"⎇ [{robotics_text(site, 'origin_title', lang)}](#branch) · "
      f"[{t(site, 'contact_title', lang)}](#contact) · [{t(site, 'citation_title', lang)}](#citation) · "
      f"[{robotics_text(site, 'upstream_link', lang)}](https://github.com/{up})\n")

    # where the branch comes from
    out += anchor_lines(site, 'branch')
    o(f"## ⎇ {robotics_text(site, 'origin_title', lang)}\n")
    o(robotics_text(site, 'origin', lang).strip() + '\n')
    o(branch_graph(site, lang, stage, picks, len(here), len(works)) + '\n')

    out += stage_lines(site, stage, lang, byid, groups, stage_see, all_subs=True)
    if picks:
        out += anchor_lines(site, 'cherry-picked')
        o(f"## {robotics_text(site, 'picked_title', lang)}\n")
        o(robotics_text(site, 'picked', lang).strip() + '\n')
        for sec in picks:
            out += section_lines(site, sec, lang, byid, groups, stage_see, all_subs=True)

    out += closing_lines(site, lang, note=robotics_text(site, 'contact_note', lang), credit=False)
    o(f"<p align=\"center\"><sub>⎇ {robotics_text(site, 'synced', lang)} {sync_stamp(site)} · {upd}</sub></p>\n")
    return upstream_links(finish(out), site, lang)


def robotics_outputs(site, works):
    """Yield (relative path, text) for every file the robotics branch repository publishes."""
    rb = site.get('robotics')
    if not rb:
        return
    for lang in LANGS:
        yield f"{rb['dir']}/{site['languages'][lang]['file']}", render_robotics(site, works, lang)
    yield f"{rb['dir']}/CONTRIBUTING.md", robotics_text(site, 'contributing_file').strip() + '\n'
    yield f"{rb['dir']}/AGENTS.md", robotics_text(site, 'agents_file').strip() + '\n'
    yield f"{rb['dir']}/CLAUDE.md", '@AGENTS.md\n'
    yield f"{rb['dir']}/LICENSE", (ROOT / 'LICENSE').read_text(encoding='utf-8')
    yield from robotics_map.outputs(site, works)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='validate and verify the READMEs are up to date')
    ap.add_argument('--allow-missing-ja', action='store_true', help='do not fail on empty Japanese summaries')
    args = ap.parse_args()
    site, works = load()
    errors, warnings = validate(site, works, strict_ja=not args.allow_missing_ja)
    errors += triage.validate(works, triage.load(ROOT))
    for w in warnings[:10]:
        print('warning:', w)
    if len(warnings) > 10:
        print(f'warning: … {len(warnings) - 10} more')
    if errors:
        for e in errors:
            print('error:', e)
        sys.exit(1)
    stale = []
    generated = [(ROOT / site['languages'][lang]['file'], render(site, works, lang)) for lang in LANGS]
    generated += [(ROOT / rel, svg) for rel, svg in engine_map.outputs(site)]
    generated += [(ROOT / rel, svg) for rel, svg in eval_ladder.outputs(site)]
    generated += [(ROOT / rel, svg) for rel, svg in stage_chart.outputs(site)]
    generated += [(ROOT / rel, text) for rel, text in robotics_outputs(site, works)]
    for path, text in generated:
        if args.check:
            if not path.exists() or path.read_text(encoding='utf-8') != text:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            print(f'wrote {path.relative_to(ROOT)} ({len(text) // 1024} KB)')
    if stale:
        print('error: out of date, run `python scripts/build_readme.py`:', ', '.join(stale))
        sys.exit(1)
    if args.check:
        links = check_local_links(ROOT)
        if links:
            for issue in links:
                print('error:', issue)
            sys.exit(1)
        print(f'ok: {len(works)} works, READMEs up to date')


if __name__ == '__main__':
    main()
