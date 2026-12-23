/* 契約知識庫雲端瀏覽頁：瀏覽器內 SQLite（sql.js-httpvfs），只用 HTTP Range 抓需要的頁面。
   網址（# 後面）：
     #                         首頁
     #v=<資料表或檢視>&p=<頁>  瀏覽資料表
     #q=<預存查詢>&<參數>=...  執行預存查詢（&p=<頁> 換頁，頁數從 0 起算）
     #tables                   全部資料表（工程用）                                           */
'use strict';
const PAGE = 50;
const $app = document.getElementById('app');
var CAT = null, DB = null, WORKER = null;

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const qid = s => '"' + String(s).replace(/"/g, '""') + '"';
const hashParams = () => new URLSearchParams(location.hash.replace(/^#/, ''));
const href = obj => '#' + new URLSearchParams(obj).toString();
const go = obj => { location.hash = new URLSearchParams(obj).toString(); };
const plain = t => String(t).replace(/^[\u2460-\u24ff\u2776-\u2793]\s*/, '');   // 去掉檢視標題前的 ①②③
const short = t => String(t).replace(/（[^）]*）$/, '');                         // 「條文全文（中文三字以上）」→「條文全文」
const fmtN = n => Number(n).toLocaleString('zh-TW');
const secs = ms => (ms / 1000).toFixed(ms < 10000 ? 2 : 1) + ' 秒';

const ICON = {
  table: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10"/></svg>',
  search: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>',
  list: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01"/></svg>',
  home: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11 12 4.5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/></svg>',
  alert: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.1"/></svg>',
  info: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.1"/></svg>',
  empty: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5M8.5 11h5"/></svg>',
  prev: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m14.5 6-6 6 6 6"/></svg>',
  next: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m9.5 6 6 6-6 6"/></svg>',
};

/* 左側目錄：把既有的檢視（v:）、預存查詢（q:）分組；目錄沒列到的項目自動歸到「其他」，不會漏掉 */
const NAV = [
  ['來源與版本', ['v:01_資料來源', 'q:版本資訊']],
  ['契約與規則', ['v:02_契約類型', 'v:03_文件', 'v:04_規則', 'v:05_規則依據', 'v:07_範本與應記載事項對照', 'v:08_依據效力',
    'q:搜尋條款原文', 'q:搜尋規則', 'q:某類型套用哪些規則', 'q:某條規則的逐字依據', 'q:規則改版歷史']],
  ['法規與函釋', ['q:查法條', 'q:看某一條法條', 'v:09_行政函釋', 'q:查行政函釋']],
  ['英文資料集', ['v:06_條款出現率', 'v:10_ContractNLI判定', 'v:11_ACORD條款評分', 'v:12_MAUD併購問答', 'v:13_LEDGAR條款分類',
    'q:律師標註了哪些條款（CUAD）', 'q:某個 NDA 假設的判定統計（ContractNLI）']],
  ['建庫紀錄', ['q:建庫紀錄', 'q:依據原文變動', 't:tables']],
];
var SECTIONS = [];   // [{name, items:[{key, label, href, icon, desc}]}]

function buildNav() {
  const item = key => {
    const [k, name] = [key.slice(0, 1), key.slice(2)];
    if (k === 'v') { const v = CAT.views.find(x => x.name === name); return v && {key, label: plain(v.title), href: href({v: name}), icon: 'table', desc: v.description}; }
    if (k === 'q') { const q = CAT.queries.find(x => x.name === name); return q && {key, label: name, href: href({q: name}), icon: 'search', desc: q.description}; }
    return {key, label: '全部資料表', href: '#tables', icon: 'list', desc: '原始表與檢視（工程用）'};
  };
  const used = new Set();
  SECTIONS = NAV.map(([name, keys]) => ({name, items: keys.map(k => { used.add(k); return item(k); }).filter(Boolean)}));
  const rest = [...CAT.views.map(v => 'v:' + v.name), ...CAT.queries.map(q => 'q:' + q.name)].filter(k => !used.has(k)).map(item).filter(Boolean);
  if (rest.length) SECTIONS.push({name: '其他', items: rest});
  document.getElementById('nav').innerHTML =
    `<div class="nsec"><ul><li><a href="#" data-key="home">${ICON.home}<span>總覽</span></a></li></ul></div>` +
    SECTIONS.filter(s => s.items.length).map(s => `<div class="nsec"><h3>${esc(s.name)}</h3><ul>` +
      s.items.map(i => `<li><a href="${esc(i.href)}" data-key="${esc(i.key)}">${ICON[i.icon]}<span>${esc(i.label)}</span></a></li>`).join('') +
      '</ul></div>').join('');
}

function setNav(key) {
  document.querySelectorAll('#nav a').forEach(a => {
    if (a.dataset.key === key) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const sec = SECTIONS.find(s => s.items.some(i => i.key === key));
  return sec ? sec.name : '';
}

function crumb(section) {
  return `<div class="crumb"><a href="#">契約知識庫</a>${section ? `<span aria-hidden="true">›</span><span>${esc(section)}</span>` : ''}</div>`;
}

function toggleNav(open) {
  document.body.classList.toggle('nav-open', open);
  document.getElementById('menu').setAttribute('aria-expanded', String(open));
  document.getElementById('menu').setAttribute('aria-label', open ? '關閉選單' : '開啟選單');
}

/* 頂列全域搜尋：範圍＝既有的「找東西」搜尋，送出就走原本的 #q= 網址 */
function setupSearch() {
  const sel = document.getElementById('gs-scope');
  sel.innerHTML = CAT.searches.map((s, i) => `<option value="${i}">${esc(short(s.label))}</option>`).join('');
  const ph = () => { const s = CAT.searches[sel.value]; if (s) document.getElementById('gs-q').placeholder = '例：' + s.example; };
  sel.addEventListener('change', ph); ph();
  document.getElementById('gs').addEventListener('submit', e => {
    e.preventDefault();
    const s = CAT.searches[sel.value], v = document.getElementById('gs-q').value.trim();
    if (!s) return;
    if (!v) { document.getElementById('gs-q').focus(); return; }
    go({q: s.query, [s.param]: v});
  });
}
function syncSearch(qname, hp) {   // 在搜尋結果頁時，頂列顯示目前的範圍與關鍵字
  const i = CAT.searches.findIndex(s => s.query === qname);
  if (i < 0) return;
  const sel = document.getElementById('gs-scope');
  sel.value = String(i); sel.dispatchEvent(new Event('change'));
  document.getElementById('gs-q').value = hp.get(CAT.searches[i].param) || '';
}

var busy = 0;
const progress = on => { busy = Math.max(0, busy + (on ? 1 : -1)); document.getElementById('progress').classList.toggle('on', busy > 0); };

async function boot() {
  const bust = '?t=' + Date.now();
  const [cfg, cat] = await Promise.all([
    fetch('config.json' + bust).then(r => r.json()),
    fetch('catalog.json' + bust).then(r => r.json())]);
  CAT = cat;
  document.getElementById('ver').textContent = 'v' + cat.version;
  document.getElementById('ver').title = '版本 ' + cat.version;
  buildNav();
  setupSearch();
  const abs = u => new URL(u, location.href).href;   // 背景執行緒以自己的位置解析相對路徑，所以一律給完整網址
  cfg.urlPrefix = abs(cfg.urlPrefix);
  // 每次開啟頁面用新的快取鍵：瀏覽器磁碟快取裡跨次造訪的部分內容（Range）曾導致讀錯；CDN 不看查詢字串，所以仍命中 CDN 快取
  cfg.cacheBust = (cfg.cacheBust || '') + '.' + Date.now().toString(36);
  // 自我檢查：用 Range 讀第一個切片開頭，必須是原樣的 SQLite 檔頭（網站若壓縮或改寫內容，這裡就會擋下並說明）
  const probe = await fetch(cfg.urlPrefix + '000' + (cfg.urlSuffix || ''), {headers: {Range: 'bytes=0-15'}});
  const head = new TextDecoder().decode(new Uint8Array(await probe.arrayBuffer()).slice(0, 15));
  if (probe.status !== 206 || head !== 'SQLite format 3') {
    throw new Error(`資料庫檔案讀取方式不正確（HTTP ${probe.status}，檔頭「${head.replace(/[^\x20-\x7e]/g, '?')}」）。請通知維護者。`);
  }
  WORKER = await createDbWorker([{from: 'inline', config: cfg}], abs('vendor/sqlite.worker.js'), abs('vendor/sql-wasm.wasm'));
  DB = WORKER.db;
  window.addEventListener('hashchange', route);
  route();
}

async function sql(text, params) {
  progress(true);
  try { return await DB.query(text, params || {}); } finally { progress(false); }
}

const STATUS = {published: '已發布', rejected: '未過品質關卡（沒有發布，舊版照常可用）', failed: '失敗（舊版照常可用）', unchanged: '內容沒變，沿用現行版'};
const twTime = s => {   // 資料庫存 UTC（ISO-8601），畫面顯示台灣時間
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleString('zh-TW', {timeZone: 'Asia/Taipei', hour12: false});
};
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?Z$/;
const CUT = 300;
const fmt = t => esc(t).replace(/【/g, '<mark>').replace(/】/g, '</mark>');

function cell(v, col, cls) {
  let lab = ` data-label="${esc(col)}"`;
  if (v === null || v === undefined) return `<td class="null ${cls || ''}"${lab}><span aria-label="空白">—</span></td>`;
  if (cls) lab += ` class="${cls}"`;
  if (typeof v === 'number') return `<td${lab}>${v}</td>`;
  if (ISO.test(v)) v = twTime(v);
  if (STATUS[v]) v = STATUS[v];
  const s = String(v);
  if (s.length <= CUT) return `<td${lab}>${fmt(s)}</td>`;
  return `<td${lab} data-full="${esc(s)}">${fmt(s.slice(0, CUT))}…<button type="button" class="more" aria-expanded="false">展開全文（${fmtN(s.length)} 字）</button></td>`;
}

// 展開／收合長文字（事件委派，展開後仍保留【】命中標記）
$app.addEventListener('click', e => {
  const b = e.target.closest('button.more');
  if (!b) return;
  const td = b.closest('td'), s = td.dataset.full;
  const open = b.getAttribute('aria-expanded') !== 'true';
  td.innerHTML = (open ? fmt(s) : fmt(s.slice(0, CUT)) + '…') +
    `<button type="button" class="more" aria-expanded="${open}">${open ? '收合' : `展開全文（${fmtN(s.length)} 字）`}</button>`;
  td.querySelector('button.more').focus({preventScroll: true});
});

function table(rows, caption) {
  const cols = Object.keys(rows[0]);
  // 欄寬：數字靠右；短欄不換行；長文字欄給最小寬度，表格太寬就左右捲動，不擠成一字一行
  const shown = v => (v === null || v === undefined) ? '' : String(ISO.test(v) ? twTime(v) : (STATUS[v] || v));
  const cls = cols.map(c => {
    if (rows.some(r => typeof r[c] === 'number') && rows.every(r => r[c] === null || r[c] === undefined || typeof r[c] === 'number')) return 'num';
    const n = Math.max(...rows.map(r => Math.min([...shown(r[c])].length, CUT)));
    const code = n <= 32 && rows.every(r => /^[\x21-\x7e]*$/.test(shown(r[c])));   // 代碼、網址片段之類不含空白的英數字
    return n <= 14 || code ? 'nw' : n > 40 ? 'w' : 'm';
  });
  return `<div class="tbl" tabindex="0" role="region" aria-label="${esc(caption)}"><table><caption class="sr">${esc(caption)}</caption><thead><tr>` +
    cols.map((c, i) => `<th scope="col" class="${cls[i]}">${esc(c)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + cols.map((c, i) => cell(r[c], c, cls[i])).join('') + '</tr>').join('') + '</tbody></table></div>';
}

const loading = msg => `<div class="loading" role="status">${esc(msg)}</div>`;
const note = (kind, title, body) => `<div class="note ${kind}" role="${kind === 'err' ? 'alert' : 'status'}">${ICON[kind === 'empty' ? 'empty' : kind === 'err' || kind === 'warn' ? 'alert' : 'info']}<div><strong>${esc(title)}</strong>${body ? `<p>${body}</p>` : ''}</div></div>`;
const emptyState = hint => note('empty', '沒有符合的資料', hint || '試試較短或不同的關鍵字。');

/* 結果工具列：筆數＋耗時＋換頁 */
function resultBar({from, to, total, capped, ms, prev, next, foot}) {
  const count = total !== undefined
    ? `共 <b>${fmtN(total)}</b> 筆${capped ? '（只列前 ' + fmtN(total) + ' 筆）' : ''}`
    : `第 <b>${fmtN(from)}–${fmtN(to)}</b> 筆`;
  const range = total !== undefined && (prev || next) ? `<span class="pg">第 ${fmtN(from)}–${fmtN(to)} 筆</span>` : '';
  const pager = (prev || next) ? `<div class="pager" role="navigation" aria-label="換頁">${range}
      <a class="btn" ${prev ? `href="${esc(prev)}"` : 'aria-disabled="true"'}>${ICON.prev}上一頁</a>
      <a class="btn" ${next ? `href="${esc(next)}"` : 'aria-disabled="true"'}>下一頁${ICON.next}</a></div>` : '';
  if (foot) return pager ? `<div class="bar foot">${pager}</div>` : '';
  return `<div class="bar"><span class="count">${count}</span>${ms !== undefined ? `<span class="sub">耗時 ${secs(ms)}</span>` : ''}${pager}</div>`;
}

async function stats() {
  try {
    const s = await WORKER.worker.getStats();
    if (s) return `<p class="stats">這次只從雲端讀了 ${(s.totalFetchedBytes / 1e6).toFixed(1)} MB（資料庫共 ${(s.totalBytes / 1e6).toFixed(0)} MB）</p>`;
  } catch (e) { /* 統計只是輔助資訊 */ }
  return '';
}

/* 首頁關鍵數字：只數小表（有索引、讀取量小），每個數字連到既有的檢視或查詢 */
const KPI = [
  ['source', '資料來源', '官方與公開來源＋本庫整理，各附授權與用途', {v: '01_資料來源'}],
  ['contract_type', '契約類型', 'SALI 國際分類＋台灣消費者契約＋Common Paper', {v: '02_契約類型'}],
  ['document', '文件', '範本、應記載事項、真實合約與 Common Paper', {v: '03_文件'}],
  ['rule', '審閱規則', '官方規則（行政院公告逐項轉換）＋經銷代理草稿規則', {v: '04_規則'}],
  ['law', '法規', '全國法規資料庫的法律與命令，可全文搜尋', {q: '查法條'}],
  ['ruling', '行政函釋', '金管會／銀行局行政函釋全文（含廢止註記）', {v: '09_行政函釋'}],
];

async function home() {
  setNav('home');
  const searchRows = CAT.searches.map((s, i) => `<form class="srow" data-q="${esc(s.query)}" data-p="${esc(s.param)}">
      <label for="hs${i}">${esc(short(s.label))}${s.label !== short(s.label) ? `<small>${esc(s.label.slice(short(s.label).length).replace(/^（|）$/g, ''))}</small>` : ''}</label>
      <input id="hs${i}" placeholder="例：${esc(s.example)}" enterkeyhint="search" required><button class="btn">查詢</button></form>`).join('');
  const idx = SECTIONS.map(sec => {
    const vs = sec.items.filter(i => i.icon === 'table');
    return vs.length ? `<li class="grp">${esc(sec.name)}</li>` + vs.map(i => `<li><a href="${esc(i.href)}">${ICON.table}<div><b>${esc(i.label)}</b><span>${esc(i.desc || '')}</span></div><i aria-hidden="true">›</i></a></li>`).join('') : '';
  }).join('');
  $app.innerHTML = `<div class="hero">${crumb('')}<h1>契約知識庫</h1>
      <p class="desc">政府範本、應記載事項、全國法規、CUAD 真實合約、SALI 分類、Common Paper，全部公開資料。每週自動更新。</p>
      <div class="meta" id="status" aria-live="polite">${loading('讀取版本資訊…').replace('class="loading"', 'class="loading" style="padding:0"')}</div></div>
    <h2>關鍵數字</h2>
    <div class="kpis" id="kpis">${KPI.map(([t, l, d, to]) => `<a class="kpi" href="${esc(href(to))}"><span class="n sk" data-t="${t}" aria-label="讀取中"></span><span class="l">${esc(l)}</span><span class="d">${esc(d)}</span></a>`).join('')}</div>
    <div class="cols">
      <section><h2>搜尋</h2><div class="panel">${searchRows}</div>
        <p class="hint" style="margin-top:8px">輸入後按 <kbd>Enter</kbd> 查詢。全文搜尋以三個字為單位比對，中文請輸入三個字以上。</p>
        <h2>建庫與變動</h2>
        <div class="links"><a class="btn" href="${esc(href({q: '建庫紀錄'}))}">${ICON.search}每次自動建庫的結果</a>
          <a class="btn" href="${esc(href({q: '依據原文變動'}))}">${ICON.search}依據原文變動（哪些規則要重看）</a>
          <a class="btn" href="${esc(href({q: '版本資訊'}))}">${ICON.search}版本詳細</a>
          <a class="btn" href="#tables">${ICON.list}全部資料表（工程用）</a></div></section>
      <section><h2>資料表</h2><ul class="idx panel">${idx}</ul></section>
    </div>`;
  $app.querySelectorAll('form.srow').forEach(f => f.addEventListener('submit', e => {
    e.preventDefault();
    go({q: f.dataset.q, [f.dataset.p]: f.querySelector('input').value.trim()});
  }));
  const st = document.getElementById('status');
  try {
    const m = Object.fromEntries((await sql('SELECT key, value FROM kb_meta')).map(r => [r.key, r.value]));
    const b = (await sql('SELECT started_at, status, kb_version, error FROM state_build_run ORDER BY id DESC LIMIT 1'))[0] || {};
    const cls = {published: 'ok', unchanged: 'ok', rejected: 'warn', failed: 'bad'}[b.status] || 'warn';
    const mark = {ok: '✓', warn: '!', bad: '✕'}[cls];
    st.innerHTML = `<span>目前版本 <code>${esc(m.kb_version)}</code></span><span>建於 ${esc(twTime(m.built_at || ''))}</span>` +
      `<span>最近一次自動建庫 ${esc(twTime(b.started_at || ''))}</span><span class="pill ${cls}"><span aria-hidden="true">${mark}</span>${esc(STATUS[b.status] || b.status || '')}</span>` +
      (b.error ? `<span>${esc(String(b.error).slice(0, 200))}</span>` : '');
  } catch (e) {
    st.innerHTML = `<span class="pill warn"><span aria-hidden="true">!</span>讀不到版本資訊</span><span>${esc(e.message)}</span>`;
  }
  for (const [t] of KPI) {
    const el = document.querySelector(`.kpi .n[data-t="${t}"]`);
    if (!el) break;   // 已離開首頁
    let n = '—';
    try { n = fmtN((await sql(`SELECT count(*) AS n FROM ${qid(t)}`))[0].n); } catch (e) { /* 數字只是導覽輔助，讀不到就顯示「—」 */ }
    el.textContent = n; el.classList.remove('sk'); el.removeAttribute('aria-label');
  }
}

function header(section, title, desc, extra) {
  return `<div class="phead">${crumb(section)}<h1>${esc(title)}</h1>${desc ? `<p class="desc">${esc(desc)}</p>` : ''}${extra || ''}</div>`;
}

async function browse(name, p) {
  const known = CAT.views.find(v => v.name === name) || CAT.tables.find(t => t.name === name);
  if (!known) throw new Error('沒有這張表：' + name);
  const isView = CAT.views.some(v => v.name === name);
  const section = isView ? setNav('v:' + name) : (setNav('t:tables'), '全部資料表');
  const head = header(section, plain(known.title || name), known.description,
    `<div class="meta"><span>${isView ? '檢視' : '資料表'}</span><code>${esc(name)}</code></div>`);
  $app.innerHTML = head + loading('讀取中…');
  const t0 = performance.now();
  const rows = await sql(`SELECT * FROM ${qid(name)} LIMIT ${PAGE + 1} OFFSET ${p * PAGE}`);
  const ms = performance.now() - t0;
  const more = rows.length > PAGE, shown = rows.slice(0, PAGE);
  if (!shown.length) {
    $app.innerHTML = head + (p > 0 ? emptyState(`第 ${p + 1} 頁之後沒有資料。<a href="${esc(href({v: name}))}">回第 1 頁</a>`) : emptyState('這張表目前沒有資料。'));
    return;
  }
  const nav = {from: p * PAGE + 1, to: p * PAGE + shown.length, ms,
    prev: p > 0 ? href({v: name, p: p - 1}) : null, next: more ? href({v: name, p: p + 1}) : null};
  $app.innerHTML = head + resultBar(nav) + table(shown, plain(known.title || name)) + resultBar(Object.assign({foot: true}, nav)) + await stats();
}

async function query(name, hp) {
  const q = CAT.queries.find(x => x.name === name);
  if (!q) throw new Error('沒有這個查詢：' + name);
  const section = setNav('q:' + name);
  syncSearch(name, hp);
  const vals = Object.fromEntries(q.params.map(p => [p, hp.get(p) || '']));
  const fts = /MATCH/.test(q.sql);
  const srch = CAT.searches.find(s => s.query === name);
  const form = q.params.length ? `<form class="qform" id="qf" autocomplete="off">${q.params.map((p, i) =>
    `<div class="fld"><label for="qf${i}">${esc(p)}</label><input id="qf${i}" name="${esc(p)}" value="${esc(vals[p])}" enterkeyhint="search"${srch && srch.param === p ? ` placeholder="例：${esc(srch.example)}"` : ''} required></div>`).join('')}
    <button class="btn primary">${ICON.search}查詢</button>
    <p class="hint"><span class="ek">按 <kbd>Enter</kbd> 查詢${fts ? '　·　' : ''}</span>${fts ? '全文搜尋以三個字為單位比對，中文請輸入三個字以上' : ''}</p></form>` : '';
  const head = header(section, name, q.description, form);
  const bind = () => {
    const f = document.getElementById('qf');
    if (f) f.addEventListener('submit', e => {
      e.preventDefault();
      go(Object.assign({q: name}, Object.fromEntries([...f.querySelectorAll('input')].map(i => [i.name, i.value.trim()]))));
    });
  };
  if (q.params.length && q.params.some(p => !vals[p])) {
    $app.innerHTML = head + note('info', '尚未查詢', '填好上方條件後按 Enter 或「查詢」。');
    bind();
    const first = document.querySelector('#qf input');
    if (first && matchMedia('(min-width: 861px)').matches) first.focus({preventScroll: true});
    return;
  }
  const tooShort = fts && q.params.some(p => [...vals[p]].length < 3 && /[^\x00-\x7f]/.test(vals[p]));
  if (tooShort) { $app.innerHTML = head + note('warn', '關鍵字太短', '中文關鍵字請輸入三個字以上（全文搜尋以三字為單位比對）。'); bind(); return; }
  $app.innerHTML = head + loading('查詢中…第一次查詢要從雲端讀索引，約需幾秒');
  bind();
  const params = Object.fromEntries(q.params.map(p => [':' + p, fts ? '"' + vals[p].replace(/"/g, '""') + '"' : vals[p]]));
  const t0 = performance.now();
  const rows = await sql(q.sql, params);
  const ms = performance.now() - t0;
  if (!rows.length) { $app.innerHTML = head + emptyState(fts ? '試試較短、較常見的詞，或換一個說法。' : '試試其他條件。'); bind(); return; }
  const pages = Math.ceil(rows.length / PAGE);
  const p = Math.min(Math.max(0, parseInt(hp.get('p') || '0', 10) || 0), pages - 1);
  const base = Object.assign({q: name}, vals);
  const shown = rows.slice(p * PAGE, (p + 1) * PAGE);
  const nav = {total: rows.length, capped: /LIMIT\s+\d+\s*$/i.test(q.sql) && rows.length === +q.sql.match(/LIMIT\s+(\d+)\s*$/i)[1], ms,
    from: p * PAGE + 1, to: p * PAGE + shown.length,
    prev: p > 0 ? href(Object.assign({}, base, p - 1 ? {p: p - 1} : {})) : null,
    next: p < pages - 1 ? href(Object.assign({}, base, {p: p + 1})) : null};
  $app.innerHTML = head + resultBar(nav) + table(shown, name + ' 查詢結果') + resultBar(Object.assign({foot: true}, nav)) + await stats();
  bind();
}

function tables() {
  setNav('t:tables');
  $app.innerHTML = header('建庫紀錄', '全部資料表', '原始表與檢視，點進去可逐頁瀏覽。') +
    `<div class="tlist">${CAT.tables.map(t => `<a href="${esc(href({v: t.name}))}"><span>${esc(plain(t.title))}</span><code>${esc(t.name)}</code></a>`).join('')}</div>`;
}

async function route() {
  const hp = hashParams();
  toggleNav(false);
  window.scrollTo(0, 0);
  try {
    if (hp.has('v')) await browse(hp.get('v'), Math.max(0, parseInt(hp.get('p') || '0', 10) || 0));
    else if (hp.has('q')) await query(hp.get('q'), hp);
    else if (location.hash === '#tables') tables();
    else await home();
  } catch (e) {
    $app.innerHTML = note('err', '出錯了', esc(e.message || e)) + '<p><a class="btn" href="#">回首頁</a></p>';
  }
}

document.getElementById('menu').addEventListener('click', () => toggleNav(!document.body.classList.contains('nav-open')));
document.getElementById('scrim').addEventListener('click', () => toggleNav(false));
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && document.body.classList.contains('nav-open')) { toggleNav(false); document.getElementById('menu').focus(); }
  if (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); document.getElementById('gs-q').focus(); }
});

window.go = go;
boot().catch(e => { $app.innerHTML = note('err', '連不上資料庫', esc(e.message || e)); });
