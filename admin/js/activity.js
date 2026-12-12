/* Activité API — module Threads : vue d'ensemble, explorer, logs, conversations */
const ACT = {
    tab: 'overview', range: '24h',
    ex: { metric: 'requests', group: 'model', top: 8 },
    lg: { status: '', model: '', app: '', ip: '', q: '', offset: 0, limit: 10, sort: 'ts', dir: 'desc' },
    facets: {}, ai: 0, auto: null, ids: [], cur: null,
};
const ACT_COLORS = ['#3b82f6', '#22c55e', '#f59e0b', '#a855f7', '#ec4899', '#14b8a6', '#f97316', '#eab308', '#6366f1'];
const ACT_GRAY = '#64748b';
const actEsc = s => escapeHtml(String(s ?? ''));
const actN = v => { v = Number(v) || 0; return v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e4 ? (v / 1e3).toFixed(1) + 'K' : v >= 1e3 ? (v / 1e3).toFixed(2) + 'K' : String(Math.round(v)); };
const actC = v => {
    v = Number(v) || 0;
    if (v === 0) return '0 $';
    const s = v < 1
        ? v.toFixed(v < 0.01 ? 5 : 3).replace(/0+$/, '').replace(/[.,]$/, '')
        : v.toFixed(2);
    return s.replace('.', ',') + ' $';
};
const actPct = v => { v = Number(v) || 0; return Number.isInteger(v) ? String(v) : v.toFixed(1); };
const actMs = v => { v = Number(v) || 0; return v >= 1000 ? (v / 1000).toFixed(1) + ' s' : Math.round(v) + ' ms'; };
const actFmt = { requests: actN, tokens: actN, errors: actN, cost: actC, latency: actMs };
const actDate = ts => new Date(ts * 1000).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
const actPill = st => `<span class="act-pill ${st < 400 ? 'ok' : st < 500 ? 'warn' : 'err'}">${st}</span>`;
const actDash = '<span class="act-mut">—</span>';

function actLab(ts, b) {
    const d = new Date(ts * 1000), p = n => String(n).padStart(2, '0');
    if (b >= 86400) return p(d.getDate()) + '/' + p(d.getMonth() + 1);
    if (b >= 21600) return p(d.getDate()) + '/' + p(d.getMonth() + 1) + ' ' + p(d.getHours()) + 'h';
    return p(d.getHours()) + ':' + p(d.getMinutes());
}

function actSpark(vals, color) {
    if (!vals || !vals.length) return '';
    const nums = vals.map(v => Number(v) || 0);
    // Une série plate n'apporte aucune information : on ne dessine rien.
    if (!nums.some(v => v > 0)) return '';
    const w = 90, h = 28, m = Math.max(...nums, 1), n = Math.max(nums.length - 1, 1);
    const pts = nums.map((v, i) => `${(i / n * w).toFixed(1)},${(h - 2 - (v / m) * (h - 4)).toFixed(1)}`).join(' ');
    return `<svg class="act-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${color || 'var(--act-acc)'}" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}

// Échelle « propre » : évite les graduations 0,25 / 0,5 arrondies à 0 ou 1.
function actNice(rawMax) {
    const raw = Math.max(Number(rawMax) || 0, 0);
    if (raw > 0 && raw < 1) return { max: raw, ticks: [0, raw / 2, raw] };
    if (Number.isInteger(raw) && raw <= 4) {
        return { max: raw, ticks: Array.from({ length: raw + 1 }, (_, i) => i) };
    }
    if (raw < 4) return { max: raw, ticks: [0, 1, 2, 3, 4].map(i => raw * i / 4) };
    const step = Math.pow(10, Math.floor(Math.log10(raw / 4)));
    const nice = Math.ceil(raw / (step * 4)) * step * 4;
    return { max: nice, ticks: [0, 1, 2, 3, 4].map(i => Math.round(nice * i / 4)) };
}

function actBars(buckets, b, series, fmt) {
    const narrow = typeof window !== 'undefined' && window.innerWidth < 640;
    const W = narrow ? 360 : 800, H = narrow ? 200 : 230, L = 46, B = 24, T = 8, R = 6;
    const n = buckets.length, pw = W - L - R, ph = H - B - T;
    const totals = buckets.map((_, i) => series.reduce((s, x) => s + (x.values[i] || 0), 0));
    const rawMax = Math.max(...totals, 0);
    if (!rawMax) return '<div class="act-empty">Aucune donnée sur la période</div>';
    const scale = actNice(rawMax);
    const bw = pw / n, gap = Math.min(3, bw * 0.2), step = Math.max(1, Math.ceil(n / (narrow ? 5 : 8)));
    const barW = Math.max(1, Math.min(bw - gap, 22)), off = Math.max(0, (bw - barW) / 2);
    let g = '';
    scale.ticks.forEach(t => {
        const y = T + ph - (t / scale.max) * ph;
        g += `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" class="act-grid"/><text x="${L - 6}" y="${y + 3}" text-anchor="end" class="act-axis">${fmt(t)}</text>`;
    });
    buckets.forEach((ts, i) => {
        const x = L + i * bw;
        let y = T + ph;
        series.forEach(s => {
            const v = s.values[i] || 0;
            if (!v) return;
            const h = (v / scale.max) * ph;
            y -= h;
            g += `<rect x="${(x + off).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${s.color}"><title>${actEsc(s.name)} : ${fmt(v)} — ${actLab(ts, b)}</title></rect>`;
        });
        if (i % step === 0) g += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 7}" text-anchor="middle" class="act-axis">${actLab(ts, b)}</text>`;
    });
    const legend = series.map(s => `<span class="act-lg"><i style="background:${s.color}"></i>${actEsc(s.name)}</span>`).join('');
    return `<svg class="act-chart" viewBox="0 0 ${W} ${H}">${g}</svg><div class="act-legend">${legend}</div>`;
}

function actDelta(cur, prev, bad) {
    if (!prev) return '<span class="act-delta">—</span>';
    const p = (cur - prev) / prev * 100;
    if (Math.abs(p) < 0.1) return '<span class="act-delta">= vs période préc.</span>';
    const up = p > 0;
    const cls = bad === undefined ? '' : (up === bad ? 'bad' : 'good');
    return `<span class="act-delta ${cls}">${up ? '↑' : '↓'} ${Math.abs(p).toFixed(1)}% vs préc.</span>`;
}

function actKpi(label, value, sub, spark, color) {
    return `<div class="act-kpi"><div><div class="act-kpi-l">${label}</div><div class="act-kpi-v">${value}</div>${sub}</div>${actSpark(spark, color)}</div>`;
}

function actTopCard(title, items, link) {
    const max = Math.max(...items.map(i => i.calls), 1);
    const rows = items.length ? items.map(i => `
        <div class="act-toprow link" data-v="${actEsc(i.name)}" onclick="actGoLogs('${link}', this.dataset.v)">
            <div class="act-toprow-bar" style="width:${(i.calls / max * 100).toFixed(0)}%"></div>
            <span class="act-toprow-n">${actEsc(i.name)}</span>
            <span class="act-toprow-m">${i.errors ? `<b class="act-bad">${i.errors} err</b> · ` : ''}${actN(i.tokens)} tok · ${actN(i.calls)} appels · ${actMs(i.avg_ms)}</span>
        </div>`).join('') : '<div class="act-empty">Aucune donnée</div>';
    return `<div class="act-card"><div class="act-card-h">${title}</div>${rows}</div>`;
}

/* ── Vue d'ensemble ── */
async function actOverview() {
    const el = $('#act-pane-overview');
    const d = await api('/admin/api/activity/overview?range=' + ACT.range + '&ai=' + ACT.ai);
    const k = d.kpi, p = d.prev, s = d.spark;
    const kpis = [
        actKpi('Requêtes', actN(k.requests), actDelta(k.requests, p.requests), s.requests, '#3b82f6'),
        actKpi("Taux d'erreur", k.error_rate + '%', `<span class="act-delta">${k.errors} erreur(s)</span>`, s.errors, '#ef4444'),
        actKpi('Tokens', actN(k.tokens), actDelta(k.tokens, p.tokens), s.tokens, '#a855f7'),
        actKpi('Coût', actC(k.cost), actDelta(k.cost, p.cost), s.cost, '#f59e0b'),
        actKpi('Latence p50', actMs(k.p50), `<span class="act-delta">p95 ${actMs(k.p95)}</span>`, s.latency, '#14b8a6'),
        actKpi('Cache hit', k.cache_rate + '%', actDelta(k.cache_rate, p.cache_rate), [], '#64748b'),
    ].join('');
    const ms = Object.entries(d.by_model).map(([name, values], i) => ({
        name, values, color: (name === 'Autres' || name === 'Sans LLM') ? ACT_GRAY : ACT_COLORS[i % ACT_COLORS.length],
    }));
    const st = [
        { name: 'Succès', values: d.by_status.ok, color: '#22c55e' },
        { name: 'Erreurs', values: d.by_status.error, color: '#ef4444' },
    ];
    const errs = d.errors.length ? d.errors.map(e => `
        <div class="act-toprow link" onclick="actOpen(${e.id})">
            <span class="act-toprow-n">${actPill(e.status)} ${actEsc(e.route)}</span>
            <span class="act-toprow-m">${actEsc(e.error || '')} · ${actEsc(e.app)} · ${actDate(e.ts)}</span>
        </div>`).join('') : '<div class="act-empty">Aucune erreur sur la période</div>';
    el.innerHTML = `
        <div class="act-kpis">${kpis}</div>
        <div class="act-card"><div class="act-card-h">Requêtes par modèle</div>${actBars(d.buckets, d.bucket, ms, actN)}</div>
        <div class="act-grid2">
            <div class="act-card"><div class="act-card-h">Succès et erreurs</div>${actBars(d.buckets, d.bucket, st, actN)}</div>
            <div class="act-card"><div class="act-card-h">Dernières erreurs</div>${errs}</div>
        </div>
        <div class="act-grid2">${actTopCard('Top modèles', d.top.model, 'model')}${actTopCard('Top applications', d.top.app, 'app')}</div>
        <div class="act-grid2" style="margin-top:16px">${actTopCard('Top IP', d.top.ip, 'ip')}${actTopCard('Top routes', d.top.route, 'route')}</div>`;
}

/* ── Explorer ── */
function actExSet(k, v) { ACT.ex[k] = k === 'top' ? parseInt(v, 10) : v; actExplore(); }

async function actExplore() {
    const el = $('#act-pane-explore'), e = ACT.ex;
    const d = await api(`/admin/api/activity/explore?range=${ACT.range}&metric=${e.metric}&group=${e.group}&top=${e.top}&ai=${ACT.ai}`);
    const f = actFmt[e.metric];
    const series = d.series.map((s, i) => ({ name: s.name, values: s.values, color: s.name === 'Autres' ? ACT_GRAY : ACT_COLORS[i % ACT_COLORS.length] }));
    const sel = (opts, cur, key) => `<select class="act-select" onchange="actExSet('${key}', this.value)">${opts.map(([v, l]) => `<option value="${v}"${String(v) === String(cur) ? ' selected' : ''}>${l}</option>`).join('')}</select>`;
    const clickable = ['model', 'app', 'ip', 'route'].includes(e.group);
    const rows = d.table.map((r, i) => `
        <tr class="${clickable && r.name !== 'Autres' ? 'link' : ''}" data-v="${actEsc(r.name)}" ${clickable && r.name !== 'Autres' ? `onclick="actGoLogs('${e.group}', this.dataset.v)"` : ''}>
            <td data-l="Nom"><i class="act-dot" style="background:${series[i] ? series[i].color : ACT_GRAY}"></i>${actEsc(r.name)}</td>
            <td data-l="Min">${f(r.min)}</td><td data-l="Max">${f(r.max)}</td><td data-l="Moyenne">${f(r.avg)}</td><td data-l="Total"><b>${f(r.total)}</b></td>
            <td data-l="Part">${r.share === null ? actDash : `<span class="act-share"><i style="width:${r.share}%"></i></span>${r.share}%`}</td>
        </tr>`).join('');
    el.innerHTML = `
        <div class="act-filters">
            ${sel([['requests', 'Requêtes'], ['tokens', 'Tokens'], ['cost', 'Coût ($)'], ['errors', 'Erreurs'], ['latency', 'Latence moyenne']], e.metric, 'metric')}
            ${sel([['model', 'par Modèle'], ['app', 'par Application'], ['ip', 'par IP'], ['route', 'par Route'], ['status', 'par Statut HTTP'], ['provider', 'par Fournisseur']], e.group, 'group')}
            ${sel([[5, 'Top 5'], [8, 'Top 8'], [12, 'Top 12']], e.top, 'top')}
        </div>
        <div class="act-card">${actBars(d.buckets, d.bucket, series, f)}</div>
        <div class="act-wrap"><table class="act-table">
            <thead><tr><th>Nom</th><th>Min</th><th>Max</th><th>Moyenne</th><th>Total</th><th>Part</th></tr></thead>
            <tbody>${rows || `<tr><td colspan="6" class="act-empty">Aucune donnée</td></tr>`}</tbody>
        </table></div>`;
}

/* ── Logs ── */
function actGoLogs(kind, v) {
    if (!v || v === '—') return;
    ACT.lg = { status: '', model: '', app: '', ip: '', q: '', offset: 0, limit: 10, sort: ACT.lg.sort, dir: ACT.lg.dir };
    if (kind === 'route') ACT.lg.q = v; else ACT.lg[kind] = v;
    actTab('logs');
}

let _actT;
function actLq(v) { clearTimeout(_actT); _actT = setTimeout(() => { ACT.lg.q = v; ACT.lg.offset = 0; actLogs(); }, 300); }
function actLf(k, v) { ACT.lg[k] = v; ACT.lg.offset = 0; actLogs(); }
function actPage(dir) { ACT.lg.offset = Math.max(0, ACT.lg.offset + dir * ACT.lg.limit); actLogs(); }

function actFillSel(id, label, list, cur) {
    const s = $('#' + id);
    if (!s) return;
    const items = (!cur || list.includes(cur)) ? list : [cur, ...list];
    s.innerHTML = `<option value="">${label}</option>` + items.map(v => `<option value="${actEsc(v)}"${v === cur ? ' selected' : ''}>${actEsc(v)}</option>`).join('');
}

async function actSlow() {
    const pane = $('#act-pane-slow');
    if (!pane) return;
    pane.innerHTML = '<div class="act-empty">Chargement…</div>';
    const d = await api(`/admin/api/activity/slow?range=${ACT.range}&by=duration&limit=50`);
    const items = d.items || [];
    if (!items.length) {
        pane.innerHTML = '<div class="act-card"><div class="act-empty">Aucun appel sur la période.</div></div>';
        return;
    }
    pane.innerHTML = `<div class="act-card"><div class="act-card-h">Appels les plus lents</div>
        <div class="act-wrap"><table class="act-table">
            <thead><tr><th>Date</th><th>Route</th><th>Modèle</th><th>Durée</th><th>Coût</th><th>Tokens</th></tr></thead>
            <tbody>${items.map((r) => `<tr class="link" onclick="actOpen(${r.id})">
                <td data-l="Date">${actDate(r.ts)}</td>
                <td data-l="Route">${actEsc(r.route || '—')}</td>
                <td data-l="Modèle">${actEsc(r.model || '—')}</td>
                <td data-l="Durée">${actMs(r.duration_ms)}</td>
                <td data-l="Coût">${actC(r.cost)}</td>
                <td data-l="Tokens">${actN((r.tokens_in || 0) + (r.tokens_out || 0))}</td>
            </tr>`).join('')}</tbody>
        </table></div></div>`;
    initIcons();
}

function actLogsShell() {
    const el = $('#act-pane-logs');
    if (el.dataset.ready) return;
    el.dataset.ready = '1';
    el.innerHTML = `
        <div class="act-filters">
            <input id="act-lq" class="act-input" placeholder="Rechercher (route, erreur, request id, outil, thread)…" oninput="actLq(this.value)">
            <select id="act-ls" class="act-select" onchange="actLf('status', this.value)">
                <option value="">Tous les statuts</option><option value="ok">Succès</option><option value="error">Erreurs</option>
            </select>
            <select id="act-lm" class="act-select" onchange="actLf('model', this.value)"></select>
            <select id="act-la" class="act-select" onchange="actLf('app', this.value)"></select>
            <select id="act-li" class="act-select" onchange="actLf('ip', this.value)"></select>
            <button class="btn btn-sm btn-secondary" onclick="actExport('csv')" title="Exporter les logs filtrés">CSV</button>
            <button class="btn btn-sm btn-secondary" onclick="actExport('json')" title="Exporter les logs filtrés">JSON</button>
        </div>
        <div style="display:flex;justify-content:flex-end;margin-bottom:8px">
            <div class="vm-switch" data-view-key="activity-journal" data-view-target="act-logs-body" data-view-default="list"></div>
        </div>
        <div id="act-logs-body"></div>`;
}

function actSort(k) {
    const l = ACT.lg;
    if (l.sort === k) l.dir = l.dir === 'asc' ? 'desc' : 'asc';
    else { l.sort = k; l.dir = ['app', 'model', 'ip', 'route'].includes(k) ? 'asc' : 'desc'; }
    l.offset = 0;
    actLogs();
}

function actExport(fmt) {
    const l = ACT.lg;
    const qs = new URLSearchParams({ range: ACT.range, status: l.status, model: l.model, app: l.app, ip: l.ip, q: l.q, ai: ACT.ai, sort: l.sort, dir: l.dir, format: fmt });
    const a = document.createElement('a');
    a.href = '/admin/api/activity/export?' + qs;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
}

const ACT_COLS = [['ts', 'Heure'], ['status', 'Statut'], ['app', 'App'], ['model', 'Modèle'], ['ip', 'IP'], ['route', 'Route'], ['duration', 'Durée'], ['tokens', 'Tokens'], ['cost', 'Coût']];

async function actLogs() {
    actLogsShell();
    const l = ACT.lg;
    const qs = new URLSearchParams({ range: ACT.range, status: l.status, model: l.model, app: l.app, ip: l.ip, q: l.q, limit: l.limit, offset: l.offset, ai: ACT.ai, sort: l.sort, dir: l.dir });
    const d = await api('/admin/api/activity/logs?' + qs);
    ACT.ids = d.items.map(r => r.id);
    if (d.facets && Object.keys(d.facets).length) ACT.facets = d.facets;
    const fc = ACT.facets;
    actFillSel('act-lm', 'Tous les modèles', fc.model || [], l.model);
    actFillSel('act-la', 'Toutes les apps', fc.app || [], l.app);
    actFillSel('act-li', 'Toutes les IP', fc.ip || [], l.ip);
    $('#act-ls').value = l.status;
    if ($('#act-lq').value !== l.q) $('#act-lq').value = l.q;
    const th = ACT_COLS.map(([k, t]) => `<th class="act-sort${l.sort === k ? ' on' : ''}" onclick="actSort('${k}')">${t}${l.sort === k ? (l.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`).join('');
    const rows = d.items.map(r => `
        <tr class="link" onclick="actOpen(${r.id})">
            <td data-l="Heure" class="act-mut">${actDate(r.ts)}</td>
            <td data-l="Statut">${actPill(r.status)}</td>
            <td data-l="App">${actEsc(r.app)}</td>
            <td data-l="Modèle">${r.model ? actEsc(r.model) : actDash}</td>
            <td data-l="IP" class="act-mono">${actEsc(r.ip)}</td>
            <td data-l="Route" class="act-mono">${actEsc(r.method)} ${actEsc(r.route)}</td>
            <td data-l="Durée">${actMs(r.duration_ms)}</td>
            <td data-l="Tokens">${(r.tokens_in || r.tokens_out) ? actN(r.tokens_in) + ' → ' + actN(r.tokens_out) : actDash}</td>
            <td data-l="Coût">${r.cost ? actC(r.cost) : actDash}</td>
        </tr>`).join('');
    const from = d.total ? l.offset + 1 : 0, to = Math.min(l.offset + l.limit, d.total);
    $('#act-logs-body').innerHTML = `
        <div class="act-wrap"><table class="act-table vm-table">
            <thead><tr>${th}</tr></thead>
            <tbody>${rows || `<tr><td colspan="9" class="act-empty">Aucun appel</td></tr>`}</tbody>
        </table></div>
        <div class="act-pager">
            <span>${from}–${to} sur ${d.total}</span>
            <span>
                <button class="btn btn-sm btn-secondary" ${l.offset <= 0 ? 'disabled' : ''} onclick="actPage(-1)">Précédent</button>
                <button class="btn btn-sm btn-secondary" ${to >= d.total ? 'disabled' : ''} onclick="actPage(1)">Suivant</button>
            </span>
        </div>`;
}

/* ── Panneau de détail ── */
function actEnsureDrawer() {
    if ($('#act-drawer')) return;
    document.body.insertAdjacentHTML('beforeend', '<div class="act-overlay" id="act-overlay" onclick="actCloseDrawer()"></div><aside class="act-drawer" id="act-drawer"></aside>');
    document.addEventListener('keydown', e => { if (e.key === 'Escape') actCloseDrawer(); });
}
function actCloseDrawer() {
    const o = $('#act-overlay'), d = $('#act-drawer');
    if (o) o.classList.remove('open');
    if (d) d.classList.remove('open');
}

async function actOpen(id) {
    actEnsureDrawer();
    ACT.cur = id;
    const dr = $('#act-drawer');
    const cs = getComputedStyle(document.body);
    let bg = cs.backgroundColor;
    if (!bg || bg === 'rgba(0, 0, 0, 0)') bg = getComputedStyle(document.documentElement).backgroundColor;
    if (!bg || bg === 'rgba(0, 0, 0, 0)') bg = 'Canvas';
    dr.style.background = bg;
    dr.style.color = cs.color;
    dr.innerHTML = '<div class="act-empty">Chargement…</div>';
    $('#act-overlay').classList.add('open');
    dr.classList.add('open');
    try {
        dr.innerHTML = actDrawerHtml(await api('/admin/api/activity/call/' + id));
    } catch (e) {
        dr.innerHTML = '<div class="act-empty">Impossible de charger le détail</div>';
    }
}

function actNav(dir) {
    const i = ACT.ids.indexOf(ACT.cur), j = i + dir;
    if (i < 0 || j < 0 || j >= ACT.ids.length) return;
    actOpen(ACT.ids[j]);
}

function actCopyFallback(v, done) {
    const t = document.createElement('textarea');
    t.value = v; t.style.position = 'fixed'; t.style.opacity = '0';
    document.body.appendChild(t); t.select();
    try { document.execCommand('copy'); done(); } catch (e) { console.debug('copie impossible', e); }
    t.remove();
}

function actCopy(btn) {
    const v = btn.dataset.v, t = btn.textContent;
    const done = () => { btn.textContent = 'Copié ✓'; setTimeout(() => { btn.textContent = t; }, 1200); };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(v).then(done).catch(() => actCopyFallback(v, done));
    else actCopyFallback(v, done);
}

function actFilterFrom(btn) { actCloseDrawer(); actGoLogs(btn.dataset.k, btn.dataset.v); }

function actOpenConv(btn) {
    const s = $('#threads-search');
    if (s) s.value = btn.dataset.v;
    actCloseDrawer();
    actTab('convs');
}

function actWaterfall(r) {
    const sp = Array.isArray(r.spans) ? r.spans : [];
    if (!sp.length) return '';
    const total = Math.max(r.duration_ms || 0, ...sp.map(s => s.start_ms + s.dur_ms), 1);
    const col = { route: '#a855f7', source: '#3b82f6', llm: '#f59e0b', synthese: '#22c55e' };
    const rows = sp.map(s => {
        const left = (s.start_ms / total * 100).toFixed(2), w = Math.max(s.dur_ms / total * 100, 0.6).toFixed(2);
        const c = s.ok ? (col[s.kind] || ACT_GRAY) : '#ef4444';
        return `<div class="act-wf-row" title="${actEsc(s.detail || '')}"><span class="act-wf-n">${actEsc(s.name)}</span><span class="act-wf-t"><i style="left:${left}%;width:${w}%;background:${c}"></i></span><span class="act-wf-d">${actMs(s.dur_ms)}</span></div>`;
    }).join('');
    return `<section class="act-sec"><h4>Chronologie</h4>${rows}<div class="act-wf-ax"><span>0</span><span>${actMs(total)}</span></div></section>`;
}

function actDrawerHtml(r) {
    const E = actEsc;
    const kv = (k, v) => `<div class="act-kv"><span>${k}</span><b>${v === null || v === undefined || v === '' ? '—' : v}</b></div>`;
    const sec = (t, body) => `<section class="act-sec"><h4>${t}</h4>${body}</section>`;
    const llm = (r.extra && r.extra.llm) || [];
    const src = Array.isArray(r.sources) ? r.sources : [];
    const models = Array.isArray(r.models) ? r.models.join(', ') : '';
    const llmRows = llm.map(c => `<tr><td>${E(c.kind || '')}</td><td>${E(c.model || '')}</td><td>${E(c.provider || '')}</td><td>${actMs(c.duration_ms)}</td><td>${actN(c.prompt_tokens)} → ${actN(c.completion_tokens)}</td><td>${c.cost_usd ? actC(c.cost_usd) : '—'}</td><td>${c.error ? `<span class="act-bad">${E(c.error)}</span>` : 'ok'}</td></tr>`).join('');
    const srcRows = src.map(s => `<div class="act-kv"><span>${E(s.tool || s.source || 'source')}</span><b>${E(s.title || s.name || s.url || '')}</b></div>`).join('');
    const i = ACT.ids.indexOf(r.id);
    const prevOff = i <= 0 ? 'disabled' : '', nextOff = (i < 0 || i >= ACT.ids.length - 1) ? 'disabled' : '';
    const btn = (label, attrs) => `<button class="btn btn-sm btn-secondary" ${attrs}>${label}</button>`;
    const actions = [
        r.request_id ? btn('Copier le request ID', `data-v="${E(r.request_id)}" onclick="actCopy(this)"`) : '',
        r.ip ? btn('Appels de cette IP', `data-k="ip" data-v="${E(r.ip)}" onclick="actFilterFrom(this)"`) : '',
        r.app ? btn('Appels de cette app', `data-k="app" data-v="${E(r.app)}" onclick="actFilterFrom(this)"`) : '',
        r.thread_id ? btn('Voir la conversation', `data-v="${E(r.thread_id)}" onclick="actOpenConv(this)"`) : '',
    ].join('');
    return `
        <div class="act-dh"><div class="act-dh-t">${actPill(r.status)} ${E(r.method)} ${E(r.route)}</div>
            <div class="act-dh-b">
                <button class="act-x" ${prevOff} onclick="actNav(-1)" title="Précédent" aria-label="Précédent">‹</button>
                <button class="act-x" ${nextOff} onclick="actNav(1)" title="Suivant" aria-label="Suivant">›</button>
                <button class="act-x" onclick="actCloseDrawer()" aria-label="Fermer">×</button>
            </div></div>
        <div class="act-actions">${actions}</div>
        ${r.error ? sec('Erreur', `<div class="act-errbox">${E(r.error)}</div>`) : ''}
        ${sec('Requête', kv('Request ID', `<span class="act-mono">${E(r.request_id)}</span>`) + kv('Thread', r.thread_id ? `<span class="act-mono">${E(r.thread_id)}</span>` : '') + kv('Heure', actDate(r.ts)) + kv('Durée', actMs(r.duration_ms)) + kv('Statut', r.status) + kv('Cache', r.cache_hit ? 'oui' : 'non') + kv('Chemin agent', E(r.path)))}
        ${actLogsSec(r.logs)}
        ${actWaterfall(r)}
        ${sec('Modèle', kv('Modèle', E(r.model)) + kv('Fournisseur', E(r.provider)) + kv('Modèles tentés', E(models)) + kv('Tokens entrée', actN(r.tokens_in)) + kv('Tokens sortie', actN(r.tokens_out)) + kv('Coût', r.cost ? actC(r.cost) : '—') + kv('Appels LLM', r.llm_calls) + kv('Erreurs LLM', r.llm_errors))}
        ${sec('Identité', kv('Application', E(r.app)) + kv('Authentification', E(r.auth)) + kv('Client ID', E(r.client_id)) + kv('IP', `<span class="act-mono">${E(r.ip)}</span>`) + kv('X-Forwarded-For', E(r.xff)))}
        ${sec('Client', kv('User-Agent', E(r.user_agent)))}
        ${r.tools || src.length ? sec('Outils et sources', kv('Outils', E(r.tools)) + srcRows) : ''}
        ${llm.length ? sec('Appels LLM', `<div class="act-wrap"><table class="act-table"><thead><tr><th>Type</th><th>Modèle</th><th>Fournisseur</th><th>Durée</th><th>Tokens</th><th>Coût</th><th>État</th></tr></thead><tbody>${llmRows}</tbody></table></div>`) : ''}`;
}

/* ── Tendances ── */
async function actTrends() {
    const el = $('#act-pane-trends');
    const d = await api('/admin/api/activity/trends?range=' + ACT.range + '&ai=' + ACT.ai);
    const k = d.kpi, p = d.prev, s = d.series;
    const kpis = [
        actKpi('Requêtes', actN(k.requests), actDelta(k.requests, p.requests), s.requests, '#3b82f6'),
        actKpi("Taux d'erreur", k.error_rate + '%', actDelta(k.error_rate, p.error_rate, true), s.error_rate, '#ef4444'),
        actKpi('Latence p95', actMs(k.p95), actDelta(k.p95, p.p95, true), s.p95, '#14b8a6'),
        actKpi('Latence p50', actMs(k.p50), actDelta(k.p50, p.p50, true), [], '#64748b'),
        actKpi('Tokens', actN(k.tokens), actDelta(k.tokens, p.tokens), [], '#a855f7'),
        actKpi('Coût', actC(k.cost), actDelta(k.cost, p.cost), [], '#f59e0b'),
    ].join('');
    const pct = v => (Number(v) || 0).toFixed(1) + '%';
    const rows = d.models.map(m => {
        const c = m.cur, q = m.prev;
        return `<tr>
            <td data-l="Modèle">${actEsc(m.name)}</td>
            <td data-l="Appels">${actN(c.requests)}${actDelta(c.requests, q.requests)}</td>
            <td data-l="Taux d'erreur">${pct(c.error_rate)}${actDelta(c.error_rate, q.error_rate, true)}</td>
            <td data-l="p95">${actMs(c.p95)}${actDelta(c.p95, q.p95, true)}</td>
            <td data-l="p50">${actMs(c.p50)}</td>
            <td data-l="Coût">${actC(c.cost)}${actDelta(c.cost, q.cost)}</td>
        </tr>`;
    }).join('');
    el.innerHTML = `
        <div class="act-kpis">${kpis}</div>
        <div class="act-grid2">
            <div class="act-card"><div class="act-card-h">Latence p95</div>${actBars(d.buckets, d.bucket, [{ name: 'p95', values: s.p95, color: '#14b8a6' }], actMs)}</div>
            <div class="act-card"><div class="act-card-h">Taux d'erreur</div>${actBars(d.buckets, d.bucket, [{ name: 'Erreurs %', values: s.error_rate, color: '#ef4444' }], pct)}</div>
        </div>
        <div class="act-card-h">Par modèle (vs période précédente)</div>
        <div class="act-wrap"><table class="act-table">
            <thead><tr><th>Modèle</th><th>Appels</th><th>Taux d'erreur</th><th>p95</th><th>p50</th><th>Coût</th></tr></thead>
            <tbody>${rows || `<tr><td colspan="6" class="act-empty">Aucune donnée</td></tr>`}</tbody>
        </table></div>`;
}

/* ── Navigation ── */
function actTab(t) {
    ACT.tab = t;
    document.querySelectorAll('#act-tabs .act-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === t));
    ['overview', 'explore', 'trends', 'slow', 'logs', 'feedback', 'convs'].forEach(x => { const p = $('#act-pane-' + x); if (p) p.hidden = x !== t; });
    actLoad();
}

async function actLoad() {
    try {
        if (ACT.tab === 'overview') await actOverview();
        else if (ACT.tab === 'explore') await actExplore();
        else if (ACT.tab === 'trends') await actTrends();
        else if (ACT.tab === 'slow') await actSlow();
        else if (ACT.tab === 'logs') await actLogs();
        else if (ACT.tab === 'feedback' && typeof loadFeedback === 'function') await loadFeedback();
        else if (typeof loadConversations === 'function') await loadConversations();
    } catch (e) {
        const p = (ACT.tab === 'logs' && $('#act-logs-body')) || $('#act-pane-' + ACT.tab);
        if (p) p.innerHTML = '<div class="act-empty">Erreur de chargement : ' + actEsc(e.message || e) + '</div>';
    }
    if (window.initIcons) initIcons();
}

function actSetRange(v) { ACT.range = v; ACT.lg.offset = 0; actLoad(); }

/* ── Auto-refresh (10 s) ── */
function actAutoTick() {
    const pg = $('#page-premium-activity');
    if (document.hidden || !pg || !pg.classList.contains('active')) return;
    const dr = $('#act-drawer');
    if ((dr && dr.classList.contains('open')) || ACT.tab === 'convs') return;
    actLoad();
}

function actStopAuto() {
    if (ACT.auto) { clearInterval(ACT.auto); ACT.auto = null; }
    const b = $('#act-auto');
    if (b) {
        b.classList.remove('btn-primary');
        b.classList.add('btn-secondary');
        b.textContent = 'Auto-refresh';
    }
}

function actToggleAuto() {
    if (ACT.auto) actStopAuto();
    else { ACT.auto = setInterval(actAutoTick, 10000); actAutoTick(); }
    const b = $('#act-auto');
    if (b) {
        b.classList.toggle('btn-primary', !!ACT.auto);
        b.classList.toggle('btn-secondary', !ACT.auto);
        b.textContent = ACT.auto ? 'Auto 10 s ●' : 'Auto-refresh';
    }
}

/* ── Badge erreurs récentes (menu) ── */
async function actErrBadge() {
    const b = $('#act-err-badge');
    if (!b) return;
    let seen = 0;
    try { seen = parseFloat(localStorage.getItem('actErrSeen') || '0') || 0; } catch (e) { console.debug('localStorage indisponible', e); }
    try {
        const d = await api('/admin/api/activity/recent-errors?minutes=15&since=' + seen);
        b.textContent = d.count > 99 ? '99+' : String(d.count);
        b.hidden = !d.count;
    } catch (e) {
        console.debug('badge erreurs indisponible', e);
    }
}

function actMarkSeen() {
    try { localStorage.setItem('actErrSeen', String(Date.now() / 1000)); } catch (e) { console.debug('localStorage indisponible', e); }
    const b = $('#act-err-badge');
    if (b) b.hidden = true;
}

function loadThreads() {
    actMarkSeen();
    actLoad();
    api('/threads').then(d => { const b = $('#thread-count'); if (b) b.textContent = d.length; }).catch(() => {});
}

function actSetAi(v) { ACT.ai = parseInt(v, 10); ACT.lg.offset = 0; actLoad(); }

setTimeout(actErrBadge, 1500);
setInterval(actErrBadge, 60000);

function actLogsSec(logs) {
    if (!Array.isArray(logs) || !logs.length) return '';
    const body = logs.map(l => `
        <div class="act-logitem">
            <div class="act-loghead"><span class="act-pill ${l.level === 'ERROR' ? 'err' : l.level === 'WARNING' ? 'warn' : 'ok'}">${actEsc(l.level)}</span>
                <span class="act-mut">${actEsc(l.event || '')}</span>
                ${l.exc_type ? `<b class="act-bad">${actEsc(l.exc_type)}${l.exc_msg ? ': ' + actEsc(l.exc_msg) : ''}</b>` : ''}</div>
            <div>${actEsc(l.msg || '')}</div>
            ${l.stack ? `<pre class="act-stack">${actEsc(l.stack)}</pre>` : ''}
        </div>`).join('');
    return `<section class="act-sec"><h4>Logs serveur</h4>${body}</section>`;
}
