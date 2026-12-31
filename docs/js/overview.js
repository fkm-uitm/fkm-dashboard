'use strict';

// ── OVERVIEW ───────────────────────────────────────────────────────────────
function renderOverview(s) {
  SUMMARY = s;
  if (PUBS.length) buildOvRangeSelects();
  renderOvPeriodNote();

  const hVals   = STAFF.map(x => x.h_scopus).filter(v => v != null && v > 0);
  const hMax    = hVals.length ? Math.max(...hVals) : 0;
  const hMedian = hVals.length ? [...hVals].sort((a,b)=>a-b)[Math.floor(hVals.length/2)] : 0;

  const { filteredPubs, filteredGrants, filteredSv, svFromY, svToY, svCurY } = getOvFilteredData();
  const uniqueRefs    = p => p.ref || p.title;
  const SWE_IDX = new Set(['SCOPUS', 'WEB OF SCIENCE', 'ERA']);
  const uniqIndexed   = new Set(filteredPubs.filter(p =>  p.indexed).map(uniqueRefs));
  const uniqSWE       = new Set(filteredPubs.filter(p =>  p.indexed && SWE_IDX.has(p.index_name)).map(uniqueRefs));
  const uniqOther     = new Set(filteredPubs.filter(p => !p.indexed).map(uniqueRefs));
  const indexedCount  = uniqIndexed.size;
  const sweCount      = uniqSWE.size;
  const otherCount    = uniqOther.size;
  // Corr/first author: unique papers where this staff is corr/first
  const uniqCorrKeys  = new Set(filteredPubs.filter(p => p._is_corresponding).map(uniqueRefs));
  const uniqFirstKeys = new Set(filteredPubs.filter(p => p._is_first_author).map(uniqueRefs));
  const corrCount     = uniqCorrKeys.size;
  const firstCount    = uniqFirstKeys.size;
  // Active/portfolio counts use ALL grants (active = currently running, regardless of start year)
  const activeGrants      = GRANTS.filter(g => g.status && g.status.toUpperCase() === 'ACTIVE').length;
  const completedGrants   = GRANTS.filter(g => g.status && g.status.toUpperCase() !== 'ACTIVE').length;
  const activeAcquisition = GRANTS.filter(g => g.status && g.status.toUpperCase() === 'ACTIVE')
                              .reduce((sum, g) => sum + (g.cost ? +g.cost : 0), 0);
  const totalAcquisition  = GRANTS.reduce((sum, g) => sum + (g.cost ? +g.cost : 0), 0);
  // "New this year" uses the date-filtered grants (started within selected period)
  const newThisYearGrants = filteredGrants.filter(g => g.year_start && +g.year_start === new Date().getFullYear()).length;
  const newThisYearRM     = filteredGrants.filter(g => g.year_start && +g.year_start === new Date().getFullYear())
                              .reduce((sum, g) => sum + (g.cost ? +g.cost : 0), 0);

  // ── Citation & quartile counts (dedup by ref/title) ───────────────
  const uniqPubMap = new Map();
  for (const p of filteredPubs) {
    const key = p.ref || p.title;
    if (!uniqPubMap.has(key)) uniqPubMap.set(key, p);
  }
  const uniqPubs = [...uniqPubMap.values()];
  const totalCitations = uniqPubs.reduce((s, p) => s + (p.citedby_count || p.wos_cited || 0), 0);
  const q1q2WosCount    = uniqPubs.filter(p => p.wos_quartile === 'Q1' || p.wos_quartile === 'Q2').length;
  const q1q2ScopusCount = uniqPubs.filter(p => p.quartile    === 'Q1' || p.quartile    === 'Q2').length;

  // ── Sparkline & trend data (last 8 years, all pubs — not date-filtered) ──
  const curYear = new Date().getFullYear();
  const sparkYears = Array.from({ length: 8 }, (_, i) => curYear - 7 + i);

  const _sweByYr  = new Map(), _othByYr = new Map(), _corrByYr = new Map(),
        _frstByYr = new Map(), _grByYr  = new Map();
  for (const p of PUBS) {
    const yr = p.date ? +p.date.slice(0, 4) : null;
    if (!yr || !sparkYears.includes(yr)) continue;
    if (p.indexed && SWE_IDX.has(p.index_name)) _sweByYr.set(yr, (_sweByYr.get(yr)||0)+1);
    if (!p.indexed) _othByYr.set(yr, (_othByYr.get(yr)||0)+1);
    if (p._is_corresponding) _corrByYr.set(yr, (_corrByYr.get(yr)||0)+1);
    if (p._is_first_author)  _frstByYr.set(yr, (_frstByYr.get(yr)||0)+1);
  }
  for (const g of GRANTS) {
    const yr = g.year_start ? +g.year_start : null;
    if (!yr || !sparkYears.includes(yr)) continue;
    _grByYr.set(yr, (_grByYr.get(yr)||0)+1);
  }
  const _spark = m => sparkYears.map(y => m.get(y) || 0);
  const _trend = (vals) => {
    const prev = vals[vals.length - 2], curr = vals[vals.length - 1];
    if (!prev) return null;
    const pct = ((curr - prev) / prev) * 100;
    return { pct, dir: pct >= 0 ? 'up' : 'down' };
  };

  // Citation sparkline (pub-level dedup by ref/title across PUBS)
  const _citByYr2 = new Map();
  for (const p of PUBS) {
    const yr = p.date ? +p.date.slice(0, 4) : null;
    if (!yr || !sparkYears.includes(yr)) continue;
    const key = p.ref || p.title;
    if (!_citByYr2.has(key)) _citByYr2.set(key, { yr, cit: p.citedby_count || p.wos_cited || 0 });
  }
  const _citYrMap = new Map();
  for (const { yr, cit } of _citByYr2.values()) _citYrMap.set(yr, (_citYrMap.get(yr) || 0) + cit);
  const sparkCit = sparkYears.map(y => _citYrMap.get(y) || 0);

  const sparkSwe  = _spark(_sweByYr);
  const sparkOth  = _spark(_othByYr);
  const sparkCorr = _spark(_corrByYr);
  const sparkFrst = _spark(_frstByYr);
  const sparkGr   = _spark(_grByYr);
  const sparkTot  = sparkYears.map((y, i) => (sparkSwe[i]||0) + (sparkOth[i]||0));

  document.getElementById('kpi-row1').innerHTML = [
    kpi('Avg H-Index (Scopus)',  s.h_scopus_avg ?? '--', `Max: ${hMax}, Median: ${hMedian}`, '#7c3aed', 'chart'),
    kpi('Indexed publications',  num(sweCount),  `Scopus/WoS/ERA · ${num(indexedCount)} incl. MyCite`, '#0891b2', 'doc',  sparkSwe,  _trend(sparkSwe)),
    kpi('Other publications',    num(otherCount),'Non-indexed / proceedings',  '#059669', 'docs', sparkOth,  _trend(sparkOth)),
    kpi('Total publications',    num(indexedCount+otherCount),'All publication types (unique)', '#d97706', 'sum', sparkTot, _trend(sparkTot)),
    kpi('Total citations',       num(totalCitations), 'Scopus + WoS (unique papers)', '#1d6ef5', 'star', sparkCit, _trend(sparkCit)),
    kpi('Q1/Q2 — WoS JCR',       num(q1q2WosCount),    'JCR quartile · Data Pencapaian metric', '#0891b2', 'chart', null, null),
    kpi('Q1/Q2 — CiteScore',     num(q1q2ScopusCount), 'CiteScore quartile (Scopus)',            '#d97706', 'chart', null, null),
  ].join('');

  const activeAcqLabel = activeAcquisition > 0 ? 'RM ' + activeAcquisition.toLocaleString('en-MY') : '--';
  const totalAcqLabel  = totalAcquisition  > 0 ? 'RM ' + totalAcquisition.toLocaleString('en-MY')  : '--';
  const newYrLabel     = newThisYearRM     > 0 ? 'RM ' + newThisYearRM.toLocaleString('en-MY')     : '--';

  // Supervision: graduated in period, enrolled in period, currently ongoing
  const _gradY  = sv => { const m = (sv.graduated_sem||'').match(/(\d{4})/); return m ? +m[1] : null; };
  const _intakeY = sv => { const m = (sv.intake||'').match(/(\d{4})/); return m ? +m[1] : null; };
  const inPeriod = yr => svFromY ? (yr && yr >= svFromY && yr <= svToY) : true;

  const phdGraduated = SUPERVISION.filter(sv => sv.category === 'phd_graduated'    && inPeriod(_gradY(sv))).length;
  const mgGraduated  = SUPERVISION.filter(sv => sv.category === 'master_graduated' && inPeriod(_gradY(sv))).length;
  const phdEnrolled  = SUPERVISION.filter(sv => sv.category.includes('phd')    && inPeriod(_intakeY(sv))).length;
  const mgEnrolled   = SUPERVISION.filter(sv => sv.category.includes('master') && inPeriod(_intakeY(sv))).length;
  const phdOngoing   = SUPERVISION.filter(sv => sv.category === 'phd_ongoing').length;
  const mgOngoing    = SUPERVISION.filter(sv => sv.category === 'master_ongoing').length;

  const svPeriodLabel = svFromY ? (svFromY === svToY ? String(svFromY) : `${svFromY}–${svToY}`) : 'all time';

  document.getElementById('kpi-row2').innerHTML = [
    kpi('New grants ' + new Date().getFullYear(), num(newThisYearGrants), `${newYrLabel} · newly started this year`,                        '#16a34a', 'beaker', sparkGr, _trend(sparkGr)),
    kpi('Active grants',       num(activeGrants),   `✓ Active · ${num(completedGrants)} completed · ${num(GRANTS.length)} total`, '#059669', 'check',  sparkGr, null),
    kpi('Active portfolio RM', activeAcqLabel,      `Active grants only · Total acquired: ${totalAcqLabel}`,                              '#0891b2', 'handshake'),
    kpi('PhD supervision',     num(phdOngoing),     `Ongoing · ${num(phdGraduated)} graduated · ${num(phdEnrolled)} enrolled (${svPeriodLabel})`,   '#7c3aed', 'cap'),
    kpi('Master supervision',  num(mgOngoing),      `Ongoing · ${num(mgGraduated)} graduated · ${num(mgEnrolled)} enrolled (${svPeriodLabel})`,    '#2563eb', 'cap'),
  ].join('');

  drawCharts();
}

// ── CHARTS ─────────────────────────────────────────────────────────────────
const HINDEX_BINS = [
  { label: '0 / N/A', min: null, max: 0 },
  { label: '1 to 5',  min: 1,    max: 5 },
  { label: '6 to 10', min: 6,    max: 10 },
  { label: '11 to 15',min: 11,   max: 15 },
  { label: '16 to 20',min: 16,   max: 20 },
  { label: '21+',     min: 21,   max: Infinity },
];
const GRANT_SEGMENTS = ['Intl Active','Intl Completed','Natl Active','Natl Completed'];
const GRANT_KEYS     = ['intl_active','intl_completed','natl_active','natl_completed'];

function getActiveHIndexBin() {
  if (!xf.staff_hindex) return -1;
  return HINDEX_BINS.findIndex(b => b.label === xf.staff_hindex.label);
}

function drawCharts() {
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size   = 12;
  Chart.defaults.color       = cssVar('--axis');
  Chart.defaults.borderColor = cssVar('--grid');

  // H-index distribution
  const activeBin = getActiveHIndexBin();
  const bins = HINDEX_BINS.map((b,i) => {
    if (b.min === null) return STAFF.filter(s => !s.h_scopus || s.h_scopus === 0).length;
    return STAFF.filter(s => s.h_scopus >= b.min && s.h_scopus <= b.max).length;
  });
  const hColors = bins.map((_,i) => i === activeBin ? '#1d4ed8' : '#93c5fd');
  barChart('chart-hindex', HINDEX_BINS.map(b=>b.label), bins, hColors, true, (idx) => {
    const b = HINDEX_BINS[idx];
    xf.staff_hindex = (xf.staff_hindex && xf.staff_hindex.label === b.label) ? null : { label: b.label, min: b.min, max: b.max };
    pageState.staff = 1;
    renderStaffTable();
    updateXfBadge('staff-xf-badge', xf.staff_hindex ? `H-Index: ${b.label}` : null, () => {
      xf.staff_hindex = null; pageState.staff=1; renderStaffTable(); drawCharts();
    });
    drawCharts();
  });

  // Publications donut — uses filtered data
  const { filteredPubs: ovPubs, filteredGrants: ovGrants, svFromY: ovSvFromY, svToY: ovSvToY } = getOvFilteredData();
  const idx   = ovPubs.filter(p => p.indexed).length;
  const other = ovPubs.filter(p => !p.indexed).length;
  donutChart('chart-pubs-type', ['Indexed','Other'], [idx, other], ['#2563eb','#f59e0b'], (segIdx) => {
    const val = segIdx === 0 ? 'indexed' : 'other';
    xf.pubs_type = xf.pubs_type === val ? null : val;
    pageState.pubs = 1;
    renderPubsTable();
    updateXfBadge('pubs-xf-badge', xf.pubs_type ? `Type: ${xf.pubs_type}` : null, () => {
      xf.pubs_type=null; pageState.pubs=1; renderPubsTable();
      updateXfBadge('pubs-xf-badge', null, null);
    });
  });

  // Grants grouped bar — Active vs Completed by year (last 10 years)
  drawGrantsTrendChart(ovGrants);

  // Supervision bar: graduated in period, enrolled in period, currently ongoing
  const _cgY = sv => { const m=(sv.graduated_sem||'').match(/(\d{4})/); return m?+m[1]:null; };
  const _ciY = sv => { const m=(sv.intake||'').match(/(\d{4})/); return m?+m[1]:null; };
  const _inP = yr => ovSvFromY ? (yr && yr >= ovSvFromY && yr <= ovSvToY) : true;
  const cPhdGrad = SUPERVISION.filter(sv => sv.category==='phd_graduated'    && _inP(_cgY(sv))).length;
  const cMgGrad  = SUPERVISION.filter(sv => sv.category==='master_graduated' && _inP(_cgY(sv))).length;
  const cPhdEnr  = SUPERVISION.filter(sv => sv.category.includes('phd')    && _inP(_ciY(sv))).length;
  const cMgEnr   = SUPERVISION.filter(sv => sv.category.includes('master') && _inP(_ciY(sv))).length;
  const cPhdOn   = SUPERVISION.filter(sv => sv.category==='phd_ongoing').length;
  const cMgOn    = SUPERVISION.filter(sv => sv.category==='master_ongoing').length;
  barChart('chart-supervision',
    ['PhD Graduated','PhD Enrolled','PhD Ongoing','Master Graduated','Master Enrolled','Master Ongoing'],
    [cPhdGrad, cPhdEnr, cPhdOn, cMgGrad, cMgEnr, cMgOn],
    ['#1d4ed8','#60a5fa','#bfdbfe','#b45309','#fbbf24','#fef3c7'],
    false, null);

  drawPubTrendChart();
  drawDeptChart();
  _wireOvControls();

  // Top 15 lollipop — uses filtered pubs data
  const pubCountBySlug = new Map();
  for (const p of ovPubs) { if (p.indexed) pubCountBySlug.set(p.slug, (pubCountBySlug.get(p.slug)||0)+1); }
  const top15 = [...STAFF].filter(s => (pubCountBySlug.get(s.slug)||0) > 0)
    .sort((a,b) => (pubCountBySlug.get(b.slug)||0) - (pubCountBySlug.get(a.slug)||0)).slice(0,15);
  const lollipopLabels = top15.map(s => {
    const p = (s.name||'').split(' ').filter(Boolean);
    return p.length > 2 ? p[0] + ' ' + p[p.length-1] : s.name;
  });
  lollipopChart('chart-top-pubs', lollipopLabels, top15.map(s => pubCountBySlug.get(s.slug)||0), '#2563eb', (idx) => {
    showPage('staff');
    setTimeout(() => openStaffProfile(top15[idx].slug), 60);
  });
}

function updateXfBadge(id, label, onClear) {
  const el = document.getElementById(id);
  if (!label) { el.className = ''; el.hidden = true; el.innerHTML = ''; return; }
  el.hidden = false;
  el.className = 'cross-filter-active';
  el.innerHTML = `${esc(label)} <button class="cross-filter-clear" aria-label="Clear filter">&times;</button>`;
  el.querySelector('button').addEventListener('click', (e) => { e.stopPropagation(); onClear(); });
}

function barChart(id, labels, data, colors, clickable, onClick) {
  const el = document.getElementById(id); if (!el) return;
  const bg = Array.isArray(colors) ? colors : data.map(() => colors);
  const existing = charts.get(id);
  const cfg = {
    type: 'bar',
    data: { labels, datasets: [{ data, backgroundColor: bg, borderRadius: 5, maxBarThickness: 52 }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      layout: { padding: { top: 20 } },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: c => ` ${c.raw}` } },
        datalabels: { anchor: 'end', align: 'top', color: cssVar('--text2'), font: { size: 11, weight: '600' }, formatter: v => v > 0 ? v : '' },
      },
      scales: { x: { grid: { display: false } }, y: { beginAtZero: true, ticks: { precision: 0 } } },
      onClick: clickable && onClick ? (_e, elements) => { if (elements.length) onClick(elements[0].index); } : undefined,
    }
  };
  if (clickable) el.style.cursor = 'pointer'; else el.style.cursor = '';
  if (existing) {
    existing.data.labels = labels;
    existing.data.datasets[0].data = data;
    existing.data.datasets[0].backgroundColor = bg;
    existing.update('none');
  } else {
    charts.set(id, new Chart(el, cfg));
  }
}

function donutChart(id, labels, data, colors, onClick) {
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);
  const lbl = labels.map((l,i) => `${l} (${data[i].toLocaleString('en-MY')})`);
  const cfg = {
    type: 'doughnut',
    data: { labels: lbl, datasets: [{ data, backgroundColor: colors, borderWidth: 3, borderColor: '#fff' }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, cutout: '62%',
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12, padding: 16, color: cssVar('--text') } },
        tooltip: { callbacks: { label: c => ` ${c.raw.toLocaleString('en-MY')}` } },
        datalabels: { color: '#fff', font: { size: 12, weight: '600' }, formatter: v => v > 0 ? v.toLocaleString('en-MY') : '' },
      },
      onClick: onClick ? (_e, elements) => { if (elements.length) onClick(elements[0].index); } : undefined,
    }
  };
  if (onClick) el.style.cursor = 'pointer';
  if (existing) {
    existing.data.labels = lbl;
    existing.data.datasets[0].data = data;
    existing.update('none');
  } else {
    charts.set(id, new Chart(el, cfg));
  }
}

function hbarChart(id, labels, data, color, onClick) {
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);
  const cfg = {
    type: 'bar',
    data: { labels, datasets: [{ data, backgroundColor: color, borderRadius: 4, maxBarThickness: 20 }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, indexAxis: 'y',
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: c => ` ${c.raw} indexed pubs` } },
        datalabels: { anchor: 'end', align: 'right', color: cssVar('--text2'), font: { size: 11, weight: '600' }, formatter: v => v > 0 ? v : '' },
      },
      layout: { padding: { right: 30 } },
      scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } },
      onClick: onClick ? (_e, elements) => { if (elements.length) onClick(elements[0].index); } : undefined,
    }
  };
  if (onClick) el.style.cursor = 'pointer';
  if (existing) {
    existing.data.labels = labels;
    existing.data.datasets[0].data = data;
    existing.update('none');
  } else {
    charts.set(id, new Chart(el, cfg));
  }
}

// ── Publication trend state ─────────────────────────────────────────────────
let ovTrendMode  = 'swe';  // 'swe' | 'all'
let deptPerStaff = false;
let _ovControlsWired = false;

// Wire toggle controls once after the overview DOM is rendered
function _wireOvControls() {
  if (_ovControlsWired) return;
  _ovControlsWired = true;

  document.getElementById('pub-trend-toggle')?.addEventListener('click', e => {
    const btn = e.target.closest('[data-trend]');
    if (!btn) return;
    ovTrendMode = btn.dataset.trend;
    document.querySelectorAll('#pub-trend-toggle .chart-toggle')
      .forEach(b => b.classList.toggle('active', b.dataset.trend === ovTrendMode));
    drawPubTrendChart();
  });

  document.getElementById('dept-per-staff')?.addEventListener('change', e => {
    deptPerStaff = e.target.checked;
    drawDeptChart();
  });
}

// ── Publication trend by year — stacked (SWE / MyCite / Non-indexed) ─────────
function drawPubTrendChart() {
  const SWE    = new Set(['SCOPUS', 'WEB OF SCIENCE', 'ERA']);
  const TYPES  = new Set(['JOURNAL', 'PROCEEDING']);

  const yrSwe = new Map(), yrMycite = new Map(), yrNonIdx = new Map(), yrAll = new Map();

  for (const p of PUBS) {
    const title = (p.title||'').trim().toLowerCase();
    const yr    = (p.date||'').slice(0, 4);
    if (!title || !yr || yr < '2015') continue;

    if (!yrAll.has(yr)) yrAll.set(yr, new Set());
    yrAll.get(yr).add(title);

    if (!p.indexed) {
      if (!yrNonIdx.has(yr)) yrNonIdx.set(yr, new Set());
      yrNonIdx.get(yr).add(title);
    } else if (SWE.has(p.index_name)) {
      if (!yrSwe.has(yr)) yrSwe.set(yr, new Set());
      yrSwe.get(yr).add(title);
    } else {
      // indexed but not SWE → MyCite / ERA-equivalent
      if (!yrMycite.has(yr)) yrMycite.set(yr, new Set());
      yrMycite.get(yr).add(title);
    }
  }

  const years    = [...new Set([...yrSwe.keys(), ...yrMycite.keys(), ...yrNonIdx.keys()])].sort();
  const dataSwe    = years.map(y => yrSwe.get(y)?.size    || 0);
  const dataMycite = years.map(y => yrMycite.get(y)?.size || 0);
  const dataNonIdx = years.map(y => yrNonIdx.get(y)?.size || 0);

  // filter to 'swe' mode shows only SWE, 'all' shows stacked
  const showAll = ovTrendMode === 'all';

  const id = 'chart-pub-trend';
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);

  const datasets = showAll ? [
    { label: 'Scopus / WoS / ERA', data: dataSwe,    backgroundColor: '#2563eb', borderRadius: 3, maxBarThickness: 48, stack: 'pubs' },
    { label: 'MyCite / Other idx',  data: dataMycite, backgroundColor: '#7c3aed', borderRadius: 0, maxBarThickness: 48, stack: 'pubs' },
    { label: 'Non-indexed',          data: dataNonIdx, backgroundColor: '#d1d5db', borderRadius: 0, maxBarThickness: 48, stack: 'pubs' },
  ] : [
    { label: 'Scopus / WoS / ERA', data: dataSwe, backgroundColor: '#2563eb', borderRadius: 4, maxBarThickness: 48 },
  ];

  if (existing) {
    existing.data.labels   = years;
    existing.data.datasets = datasets;
    existing.options.plugins.legend.display = showAll;
    existing.options.scales.x.stacked = showAll;
    existing.options.scales.y.stacked = showAll;
    existing.update('none');
  } else {
    charts.set(id, new Chart(el, {
      type: 'bar',
      data: { labels: years, datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        layout: { padding: { top: showAll ? 4 : 20 } },
        plugins: {
          legend: { display: showAll, position: 'bottom', labels: { boxWidth: 12, padding: 12, color: cssVar('--text'), font: { size: 12 } } },
          tooltip: { mode: 'index', stacked: true, callbacks: { label: c => ` ${c.dataset.label}: ${c.raw}` } },
          datalabels: { display: false },
        },
        scales: {
          x: { grid: { display: false }, stacked: showAll },
          y: { beginAtZero: true, ticks: { precision: 0 }, stacked: showAll },
        },
      }
    }));
  }
}

// ── Grants trend — grouped bar (Active vs Completed) by year ─────────────────
function drawGrantsTrendChart(ovGrants) {
  const yrActive    = new Map();
  const yrCompleted = new Map();
  for (const g of ovGrants) {
    const yr = g.year_start ? String(g.year_start) : null;
    if (!yr || yr < '2010') continue;
    const isActive = (g.status||'').toUpperCase() === 'ACTIVE';
    const m = isActive ? yrActive : yrCompleted;
    m.set(yr, (m.get(yr)||0) + 1);
  }
  const years = [...new Set([...yrActive.keys(), ...yrCompleted.keys()])].sort();
  const dataActive    = years.map(y => yrActive.get(y)    || 0);
  const dataCompleted = years.map(y => yrCompleted.get(y) || 0);

  const id = 'chart-grants';
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);

  const datasets = [
    { label: 'Active',    data: dataActive,    backgroundColor: '#16a34a', borderRadius: 3, maxBarThickness: 20 },
    { label: 'Completed', data: dataCompleted, backgroundColor: '#93c5fd', borderRadius: 3, maxBarThickness: 20 },
  ];

  const makeChart = () => charts.set(id, new Chart(el, {
    type: 'bar',
    data: { labels: years, datasets },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      cursor: 'pointer',
      plugins: {
        legend: { display: true, position: 'bottom', labels: { boxWidth: 12, padding: 12, color: cssVar('--text'), font: { size: 12 } } },
        tooltip: { mode: 'index', callbacks: {
          label: c => ` ${c.dataset.label}: ${c.raw}`,
          footer: () => 'Click to filter grants list',
        }},
        datalabels: { display: false },
      },
      scales: {
        x: { grid: { display: false } },
        y: { beginAtZero: true, ticks: { precision: 0 } },
      },
      onClick(evt, elements) {
        if (!elements.length) return;
        const yr = years[elements[0].index];
        // Navigate to grants list page filtered by this year
        showPage('grants');
        setTimeout(() => {
          // Switch to list tab
          const listTab = document.querySelector('[data-subtab="grants-list"]');
          if (listTab) listTab.click();
          // Set year filters
          const yfEl = document.getElementById('grants-year-from');
          const ytEl = document.getElementById('grants-year-to');
          if (yfEl) yfEl.value = yr;
          if (ytEl) ytEl.value = yr;
          // Show xf badge on grants page
          updateXfBadge('grants-xf-badge', `Year: ${yr}`, () => {
            const f = document.getElementById('grants-year-from');
            const t = document.getElementById('grants-year-to');
            if (f) f.value = '';
            if (t) t.value = '';
            renderGrantsTable();
            updateXfBadge('grants-xf-badge', null, null);
          });
          renderGrantsTable();
        }, 50);
      },
    }
  }));

  if (existing) { existing.destroy(); charts.delete(id); }
  makeChart();
}

// ── Lollipop chart (horizontal) ───────────────────────────────────────────────
function lollipopChart(id, labels, data, color, onClick) {
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);

  // Lollipop = scatter (dots) + floating bar (stems) combo
  const stemData  = data.map((v, i) => ({ x: v, y: i }));
  const dotData   = data.map((v, i) => ({ x: v, y: i }));

  const cfg = {
    type: 'scatter',
    data: {
      labels,
      datasets: [
        {
          // stem: bar from 0 to value
          type: 'bar',
          data,
          backgroundColor: color + '30',
          borderColor: color + '70',
          borderWidth: 1,
          borderRadius: 0,
          maxBarThickness: 3,
          barPercentage: 0.3,
          categoryPercentage: 1,
          indexAxis: 'y',
          order: 2,
        },
        {
          // dot
          type: 'scatter',
          data: data.map((v, i) => ({ x: v, y: labels[i] })),
          backgroundColor: color,
          pointRadius: 7,
          pointHoverRadius: 9,
          order: 1,
        },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, indexAxis: 'y',
      plugins: {
        legend: { display: false },
        tooltip: {
          filter: item => item.datasetIndex === 1,
          callbacks: { label: c => ` ${c.raw.x} indexed pubs` },
        },
        datalabels: {
          display: ctx => ctx.datasetIndex === 1,
          anchor: 'end', align: 'right',
          color: cssVar('--text2'), font: { size: 11, weight: '600' },
          formatter: (v) => v?.x ?? v,
        },
      },
      layout: { padding: { right: 36 } },
      scales: {
        x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: 'rgba(0,0,0,.05)' } },
        y: { type: 'category', labels, grid: { display: false }, ticks: { font: { size: 11 } } },
      },
      onClick: onClick ? (_e, elements) => {
        const bar = elements.find(e => e.datasetIndex === 0);
        const dot = elements.find(e => e.datasetIndex === 1);
        const idx = (bar || dot)?.index;
        if (idx != null) onClick(idx);
      } : undefined,
    }
  };
  if (onClick) el.style.cursor = 'pointer';
  if (existing) {
    charts.delete(id);
    existing.destroy();
  }
  charts.set(id, new Chart(el, cfg));
}

// ── Department activity ─────────────────────────────────────────────────────
function drawDeptChart() {
  const deptMap = new Map();
  for (const s of STAFF) {
    const d = s.department || 'Unknown';
    if (!deptMap.has(d)) deptMap.set(d, { staff: 0, pubs: 0, grants: 0, sv: 0 });
    const r = deptMap.get(d);
    r.staff++;
    r.pubs   += s.pubs_scopus_wos_era || 0;
    r.grants += s.grants_active || 0;
    r.sv     += (s.phd_ongoing || 0) + (s.master_ongoing || 0);
  }

  const depts = [...deptMap.entries()]
    .filter(([,r]) => r.staff > 0)
    .sort((a, b) => b[1].pubs - a[1].pubs)
    .slice(0, 12);

  const labels     = depts.map(([d, r]) => `${d} (${r.staff})`);
  const pubsData   = depts.map(([, r]) => deptPerStaff ? +(r.pubs   / r.staff).toFixed(1) : r.pubs);
  const grantsData = depts.map(([, r]) => deptPerStaff ? +(r.grants / r.staff).toFixed(2) : r.grants);
  const svData     = depts.map(([, r]) => deptPerStaff ? +(r.sv     / r.staff).toFixed(2) : r.sv);

  const id = 'chart-dept';
  const el = document.getElementById(id); if (!el) return;
  const existing = charts.get(id);

  if (existing) {
    existing.data.labels = labels;
    existing.data.datasets[0].data = pubsData;
    existing.data.datasets[1].data = grantsData;
    existing.data.datasets[2].data = svData;
    existing.update('none');
  } else {
    charts.set(id, new Chart(el, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          { label: 'Indexed pubs (SWE)', data: pubsData,   backgroundColor: '#2563eb', borderRadius: 3, maxBarThickness: 14 },
          { label: 'Active grants',      data: grantsData,  backgroundColor: '#16a34a', borderRadius: 3, maxBarThickness: 14 },
          { label: 'Students (ongoing)', data: svData,      backgroundColor: '#f59e0b', borderRadius: 3, maxBarThickness: 14 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, indexAxis: 'y',
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 12, padding: 12, color: cssVar('--text'), font: { size: 12 } } },
          tooltip: { callbacks: { label: c => ` ${c.dataset.label}: ${c.raw}` } },
          datalabels: { anchor:'end', align:'right', color: cssVar('--text2'), font:{size:9,weight:'600'}, formatter: v => v > 0 ? v : '' },
        },
        layout: { padding: { right: 10 } },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0 } },
          y: { grid: { display: false } },
        },
      }
    }));
  }
}
