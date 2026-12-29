/* 契約知識庫雲端瀏覽頁：瀏覽器內 SQLite（sql.js-httpvfs），只用 HTTP Range 抓需要的頁面。
   網址（# 後面）：
     #                         首頁
     #v=<資料表或檢視>&p=<頁>  瀏覽資料表
     #q=<預存查詢>&<參數>=...  執行預存查詢
     #tables                   全部資料表（工程用）                                           */
'use strict';
const PAGE = 50;
const $app = document.getElementById('app');
var CAT = null, DB = null, WORKER = null;

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const qid = s => '"' + String(s).replace(/"/g, '""') + '"';
const hashParams = () => new URLSearchParams(location.hash.replace(/^#/, ''));
const go = obj => { location.hash = new URLSearchParams(obj).toString(); };

async function boot() {
  const bust = '?t=' + Date.now();
  const [cfg, cat] = await Promise.all([
    fetch('config.json' + bust).then(r => r.json()),
    fetch('catalog.json' + bust).then(r => r.json())]);
  CAT = cat;
  document.getElementById('ver').textContent = '版本 ' + cat.version;
  const abs = u => new URL(u, location.href).href;   // 背景執行緒以自己的位置解析相對路徑，所以一律給完整網址
  cfg.urlPrefix = abs(cfg.urlPrefix);
  // 每次開啟頁面用新的快取鍵：瀏覽器磁碟快取裡跨次造訪的部分內容（Range）曾導致讀錯；CDN 不看查詢字串，所以仍命中 CDN 快取
  // 快取鍵固定為資料庫版本：雲端 CDN 才會命中（每塊約 0.2 秒；每次換鍵會全部落空、每塊約 1.8 秒）。
  // 瀏覽器端改由背景執行緒的請求標頭 Cache-Control: no-cache 每次向網路確認，避免跨次造訪的部分內容讀錯。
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
  return await DB.query(text, params || {});
}

const STATUS = {published: '已發布', rejected: '未過品質關卡（沒有發布，舊版照常可用）', failed: '失敗（舊版照常可用）', unchanged: '內容沒變，沿用現行版'};
const twTime = s => {   // 資料庫存 UTC（ISO-8601），畫面顯示台灣時間
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleString('zh-TW', {timeZone: 'Asia/Taipei', hour12: false});
};
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?Z$/;

function cell(v, col) {
  const lab = ` data-label="${esc(col)}"`;
  if (v === null || v === undefined) return `<td class="null"${lab}>—</td>`;
  if (typeof v === 'number') return `<td class="num"${lab}>${v}</td>`;
  if (ISO.test(v)) v = twTime(v);
  if (STATUS[v]) v = STATUS[v];
  let s = String(v);
  const long = s.length > 300;
  const show = long ? s.slice(0, 300) : s;
  const fmt = t => esc(t).replace(/【/g, '<mark>').replace(/】/g, '</mark>');
  if (!long) return `<td${lab}>${fmt(show)}</td>`;
  return `<td${lab} data-full="${esc(s)}">${fmt(show)}<span class="more" onclick="this.parentNode.innerHTML=this.parentNode.dataset.full.replace(/&/g,'&amp;').replace(/</g,'&lt;')">…展開全文（${s.length} 字）</span></td>`;
}

function table(rows) {
  if (!rows.length) return '<p class="muted">沒有資料。</p>';
  const cols = Object.keys(rows[0]);
  return '<div class="tbl"><table><thead><tr>' + cols.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + cols.map(c => cell(r[c], c)).join('') + '</tr>').join('') + '</tbody></table></div>';
}

async function stats() {
  try {
    const s = await WORKER.worker.getStats();
    if (s) return `<p class="muted">這次只從雲端讀了 ${(s.totalFetchedBytes / 1e6).toFixed(1)} MB（資料庫共 ${(s.totalBytes / 1e6).toFixed(0)} MB）。</p>`;
  } catch (e) { /* 統計只是輔助資訊 */ }
  return '';
}

async function home() {
  const cards = CAT.views.map(v => `<a class="card" href="#${new URLSearchParams({v: v.name})}"><b>${esc(v.title)}</b><span>${esc(v.description)}</span></a>`).join('');
  const forms = CAT.searches.map(s => `<form class="s" data-q="${esc(s.query)}" data-p="${esc(s.param)}"><label>${esc(s.label)}</label>
    <input placeholder="例：${esc(s.example)}" required><button>查</button></form>`).join('');
  $app.innerHTML = `<h1>契約知識庫</h1><p class="sub">政府範本、應記載事項、全國法規、CUAD 真實合約、SALI 分類、Common Paper，全部公開資料。每週自動更新。</p>
    <h2>一眼看完</h2><div class="grid">${cards}</div>
    <h2>找東西</h2>${forms}
    <h2>系統狀態</h2><div id="status" class="loading">讀取中…</div>
    <p><a href="#${new URLSearchParams({q: '建庫紀錄'})}">每次自動建庫的結果</a>　·　<a href="#${new URLSearchParams({q: '依據原文變動'})}">依據原文變動（哪些規則要重看）</a>　·　<a href="#${new URLSearchParams({q: '版本資訊'})}">版本詳細</a></p>
    <p class="muted">工程用：<a href="#tables">全部資料表</a></p>`;
  $app.querySelectorAll('form.s').forEach(f => f.addEventListener('submit', e => {
    e.preventDefault();
    go({q: f.dataset.q, [f.dataset.p]: f.querySelector('input').value.trim()});
  }));
  try {
    const m = Object.fromEntries((await sql('SELECT key, value FROM kb_meta')).map(r => [r.key, r.value]));
    const b = (await sql('SELECT started_at, status, kb_version, error FROM state_build_run ORDER BY id DESC LIMIT 1'))[0] || {};
    document.getElementById('status').classList.remove('loading');
    document.getElementById('status').innerHTML = `目前版本 <b>${esc(m.kb_version)}</b>，建於 ${esc(twTime(m.built_at || ''))}<br>` +
      `最近一次自動建庫：${esc(twTime(b.started_at || ''))}，結果 <b>${esc(STATUS[b.status] || b.status || '')}</b>${b.error ? '（' + esc(String(b.error).slice(0, 200)) + '）' : ''}`;
  } catch (e) {
    document.getElementById('status').textContent = '讀不到版本資訊：' + e.message;
  }
}

async function browse(name, p) {
  const known = CAT.views.find(v => v.name === name) || CAT.tables.find(t => t.name === name);
  if (!known) throw new Error('沒有這張表：' + name);
  const title = known.title || name;
  const desc = known.description ? `<p class="desc">${esc(known.description)}</p>` : '';
  $app.innerHTML = `<h1>${esc(title)}</h1>${desc}<p class="loading">讀取中…</p>`;
  const rows = await sql(`SELECT * FROM ${qid(name)} LIMIT ${PAGE + 1} OFFSET ${p * PAGE}`);
  const more = rows.length > PAGE;
  const nav = `<div class="pager">${p > 0 ? `<button class="ghost" onclick="go({v:'${esc(name)}',p:${p - 1}})">上一頁</button>` : ''}
    <span class="muted">第 ${p + 1} 頁（每頁 ${PAGE} 筆）</span>${more ? `<button class="ghost" onclick="go({v:'${esc(name)}',p:${p + 1}})">下一頁</button>` : ''}</div>`;
  $app.innerHTML = `<h1>${esc(title)}</h1>${desc}${nav}${table(rows.slice(0, PAGE))}${nav}${await stats()}`;
}

async function query(name, hp) {
  const q = CAT.queries.find(x => x.name === name);
  if (!q) throw new Error('沒有這個查詢：' + name);
  const vals = Object.fromEntries(q.params.map(p => [p, hp.get(p) || '']));
  const form = q.params.length ? `<form class="s" id="qf">${q.params.map(p =>
    `<label>${esc(p)}</label><input name="${esc(p)}" value="${esc(vals[p])}" required>`).join('')}<button>查</button></form>` : '';
  const head = `<h1>${esc(name)}</h1><p class="desc">${esc(q.description)}</p>${form}`;
  const bind = () => {
    const f = document.getElementById('qf');
    if (f) f.addEventListener('submit', e => {
      e.preventDefault();
      go(Object.assign({q: name}, Object.fromEntries([...f.querySelectorAll('input')].map(i => [i.name, i.value.trim()]))));
    });
  };
  if (q.params.length && q.params.some(p => !vals[p])) { $app.innerHTML = head; bind(); return; }
  const tooShort = /MATCH/.test(q.sql) && q.params.some(p => [...vals[p]].length < 3 && /[^\x00-\x7f]/.test(vals[p]));
  if (tooShort) { $app.innerHTML = head + '<p class="err">中文關鍵字請輸入三個字以上（全文搜尋以三字為單位比對）。</p>'; bind(); return; }
  $app.innerHTML = head + '<p class="loading">查詢中…（第一次查詢要從雲端讀索引，約幾秒）</p>';
  bind();
  const params = Object.fromEntries(q.params.map(p => [':' + p, /MATCH/.test(q.sql) ? '"' + vals[p].replace(/"/g, '""') + '"' : vals[p]]));
  const rows = await sql(q.sql, params);
  $app.innerHTML = head + `<p class="muted">${rows.length} 筆${rows.length >= 200 ? '（只列前 200 筆）' : ''}</p>` + table(rows) + await stats();
  bind();
}

function tables() {
  $app.innerHTML = '<h1>全部資料表</h1><p class="desc">原始表與檢視，點進去可逐頁瀏覽。</p><div class="grid">' +
    CAT.tables.map(t => `<a class="card" href="#${new URLSearchParams({v: t.name})}"><b>${esc(t.title)}</b><span>${esc(t.name)}</span></a>`).join('') + '</div>';
}

async function route() {
  const hp = hashParams();
  window.scrollTo(0, 0);
  try {
    if (hp.has('v')) await browse(hp.get('v'), Math.max(0, parseInt(hp.get('p') || '0', 10) || 0));
    else if (hp.has('q')) await query(hp.get('q'), hp);
    else if (location.hash === '#tables') tables();
    else await home();
  } catch (e) {
    $app.innerHTML = `<p class="err">出錯了：${esc(e.message || e)}</p><p><a href="#">回首頁</a></p>`;
  }
}

window.go = go;
boot().catch(e => { $app.innerHTML = `<p class="err">連不上資料庫：${esc(e.message || e)}</p>`; });
