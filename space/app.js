'use strict';

const db = JSON.parse(document.getElementById('data').textContent);
const ui = {
  en: {
    title: 'Browse the catalog', total: 'catalog entries', updated: 'Updated',
    search: 'Search titles, summaries, tags…', all: 'All stages', survey: 'Surveys',
    sections: 'All topics', types: 'All types', paper: 'Paper', resource: 'Resource',
    reading: 'Reading', demo: 'Demo', matches: 'Results', clear: 'Clear filters',
    empty: 'No entries match your search. Try a different keyword or clear the filters.',
    more: 'Show more', lang: 'Language', stage: 'Research stage'
  },
  zh: {
    title: '浏览目录', total: '个收录条目', updated: '更新于',
    search: '搜索标题、摘要、标签…', all: '全部阶段', survey: '综述',
    sections: '全部主题', types: '全部类型', paper: '论文', resource: '资源',
    reading: '阅读材料', demo: '演示', matches: '匹配条目', clear: '清除筛选',
    empty: '没有找到匹配的条目。请尝试其他关键词，或清除筛选条件。',
    more: '显示更多', lang: '语言', stage: '研究阶段'
  },
  ja: {
    title: 'カタログを探す', total: '件の収録項目', updated: '更新日',
    search: 'タイトル・要約・タグを検索…', all: '全段階', survey: 'サーベイ',
    sections: 'すべてのテーマ', types: 'すべての種類', paper: '論文', resource: 'リソース',
    reading: '参考資料', demo: 'デモ', matches: '検索結果', clear: '条件をクリア',
    empty: '該当する項目がありません。キーワードを変えるか、検索条件をクリアしてください。',
    more: 'さらに表示', lang: '言語', stage: '研究段階'
  }
};

const el = id => document.getElementById(id);
const normalize = s => s.normalize('NFKC').toLowerCase().trim();
const stageOf = section => String(db.sections[section].stage ?? 'SV');
const params = new URLSearchParams(location.search);
const browserLang = navigator.language.split('-')[0];
let lang = [params.get('lang'), browserLang].find(code => Object.hasOwn(ui, code)) || 'en';
let stage = ['all', ...Object.keys(db.stages), 'SV'].includes(params.get('stage')) ? params.get('stage') : 'all';
let section = Object.hasOwn(db.sections, params.get('topic')) ? params.get('topic') : '';
if (section && stage !== 'all' && stageOf(section) !== stage) section = '';
const types = [...new Set(db.works.map(w => w.type))];
let kind = types.includes(params.get('type')) ? params.get('type') : '';
el('query').value = params.get('q') || '';
let limit = 30;

const indexed = db.works.map(work => {
  const group = db.sections[work.section];
  const sourceTexts = work.links.flatMap(([url, key]) => [url, ...Object.values(db.labels[key])]);
  const text = [work.id, work.title, work.section, work.date, ...(work.tags || []),
    ...(work.aliases || []), ...Object.values(work.tldr), ...Object.values(work.setup || {}).flat(),
    ...Object.keys(ui).flatMap(code => [group[code], ui[code][work.type], db.stages[group.stage]?.[code]]),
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

function updateUrl() {
  if (location.protocol === 'file:') return;
  const url = new URL(location.href);
  for (const [key, value] of Object.entries({
    lang, stage: stage === 'all' ? '' : stage, topic: section, type: kind, q: el('query').value.trim()
  })) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  if (url.href !== location.href) history.replaceState(null, '', url);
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
    (!section || work.section === section) && (!kind || work.type === kind) &&
    terms.every(term => haystack.includes(term)));
  el('count').textContent = t.matches + ' · ' + matches.length.toLocaleString(lang);
  el('clear').hidden = !(terms.length || stage !== 'all' || section || kind);
  el('results').replaceChildren(...matches.slice(0, limit).map(({work}) => renderRow(work)));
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
  el('catalog-title').textContent = t.title;
  el('totalLabel').textContent = t.total;
  el('updated').textContent = t.updated + ' · ' + db.updated;
  el('query').placeholder = t.search;
  el('query').setAttribute('aria-label', t.search);
  el('clear').textContent = t.clear;
  el('more').textContent = t.more;
  const stages = el('stages');
  stages.setAttribute('role', 'group');
  stages.setAttribute('aria-label', t.stage);
  const choices = [['all', t.all], ...Object.entries(db.stages).map(([id, names]) => [id, id + ' · ' + names[lang]]), ['SV', t.survey]];
  stages.replaceChildren(...choices.map(([id, label]) => {
    const b = node('button', label);
    b.dataset.stage = id;
    b.setAttribute('aria-pressed', stage === id);
    return b;
  }));
  const topics = Object.entries(db.sections).filter(([id]) => stage === 'all' || stageOf(id) === stage);
  options(el('section'), t.sections, topics.map(([id, names]) => [id, id + ' · ' + names[lang]]), section);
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
el('stages').onclick = e => {
  if (!e.target.dataset.stage) return;
  stage = e.target.dataset.stage;
  section = '';
  limit = 30;
  renderControls();
  el('stages').querySelector('[aria-pressed="true"]').focus();
};
el('query').oninput = () => { limit = 30; renderResults(); };
el('section').onchange = e => { section = e.target.value; limit = 30; renderResults(); };
el('kind').onchange = e => { kind = e.target.value; limit = 30; renderResults(); };
el('clear').onclick = () => {
  el('query').value = '';
  stage = 'all';
  section = kind = '';
  limit = 30;
  renderControls();
  el('query').focus();
};
el('more').onclick = () => {
  const previous = limit;
  limit += 30;
  renderResults();
  el('results').children[previous]?.querySelector('a')?.focus();
};
renderControls();
