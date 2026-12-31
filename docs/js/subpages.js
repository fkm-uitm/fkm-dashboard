'use strict';

// ── SUB-PAGE DEFINITIONS ───────────────────────────────────────────────────
const PUB_SUBPAGES = {
  'corresponding': {
    title: 'Corresponding Author',
    desc:  'Indexed publications (Scopus / WoS) where the FKM staff is the corresponding author.',
    color: '#7c3aed',
    filter: p => !!p._is_corresponding,
    showEmail: true,
  },
  'indexed-jp': {
    title: 'Indexed Journal & Proceeding',
    desc:  'Publications indexed in Scopus, WoS or ERA of type Journal or Proceeding.',
    color: '#0891b2',
    filter: p => p.indexed && (p.type === 'JOURNAL' || p.type === 'PROCEEDING'),
  },
  'co-author': {
    title: 'Indexed Co-Author',
    desc:  'Indexed publications where the staff is neither first nor corresponding author.',
    color: '#2563eb',
    filter: p => p.indexed && !p._is_corresponding && !p._is_first_author,
  },
  'q1q2': {
    title: 'Q1 / Q2 — WoS JCR',
    desc:  'Q1 and Q2 publications by JCR quartile (Web of Science). This is the quartile tracked in Data Pencapaian.',
    color: '#0891b2',
    filter: p => p.wos_quartile === 'Q1' || p.wos_quartile === 'Q2',
  },
  'q1q2-scopus': {
    title: 'Q1 / Q2 — CiteScore',
    desc:  'Q1 and Q2 publications by CiteScore quartile (Scopus/Elsevier).',
    color: '#d97706',
    filter: p => p.quartile === 'Q1' || p.quartile === 'Q2',
  },
  'mycite': {
    title: 'MyCite',
    desc:  'Publications indexed in MyCite (Malaysian Citation Centre).',
    color: '#059669',
    filter: p => (p.index_name || '').toUpperCase() === 'MYCITE',
  },
  'book': {
    title: 'Book & Chapter in Book',
    desc:  'Research books and chapters in research books.',
    color: '#dc2626',
    filter: p => p.type === 'RESEARCH BOOK' || p.type === 'CHAPTER IN RESEARCH BOOK',
  },
  'nonindexed-jp': {
    title: 'Non-Indexed Journal & Proceeding',
    desc:  'Non-indexed publications of type Journal or Proceeding.',
    color: '#64748b',
    filter: p => !p.indexed && (p.type === 'JOURNAL' || p.type === 'PROCEEDING'),
  },
  'other': {
    title: 'Other Publication',
    desc:  'All other publications not covered by the categories above.',
    color: '#94a3b8',
    filter: p => !p.indexed &&
                 p.type !== 'JOURNAL' &&
                 p.type !== 'PROCEEDING' &&
                 p.type !== 'RESEARCH BOOK' &&
                 p.type !== 'CHAPTER IN RESEARCH BOOK',
  },
};

const GRANT_SUBPAGES = {
  'pi': {
    title: 'Principal Investigator',
    desc:  'Grants where the FKM staff is listed as Principal Investigator (PI).',
    color: '#0891b2',
    filter: g => (g.role || '').toUpperCase().includes('PRINCIPAL'),
  },
  'acquisition': {
    title: 'Grant Acquisition',
    desc:  'All grants secured by FKM staff, showing total funding acquired.',
    color: '#059669',
    filter: () => true,
  },
};

// ── CHART MANAGEMENT ───────────────────────────────────────────────────────
let _spCharts = {};
function _destroySpCharts() {
  Object.values(_spCharts).forEach(c => { try { c.destroy(); } catch(e) {} });
  _spCharts = {};
}

// ── PAGINATION STATE ──────────────────────────────────────────────────────
let _spPubPage = 1, _spPubKey = '', _spPubSearch = '', _spPubYF = '', _spPubYT = '';
let _spGrantPage = 1, _spGrantKey = '', _spGrantSearch = '', _spGrantYF = '', _spGrantYT = '';
const SP_PAGE_SIZE = 50;

// ── HELPERS ───────────────────────────────────────────────────────────────
function _spKpi(value, label, sub, color) {
  return `<div class="sp-kpi">
    <div class="sp-kv" style="color:${color}">${value}</div>
    <div class="sp-kk">${label}</div>
    ${sub ? `<div class="sp-ks">${sub}</div>` : ''}
  </div>`;
}

function _spTopTable(rows) {
  if (!rows.length) return '<p style="font-size:13px;color:var(--text3);padding:12px 0">No data.</p>';
  return `<div class="tbl-wrap"><table>
    <thead><tr><th>#</th><th>Staff</th><th style="text-align:right">Count</th></tr></thead>
    <tbody>${rows.map(([slug, cnt], i) => {
      const s = STAFF_BY_SLUG.get(slug);
      return `<tr>
        <td class="muted">${i+1}</td>
        <td><button class="name-btn" data-slug="${esc(slug)}">${esc(s ? s.name : slug)}</button></td>
        <td style="text-align:right;font-variant-numeric:tabular-nums;font-weight:600">${cnt}</td>
      </tr>`;
    }).join('')}</tbody>
  </table></div>`;
}

function _spDeptLabel(dept) {
  return (dept || 'Unknown')
    .replace(/^JABATAN /i, '').replace(/^BAHAGIAN /i, '').replace(/^PUSAT /i, '')
    .replace('KEJURUTERAAN ', 'KJ. ').replace('MANUFACTURING', 'MFG');
}

// ── PUB SUB-PAGE ──────────────────────────────────────────────────────────
function renderPubSubpage(key) {
  const cfg = PUB_SUBPAGES[key];
  if (!cfg) return;

  document.getElementById('pubs-main-content').hidden = true;
  const sp = document.getElementById('pubs-subpage-content');
  sp.hidden = false;

  document.getElementById('pubs-sp-title').textContent = cfg.title;
  document.getElementById('pubs-sp-heading').textContent = cfg.title;
  document.getElementById('pubs-sp-desc').textContent = cfg.desc;

  // Reset to Overview tab
  _activateSpTab('pubs-sp-tabs', 'pubs-sp-overview');

  _spPubKey = key;
  _spPubPage = 1;
  _spPubSearch = '';
  _spPubYF = '';
  _spPubYT = '';

  _renderSpPubOverview(cfg, key);
  document.getElementById('pubs-sp-list').innerHTML = '';
}

function _renderSpPubOverview(cfg, key) {
  _destroySpCharts();
  const el = document.getElementById('pubs-sp-overview');
  if (!el) return;

  const yf = _spPubYF ? +_spPubYF : 0;
  const yt = _spPubYT ? +_spPubYT : 0;
  let pubs = PUBS.filter(cfg.filter);
  if (yf) pubs = pubs.filter(p => p.date && +p.date.slice(0, 4) >= yf);
  if (yt) pubs = pubs.filter(p => p.date && +p.date.slice(0, 4) <= yt);
  const total = pubs.length;
  const uniqueStaff = new Set(pubs.map(p => p.slug)).size;

  const byYear = {};
  const byDept = {};
  const byStaff = {};

  for (const p of pubs) {
    const yr = p.date ? p.date.slice(0, 4) : '?';
    if (yr !== '?') byYear[yr] = (byYear[yr] || 0) + 1;
    const s = STAFF_BY_SLUG.get(p.slug);
    const dept = _spDeptLabel(s ? s.department : '');
    byDept[dept] = (byDept[dept] || 0) + 1;
    byStaff[p.slug] = (byStaff[p.slug] || 0) + 1;
  }

  const years = Object.keys(byYear).sort();
  const depts = Object.entries(byDept).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const topStaff = Object.entries(byStaff).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const color = cfg.color;

  // For pages with no data (e.g. Q1/Q2), show a dedicated empty-state card
  if (cfg.empty && total === 0) {
    el.innerHTML = `
      <div class="sp-empty-state">
        <div class="sp-empty-icon">📊</div>
        <h3 class="sp-empty-title">${esc(cfg.title)} — Data Not Available</h3>
        <p class="sp-empty-body">${esc(cfg.empty)}</p>
        <div class="sp-empty-hint">
          <strong>What is Q1/Q2?</strong> Journal quartile rankings (Q1 = top 25%, Q2 = top 50%)
          are assigned by Scimago Journal Rankings (SJR) and Clarivate Journal Citation Reports (JCR).
          They are not currently published in the UiTM Expert Portal data feed.
        </div>
        <a href="https://www.scimagojr.com/" target="_blank" rel="noopener" class="sp-empty-link">Browse Scimago rankings ↗</a>
      </div>`;
    return;
  }

  const allPubYears = [...new Set(PUBS.filter(cfg.filter).map(p => p.date ? p.date.slice(0,4) : null).filter(Boolean))].sort((a,b)=>a-b);
  const pubYrOpts = sel => allPubYears.map(y => `<option value="${y}"${y===sel?' selected':''}>${y}</option>`).join('');

  el.innerHTML = `
    <div class="toolbar" style="margin-bottom:12px">
      <div class="year-range">
        <select class="filter-select" id="sp-ov-pub-yf" aria-label="From year"><option value="">All years</option>${pubYrOpts(_spPubYF)}</select>
        <span class="year-sep">to</span>
        <select class="filter-select" id="sp-ov-pub-yt" aria-label="To year"><option value="">All years</option>${pubYrOpts(_spPubYT)}</select>
      </div>
      ${(yf||yt) ? `<button class="pov-reset-btn" id="sp-ov-pub-reset">Clear</button>` : ''}
    </div>
    <div class="sp-kpi-row">
      ${_spKpi(num(total), cfg.title, (yf||yt) ? `${yf||'…'} – ${yt||'…'}` : 'all time', color)}
      ${_spKpi(num(uniqueStaff), 'Staff involved', 'unique FKM staff', '#059669')}
      ${_spKpi(years.length ? years[0] + ' – ' + years[years.length-1] : '—', 'Year range', 'in filtered set', '#d97706')}
    </div>
    ${cfg.empty ? `<div style="margin:0 0 20px;padding:16px 20px;background:var(--surface2);border:1px solid var(--border);border-radius:8px;color:var(--text2);font-size:13px">${esc(cfg.empty)}</div>` : ''}
    ${total > 0 ? `
    <div class="chart-grid two" style="margin-top:0">
      <div class="chart-card">
        <div class="chart-card-header"><h3>By Year</h3><p>Trend over time</p></div>
        <div class="chart-wrap tall"><canvas id="sp-chart-year"></canvas></div>
      </div>
      <div class="chart-card">
        <div class="chart-card-header"><h3>By Department</h3><p>Top departments by count</p></div>
        <div class="chart-wrap tall"><canvas id="sp-chart-dept"></canvas></div>
      </div>
    </div>
    <div class="chart-card" style="margin-top:16px">
      <div class="chart-card-header"><h3>Top 10 Staff</h3><p>Ranked by count in this category</p></div>
      <div style="padding:0 20px 16px">${_spTopTable(topStaff)}</div>
    </div>
    ` : `<p style="color:var(--text3);font-size:13px;padding:8px 0">No publications in this category.</p>`}
  `;

  if (total === 0) return;

  const chartDefaults = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, datalabels: { display: false } },
    scales: { x: { grid: { display: false } }, y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,.06)' } } },
  };

  const yCtx = document.getElementById('sp-chart-year')?.getContext('2d');
  if (yCtx) {
    const grad = yCtx.createLinearGradient(0, 0, 0, 220);
    grad.addColorStop(0, color + '55');
    grad.addColorStop(1, color + '08');
    _spCharts.year = new Chart(yCtx, {
      type: 'line',
      data: {
        labels: years,
        datasets: [{ label: cfg.title, data: years.map(y => byYear[y] || 0), fill: true, backgroundColor: grad, borderColor: color, borderWidth: 2, pointBackgroundColor: color, pointRadius: 4, pointHoverRadius: 6, tension: 0.35 }],
      },
      options: { ...chartDefaults, plugins: { ...chartDefaults.plugins, datalabels: { anchor: 'end', align: 'top', color: cssVar('--text2'), font: { size: 10, weight: '600' }, formatter: v => v > 0 ? v : '' } } },
    });
  }

  const dCtx = document.getElementById('sp-chart-dept')?.getContext('2d');
  if (dCtx) {
    _spCharts.dept = new Chart(dCtx, {
      type: 'bar',
      data: {
        labels: depts.map(d => d[0]),
        datasets: [{ label: 'Count', data: depts.map(d => d[1]), backgroundColor: '#059669aa', borderColor: '#059669', borderWidth: 1, borderRadius: 3 }],
      },
      options: { ...chartDefaults, indexAxis: 'y', scales: { x: { beginAtZero: true, grid: { color: 'rgba(0,0,0,.06)' } }, y: { grid: { display: false } } } },
    });
  }

  document.getElementById('sp-ov-pub-yf')?.addEventListener('change', e => { _spPubYF = e.target.value; _spPubPage = 1; _renderSpPubOverview(cfg, key); });
  document.getElementById('sp-ov-pub-yt')?.addEventListener('change', e => { _spPubYT = e.target.value; _spPubPage = 1; _renderSpPubOverview(cfg, key); });
  document.getElementById('sp-ov-pub-reset')?.addEventListener('click', () => { _spPubYF = ''; _spPubYT = ''; _spPubPage = 1; _renderSpPubOverview(cfg, key); });
}

function _renderSpPubList(key) {
  const cfg = PUB_SUBPAGES[key];
  if (!cfg) return;
  const el = document.getElementById('pubs-sp-list');
  if (!el) return;

  let rows = PUBS.filter(cfg.filter);

  // apply local filters
  const q = _spPubSearch.toLowerCase();
  const yf = _spPubYF ? +_spPubYF : 0;
  const yt = _spPubYT ? +_spPubYT : 0;
  if (q) rows = rows.filter(p => (p.title || '').toLowerCase().includes(q) || (p.name || '').toLowerCase().includes(q));
  if (yf) rows = rows.filter(p => p.date && +p.date.slice(0, 4) >= yf);
  if (yt) rows = rows.filter(p => p.date && +p.date.slice(0, 4) <= yt);

  const total = rows.length;
  const totalPages = Math.max(1, Math.ceil(total / SP_PAGE_SIZE));
  if (_spPubPage > totalPages) _spPubPage = totalPages;
  const page = rows.slice((_spPubPage - 1) * SP_PAGE_SIZE, _spPubPage * SP_PAGE_SIZE);

  // year options
  const allYears = [...new Set(PUBS.filter(cfg.filter).map(p => p.date ? p.date.slice(0,4) : null).filter(Boolean))].sort((a,b) => b-a);
  const yrOpts = y => allYears.map(yr => `<option value="${yr}"${yr===y?' selected':''}>${yr}</option>`).join('');

  el.innerHTML = `
    <div class="tbl-card">
      <div class="toolbar">
        <div class="search-wrap">
          <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M9 3.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11ZM2 9a7 7 0 1 1 12.452 4.391l3.328 3.329a.75.75 0 1 1-1.06 1.06l-3.329-3.328A7 7 0 0 1 2 9Z" clip-rule="evenodd"/></svg>
          <input type="search" id="sp-pub-search" placeholder="Search title or staff…" value="${esc(_spPubSearch)}" aria-label="Search">
        </div>
        <div class="year-range">
          <select class="filter-select" id="sp-pub-yf" aria-label="From year"><option value="">All years</option>${yrOpts(_spPubYF)}</select>
          <span class="year-sep">to</span>
          <select class="filter-select" id="sp-pub-yt" aria-label="To year"><option value="">All years</option>${yrOpts(_spPubYT)}</select>
        </div>
        <span class="count-badge">${num(total)} publications</span>
      </div>
      <div class="tbl-wrap"><table>
        <thead><tr>
          <th style="width:40px">#</th>
          <th>Staff</th>
          <th>Title</th>
          <th>Index / Source</th>
          ${cfg.showEmail ? '<th>Corr. Email</th>' : ''}
          <th>Type</th>
          <th>Date</th>
        </tr></thead>
        <tbody>${page.length ? page.map((p, i) => `<tr>
          <td class="muted">${(_spPubPage-1)*SP_PAGE_SIZE+i+1}</td>
          <td style="white-space:nowrap;font-size:12px"><button class="name-btn" data-slug="${esc(p.slug)}">${esc(p.name||p.slug)}</button></td>
          <td class="clip wide"><button class="title-btn" data-pubidx="${PUBS.indexOf(p)}" title="${esc(p.title)}">${esc(p.title||'(no title)')}</button></td>
          <td style="font-size:11px;color:var(--text2)">${esc(p.index_name||p.ref||'—')}</td>
          ${cfg.showEmail ? `<td style="font-size:11px;color:var(--text2)">${esc(p._corr_email||'—')}</td>` : ''}
          <td style="font-size:11px">${esc(nice(p.type))}</td>
          <td style="white-space:nowrap">${esc(p.date||'')}</td>
        </tr>`).join('') : `<tr><td colspan="${cfg.showEmail ? 7 : 6}" class="empty">No publications match.</td></tr>`}</tbody>
      </table></div>
      <div class="pagination" id="sp-pub-pagination">${paginHTML(totalPages, _spPubPage, 'sp-pub')}</div>
    </div>
  `;

  // Filter events (delegated — re-attach each render)
  document.getElementById('sp-pub-search')?.addEventListener('input', e => {
    _spPubSearch = e.target.value.trim();
    _spPubPage = 1;
    _renderSpPubList(_spPubKey);
  });
  document.getElementById('sp-pub-yf')?.addEventListener('change', e => {
    _spPubYF = e.target.value;
    _spPubPage = 1;
    _renderSpPubList(_spPubKey);
  });
  document.getElementById('sp-pub-yt')?.addEventListener('change', e => {
    _spPubYT = e.target.value;
    _spPubPage = 1;
    _renderSpPubList(_spPubKey);
  });
}

// ── GRANT SUB-PAGE ────────────────────────────────────────────────────────
function renderGrantSubpage(key) {
  const cfg = GRANT_SUBPAGES[key];
  if (!cfg) return;

  document.getElementById('grants-main-content').hidden = true;
  const sp = document.getElementById('grants-subpage-content');
  sp.hidden = false;

  document.getElementById('grants-sp-title').textContent = cfg.title;
  document.getElementById('grants-sp-heading').textContent = cfg.title;
  document.getElementById('grants-sp-desc').textContent = cfg.desc;

  _activateSpTab('grants-sp-tabs', 'grants-sp-overview');

  _spGrantKey = key;
  _spGrantPage = 1;
  _spGrantSearch = '';
  _spGrantYF = '';
  _spGrantYT = '';

  _renderSpGrantOverview(cfg, key);
  document.getElementById('grants-sp-list').innerHTML = '';
}

function _renderSpGrantOverview(cfg, key) {
  _destroySpCharts();
  const el = document.getElementById('grants-sp-overview');
  if (!el) return;

  const gyf = _spGrantYF ? +_spGrantYF : 0;
  const gyt = _spGrantYT ? +_spGrantYT : 0;
  let grants = GRANTS.filter(cfg.filter);
  if (gyf) grants = grants.filter(g => g.year_start && +g.year_start >= gyf);
  if (gyt) grants = grants.filter(g => g.year_start && +g.year_start <= gyt);
  const total = grants.length;
  const uniqueStaff = new Set(grants.map(g => g.slug).filter(Boolean)).size;
  const totalRm = grants.reduce((s, g) => s + (g.cost ? +g.cost : 0), 0);
  const active = grants.filter(g => (g.status || '').toUpperCase() === 'ACTIVE').length;

  const byYear = {}, byScheme = {}, byStaff = {}, schemeCost = {};
  for (const g of grants) {
    const yr = String(g.year_start || '');
    if (yr) byYear[yr] = (byYear[yr] || 0) + 1;
    const sch = (g.grant_name || 'Unknown').trim();
    byScheme[sch] = (byScheme[sch] || 0) + 1;
    schemeCost[sch] = (schemeCost[sch] || 0) + (g.cost ? +g.cost : 0);
    if (g.slug) byStaff[g.slug] = (byStaff[g.slug] || 0) + 1;
  }

  const years = Object.keys(byYear).sort();
  const schemes = Object.entries(byScheme).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const topStaff = Object.entries(byStaff).sort((a, b) => b[1] - a[1]).slice(0, 10);
  const color = cfg.color;

  const allGrantYears = [...new Set(GRANTS.filter(cfg.filter).map(g => g.year_start ? String(g.year_start) : null).filter(Boolean))].sort((a,b)=>a-b);
  const grantYrOpts = sel => allGrantYears.map(y => `<option value="${y}"${y===sel?' selected':''}>${y}</option>`).join('');

  el.innerHTML = `
    <div class="toolbar" style="margin-bottom:12px">
      <div class="year-range">
        <select class="filter-select" id="sp-ov-grant-yf" aria-label="From year"><option value="">All years</option>${grantYrOpts(_spGrantYF)}</select>
        <span class="year-sep">to</span>
        <select class="filter-select" id="sp-ov-grant-yt" aria-label="To year"><option value="">All years</option>${grantYrOpts(_spGrantYT)}</select>
      </div>
      ${(gyf||gyt) ? `<button class="pov-reset-btn" id="sp-ov-grant-reset">Clear</button>` : ''}
    </div>
    <div class="sp-kpi-row">
      ${_spKpi(num(total), cfg.title, (gyf||gyt) ? `${gyf||'…'} – ${gyt||'…'}` : 'all grants', color)}
      ${_spKpi(num(active), 'Active', `of ${num(total)} total`, '#16a34a')}
      ${_spKpi(num(uniqueStaff), 'Staff', 'unique staff involved', '#7c3aed')}
      ${_spKpi('RM ' + totalRm.toLocaleString('en-MY', {maximumFractionDigits:0}), 'Total Acquisition', 'self-reported', '#d97706')}
    </div>
    ${total > 0 ? `
    <div class="chart-grid two" style="margin-top:0">
      <div class="chart-card">
        <div class="chart-card-header"><h3>By Year</h3><p>Trend over time</p></div>
        <div class="chart-wrap tall"><canvas id="sp-gchart-year"></canvas></div>
      </div>
      <div class="chart-card">
        <div class="chart-card-header"><h3>By Grant Scheme</h3><p>Top schemes by count</p></div>
        <div class="chart-wrap tall"><canvas id="sp-gchart-scheme"></canvas></div>
      </div>
    </div>
    <div class="chart-card" style="margin-top:16px">
      <div class="chart-card-header"><h3>Top 10 Staff</h3><p>Ranked by number of grants</p></div>
      <div style="padding:0 20px 16px">${_spTopTable(topStaff)}</div>
    </div>
    ` : `<p style="color:var(--text3);font-size:13px;padding:8px 0">No grants in this category.</p>`}
  `;

  if (total === 0) return;

  const chartDefaults = {
    responsive: true, maintainAspectRatio: false,
    plugins: { legend: { display: false }, datalabels: { display: false } },
    scales: { x: { grid: { display: false } }, y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,.06)' } } },
  };

  const yCtx = document.getElementById('sp-gchart-year')?.getContext('2d');
  if (yCtx) {
    const grad = yCtx.createLinearGradient(0, 0, 0, 220);
    grad.addColorStop(0, color + '55');
    grad.addColorStop(1, color + '08');
    _spCharts.gyear = new Chart(yCtx, {
      type: 'line',
      data: {
        labels: years,
        datasets: [{ label: cfg.title, data: years.map(y => byYear[y] || 0), fill: true, backgroundColor: grad, borderColor: color, borderWidth: 2, pointBackgroundColor: color, pointRadius: 4, pointHoverRadius: 6, tension: 0.35 }],
      },
      options: { ...chartDefaults, plugins: { ...chartDefaults.plugins, datalabels: { anchor: 'end', align: 'top', color: cssVar('--text2'), font: { size: 10, weight: '600' }, formatter: v => v > 0 ? v : '' } } },
    });
  }

  const sCtx = document.getElementById('sp-gchart-scheme')?.getContext('2d');
  if (sCtx) {
    // Bubble: x=count, y=avg grant value (RM), size=total RM (capped for readability)
    const maxRM = Math.max(1, ...schemes.map(([s]) => schemeCost[s] || 0));
    const bubbleData = schemes.map(([s, cnt]) => {
      const rm = schemeCost[s] || 0;
      return { x: cnt, y: Math.round(rm / cnt), r: Math.max(5, Math.round((rm / maxRM) * 28)), label: s, totalRm: rm };
    });
    _spCharts.gscheme = new Chart(sCtx, {
      type: 'bubble',
      data: {
        datasets: [{
          data: bubbleData,
          backgroundColor: '#7c3aed55',
          borderColor: '#7c3aed',
          borderWidth: 1.5,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          datalabels: { display: false },
          tooltip: {
            callbacks: {
              label: c => {
                const d = c.raw;
                const rm = d.totalRm > 0 ? ` · RM ${d.totalRm.toLocaleString('en-MY', {maximumFractionDigits:0})}` : '';
                return [`${d.label}`, `${d.x} grants${rm}`, `Avg: RM ${d.y.toLocaleString('en-MY', {maximumFractionDigits:0})}`];
              },
            },
          },
        },
        scales: {
          x: { title: { display: true, text: 'Number of Grants', color: cssVar('--text2'), font: { size: 11 } }, beginAtZero: true, ticks: { precision: 0 }, grid: { color: 'rgba(0,0,0,.05)' } },
          y: { title: { display: true, text: 'Avg Grant Value (RM)', color: cssVar('--text2'), font: { size: 11 } }, beginAtZero: true, grid: { color: 'rgba(0,0,0,.05)' } },
        },
      },
    });
  }

  document.getElementById('sp-ov-grant-yf')?.addEventListener('change', e => { _spGrantYF = e.target.value; _spGrantPage = 1; _renderSpGrantOverview(cfg, key); });
  document.getElementById('sp-ov-grant-yt')?.addEventListener('change', e => { _spGrantYT = e.target.value; _spGrantPage = 1; _renderSpGrantOverview(cfg, key); });
  document.getElementById('sp-ov-grant-reset')?.addEventListener('click', () => { _spGrantYF = ''; _spGrantYT = ''; _spGrantPage = 1; _renderSpGrantOverview(cfg, key); });
}

function _renderSpGrantList(key) {
  const cfg = GRANT_SUBPAGES[key];
  if (!cfg) return;
  const el = document.getElementById('grants-sp-list');
  if (!el) return;

  let rows = GRANTS.filter(cfg.filter);

  const q = _spGrantSearch.toLowerCase();
  const yf = _spGrantYF ? +_spGrantYF : 0;
  const yt = _spGrantYT ? +_spGrantYT : 0;
  if (q) rows = rows.filter(g => ((g.title||'')+(g.name||'')+(g.grant_name||'')).toLowerCase().includes(q));
  if (yf) rows = rows.filter(g => g.year_start && +g.year_start >= yf);
  if (yt) rows = rows.filter(g => g.year_start && +g.year_start <= yt);

  const total = rows.length;
  const totalRm = rows.reduce((s, g) => s + (g.cost ? +g.cost : 0), 0);
  const totalPages = Math.max(1, Math.ceil(total / SP_PAGE_SIZE));
  if (_spGrantPage > totalPages) _spGrantPage = totalPages;
  const page = rows.slice((_spGrantPage - 1) * SP_PAGE_SIZE, _spGrantPage * SP_PAGE_SIZE);

  const allYears = [...new Set(GRANTS.filter(cfg.filter).map(g => g.year_start ? String(g.year_start) : null).filter(Boolean))].sort((a,b) => b-a);
  const yrOpts = y => allYears.map(yr => `<option value="${yr}"${yr===y?' selected':''}>${yr}</option>`).join('');

  el.innerHTML = `
    <div class="tbl-card">
      <div class="toolbar">
        <div class="search-wrap">
          <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M9 3.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11ZM2 9a7 7 0 1 1 12.452 4.391l3.328 3.329a.75.75 0 1 1-1.06 1.06l-3.329-3.328A7 7 0 0 1 2 9Z" clip-rule="evenodd"/></svg>
          <input type="search" id="sp-grant-search" placeholder="Search grant title or staff…" value="${esc(_spGrantSearch)}" aria-label="Search">
        </div>
        <div class="year-range">
          <select class="filter-select" id="sp-grant-yf" aria-label="From year"><option value="">All years</option>${yrOpts(_spGrantYF)}</select>
          <span class="year-sep">to</span>
          <select class="filter-select" id="sp-grant-yt" aria-label="To year"><option value="">All years</option>${yrOpts(_spGrantYT)}</select>
        </div>
        <span class="count-badge">${num(total)} grants · RM ${totalRm.toLocaleString('en-MY', {maximumFractionDigits:0})}</span>
      </div>
      <div class="tbl-wrap"><table>
        <thead><tr>
          <th style="width:40px">#</th>
          <th>Staff</th>
          <th>Grant Title</th>
          <th>Level</th>
          <th>Grant Scheme</th>
          <th>Role</th>
          <th>Year</th>
          <th class="r">Cost (RM)</th>
          <th>Status</th>
        </tr></thead>
        <tbody>${page.length ? page.map((g, i) => {
          const active = (g.status||'').toUpperCase() === 'ACTIVE';
          return `<tr>
            <td class="muted">${(_spGrantPage-1)*SP_PAGE_SIZE+i+1}</td>
            <td style="white-space:nowrap;font-size:12px"><button class="name-btn" data-slug="${esc(g.slug)}">${esc(g.name||g.slug)}</button></td>
            <td class="clip wide"><button class="title-btn" data-grantidx="${GRANTS.indexOf(g)}" title="${esc(g.title)}">${esc(g.title||'(no title)')}</button></td>
            <td style="font-size:11px">${esc(g.level||'—')}</td>
            <td style="font-size:11px;color:var(--text2)">${esc(g.grant_name||'—')}</td>
            <td style="font-size:11px">${esc(g.role||'—')}</td>
            <td>${esc(String(g.year_start||'—'))}</td>
            <td class="r" style="font-variant-numeric:tabular-nums">${g.cost ? (+g.cost).toLocaleString('en-MY', {maximumFractionDigits:0}) : '—'}</td>
            <td><span class="badge ${active ? 'badge-active' : 'badge-done'}">${active ? 'Active' : 'Completed'}</span></td>
          </tr>`;
        }).join('') : `<tr><td colspan="9" class="empty">No grants match.</td></tr>`}</tbody>
      </table></div>
      <div class="pagination" id="sp-grant-pagination">${paginHTML(totalPages, _spGrantPage, 'sp-grant')}</div>
    </div>
  `;

  document.getElementById('sp-grant-search')?.addEventListener('input', e => {
    _spGrantSearch = e.target.value.trim();
    _spGrantPage = 1;
    _renderSpGrantList(_spGrantKey);
  });
  document.getElementById('sp-grant-yf')?.addEventListener('change', e => {
    _spGrantYF = e.target.value;
    _spGrantPage = 1;
    _renderSpGrantList(_spGrantKey);
  });
  document.getElementById('sp-grant-yt')?.addEventListener('change', e => {
    _spGrantYT = e.target.value;
    _spGrantPage = 1;
    _renderSpGrantList(_spGrantKey);
  });
}

// ── SP TAB ACTIVATION ────────────────────────────────────────────────────
function _activateSpTab(tabsId, panelId) {
  const tabs = document.getElementById(tabsId);
  if (!tabs) return;
  tabs.querySelectorAll('.sub-tab').forEach(btn => {
    const on = btn.dataset.sptab === panelId;
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  // show/hide panels
  const prefix = panelId.replace(/-overview$|-list$/, '');
  ['overview', 'list'].forEach(suf => {
    const panel = document.getElementById(`${prefix}-${suf}`);
    if (panel) panel.hidden = `${prefix}-${suf}` !== panelId;
  });
}

// ── SP TAB CLICK DELEGATION (called from app.js global click handler) ──
function handleSpTabClick(e) {
  const btn = e.target.closest('[data-sptab]');
  if (!btn) return false;
  const panelId = btn.dataset.sptab;
  const tabsEl = btn.closest('[role="tablist"]');
  if (!tabsEl) return false;
  _activateSpTab(tabsEl.id, panelId);

  // lazy render list panels
  if (panelId === 'pubs-sp-list')   _renderSpPubList(_spPubKey);
  if (panelId === 'grants-sp-list') _renderSpGrantList(_spGrantKey);
  return true;
}

// ── SP PAGINATION (called from app.js global click handler) ──────────────
function handleSpPagination(key, page) {
  if (key === 'sp-pub')   { _spPubPage = page;   _renderSpPubList(_spPubKey); }
  if (key === 'sp-grant') { _spGrantPage = page; _renderSpGrantList(_spGrantKey); }
}
