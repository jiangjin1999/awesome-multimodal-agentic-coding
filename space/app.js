'use strict';

const db = JSON.parse(document.getElementById('data').textContent);
const ui = {
  en: {
    total: 'catalog entries', updated: 'Updated',
    search: 'Search titles, summaries, tags…', all: 'All entries',
    types: 'All types', paper: 'Paper', resource: 'Resource',
    reading: 'Reading', demo: 'Demo', matches: 'Results', clear: 'Clear filters',
    empty: 'No entries match your search. Try a different keyword or clear the filters.',
    more: 'Show more', lang: 'Language', stage: 'Stage'
  },
  zh: {
    total: '个收录条目', updated: '更新于',
    search: '搜索标题、摘要、标签…', all: '全部条目',
    types: '全部类型', paper: '论文', resource: '资源',
    reading: '阅读材料', demo: '演示', matches: '匹配条目', clear: '清除筛选',
    empty: '没有找到匹配的条目。请尝试其他关键词，或清除筛选条件。',
    more: '显示更多', lang: '语言', stage: '阶段'
  },
  ja: {
    total: '件の収録項目', updated: '更新日',
    search: 'タイトル・要約・タグを検索…', all: '全項目',
    types: 'すべての種類', paper: '論文', resource: 'リソース',
    reading: '参考資料', demo: 'デモ', matches: '検索結果', clear: '条件をクリア',
    empty: '該当する項目がありません。キーワードを変えるか、検索条件をクリアしてください。',
    more: 'さらに表示', lang: '言語', stage: '段階'
  }
};

const el = id => document.getElementById(id);
const normalize = s => s.normalize('NFKC').toLowerCase().trim();
const stageOf = section => String(db.sections[section].stage ?? 'SV');
const types = [...new Set(db.works.map(w => w.type))];
let lang, stage, section, sub, kind;
let limit = 30;

function readLocation() {
  const params = new URLSearchParams(location.search);
  lang = [params.get('lang'), navigator.language.split('-')[0]].find(code => Object.hasOwn(ui, code)) || 'en';
  section = Object.hasOwn(db.sections, params.get('topic')) ? params.get('topic') : '';
  stage = section ? stageOf(section) : params.get('stage');
  if (![...Object.keys(db.stages), 'SV'].includes(stage)) stage = 'all';
  if (stage === 'SV') section = 'SV';
  sub = db.sections[section]?.children?.some(item => item.id === params.get('sub')) ? params.get('sub') : '';
  kind = types.includes(params.get('type')) ? params.get('type') : '';
  el('query').value = params.get('q') || '';
}
readLocation();

const indexed = db.works.map(work => {
  const group = db.sections[work.section];
  const sourceTexts = work.links.flatMap(([url, key]) => [url, ...Object.values(db.labels[key])]);
  const text = [work.id, work.title, work.section, work.date, ...(work.tags || []),
    ...(work.aliases || []), ...Object.values(work.tldr), ...Object.values(work.setup || {}).flat(),
    ...Object.keys(ui).flatMap(code => [group[code], db.subs[work.sub]?.[code], ui[code][work.type], db.stages[group.stage]?.[code]]),
    ...sourceTexts];
  return {work, haystack: normalize(text.join(' '))};
});

function node(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function externalLink(label, url) {
  const a = node('a', label);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}

function routeUrl(targetStage, topic, subgroup) {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries({
    lang, stage: targetStage === 'all' ? '' : targetStage, topic, sub: subgroup,
    type: kind, q: el('query').value.trim()
  })) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  return url;
}

function updateUrl() {
  for (const a of document.querySelectorAll('a[data-stage]')) {
    const url = routeUrl(a.dataset.stage, a.dataset.topic, a.dataset.sub);
    url.hash = 'listing';
    a.href = url;
  }
  const url = routeUrl(stage, section, sub);
  if (location.protocol !== 'file:' && url.href !== location.href) history.replaceState(null, '', url);
}

function chapterLink(label, targetStage, topic = '', subgroup = '', count = null) {
  const a = node('a', label);
  Object.assign(a.dataset, {stage: targetStage, topic, sub: subgroup});
  if (targetStage === stage && topic === section && subgroup === sub) a.setAttribute('aria-current', 'true');
  if (count !== null) a.append(node('span', count.toLocaleString(lang), 'entry-count'));
  return a;
}

function readmeLink(label, anchor) {
  const file = db.languages[lang].file;
  return externalLink(label, 'https://github.com/' + db.repo + '/blob/main/' + file + '#' + anchor);
}

function renderDirectory() {
  el('all-entries').replaceChildren(chapterLink(ui[lang].all, 'all', '', '', db.works.length));
  const chapters = db.directory.map(({id, sections, extras}) => {
    const group = node('section', '', 'chapter');
    const heading = node('h3', '');
    heading.append(chapterLink(ui[lang].stage + ' ' + id + ' · ' + db.stages[id][lang], id));
    const list = node('ul', '');
    for (const number of sections) {
      const topic = db.sections[number];
      const item = node('li', '');
      item.append(chapterLink(number + ' ' + topic[lang], id, number, '', topic.count));
      const nested = node('ul', '');
      for (const guide of topic.guides) {
        const line = node('li', '');
        line.append(externalLink(guide.title[lang], guide.url[lang]));
        nested.append(line);
      }
      for (const child of topic.children) {
        const line = node('li', '');
        line.append(chapterLink(db.subs[child.id][lang], id, number, child.id, child.count));
        nested.append(line);
      }
      if (nested.children.length) item.append(nested);
      list.append(item);
    }
    for (const extra of extras) {
      const line = node('li', '');
      line.append(readmeLink(extra.title[lang], extra.anchor));
      list.append(line);
    }
    group.append(heading, list);
    return group;
  });
  el('chapters').replaceChildren(...chapters);
  const survey = db.sections.SV;
  el('directory-footer').replaceChildren(
    chapterLink(survey[lang], 'SV', 'SV', '', survey.count),
    readmeLink(db.navigation.contact_title[lang], 'contact'),
    readmeLink(db.navigation.citation_title[lang], 'citation')
  );
}

function sectionName(id) {
  return (id === 'SV' ? '' : id + ' ') + db.sections[id][lang];
}

function selectionName() {
  if (section) return sectionName(section) + (sub ? ' / ' + db.subs[sub][lang] : '');
  if (stage === 'all') return ui[lang].all;
  return ui[lang].stage + ' ' + stage + ' · ' + db.stages[stage][lang];
}

function renderRow(w) {
  const row = document.createElement('article');
  const meta = node('div', '', 'meta');
  meta.append(node('b', ui[lang][w.type]), document.createTextNode([w.section, w.date].filter(Boolean).join(' · ')));
  const content = document.createElement('div');
  const title = document.createElement('h3');
  title.append(externalLink(w.title, w.links[0][0]));
  meta.title = db.sections[w.section][lang];
  content.append(title, node('p', w.tldr[lang]));
  if (w.links.length > 1) {
    const links = node('div', '', 'links');
    for (const [url, key] of w.links.slice(1)) {
      const a = externalLink(db.labels[key][lang], url);
      a.title = url;
      links.append(a);
    }
    content.append(links);
  }
  row.append(meta, content);
  return row;
}

function renderResults() {
  const t = ui[lang];
  const terms = normalize(el('query').value).split(/\s+/).filter(Boolean);
  const matches = indexed.filter(({work, haystack}) =>
    (stage === 'all' || stageOf(work.section) === stage) &&
    (!section || work.section === section) && (!sub || work.sub === sub) && (!kind || work.type === kind) &&
    terms.every(term => haystack.includes(term)));
  el('count').textContent = t.matches + ' · ' + matches.length.toLocaleString(lang);
  el('clear').hidden = !(terms.length || stage !== 'all' || section || kind);
  el('selection').textContent = selectionName();
  const rows = document.createDocumentFragment();
  let lastSection, lastSub;
  for (const {work} of matches.slice(0, limit)) {
    if (!section && work.section !== lastSection) rows.append(node('h3', sectionName(work.section), 'topic-heading'));
    if (!sub && work.sub && (work.section !== lastSection || work.sub !== lastSub)) {
      rows.append(node('h4', db.subs[work.sub][lang], 'sub-heading'));
    }
    rows.append(renderRow(work));
    lastSection = work.section;
    lastSub = work.sub;
  }
  el('results').replaceChildren(rows);
  el('related').replaceChildren();
  if (section === 'SV' && !terms.length && !kind) {
    el('related').append(node('b', db.navigation.related_lists[lang]),
      ...db.related.map(item => externalLink(item.name, item.url)));
  }
  if (!matches.length) el('results').append(node('p', t.empty, 'empty'));
  el('more').hidden = limit >= matches.length;
  updateUrl();
}

function options(select, first, choices, value) {
  select.replaceChildren(new Option(first, ''), ...choices.map(([id, label]) => new Option(label, id)));
  select.value = value;
  select.setAttribute('aria-label', first);
}

function renderControls() {
  const t = ui[lang];
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : lang;
  el('langs').setAttribute('aria-label', t.lang);
  for (const b of el('langs').children) b.setAttribute('aria-pressed', b.dataset.lang === lang);
  el('intro').textContent = db.tagline[lang];
  el('catalog-title').textContent = db.navigation.contents[lang];
  el('back').textContent = db.navigation.back_to_contents[lang];
  el('totalLabel').textContent = t.total;
  el('updated').textContent = t.updated + ' · ' + db.updated;
  el('query').placeholder = t.search;
  el('query').setAttribute('aria-label', t.search);
  el('clear').textContent = t.clear;
  el('more').textContent = t.more;
  renderDirectory();
  options(el('kind'), t.types, types.map(id => [id, t[id] || id]), kind);
  renderResults();
}

el('total').textContent = db.works.length;
el('github').href = 'https://github.com/' + db.repo;
el('github').target = '_blank';
el('github').rel = 'noopener noreferrer';
const colors = ['#22519d', '#3b827d', '#bf7039', '#88919a'];
[...Object.keys(db.stages), 'SV'].forEach((id, i) => {
  const segment = document.createElement('span');
  segment.style.flex = db.works.filter(w => stageOf(w.section) === id).length;
  segment.style.background = colors[i % colors.length];
  el('distribution').append(segment);
});
el('langs').onclick = e => {
  if (!e.target.dataset.lang) return;
  lang = e.target.dataset.lang;
  renderControls();
};
document.querySelector('.catalog').addEventListener('click', e => {
  const link = e.target.closest('a[data-stage]');
  if (!link || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  ({stage, topic: section, sub} = link.dataset);
  if (location.protocol !== 'file:' && link.href !== location.href) history.pushState(null, '', link.href);
  limit = 30;
  renderControls();
  el('selection').focus({preventScroll: true});
  el('listing').scrollIntoView();
});
window.addEventListener('popstate', () => {
  readLocation();
  limit = 30;
  renderControls();
});
el('query').oninput = () => { limit = 30; renderResults(); };
el('kind').onchange = e => { kind = e.target.value; limit = 30; renderResults(); };
el('clear').onclick = () => {
  el('query').value = '';
  stage = 'all';
  section = sub = kind = '';
  limit = 30;
  renderControls();
  el('query').focus();
};
el('more').onclick = () => {
  const previous = limit;
  limit += 30;
  renderResults();
  el('results').querySelectorAll('article')[previous]?.querySelector('a')?.focus();
};
renderControls();
