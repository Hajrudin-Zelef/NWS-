/* Dashboard — onglets, détails des cartes, journal (données api_calls) */
const DASH = { range: '24h', tab: 'overview', timer: null, data: null };
const DASH_RANGES = { '24h': '24 heures', '7d': '7 jours', '30d': '30 jours' };

function dashDonut(pct, color, label, sub) {
    const C = 2 * Math.PI * 38, p = Math.max(0, Math.min(100, Number(pct) || 0));
    const cap = p > 0 ? ' stroke-linecap="round"' : '';
    return `<div class="dash-donut"><div class="dash-donut-ring">
        <svg viewBox="0 0 100 100" role="img" aria-label="${sub} : ${label}"><circle cx="50" cy="50" r="38" fill="none" stroke="var(--act-bd)" stroke-width="9"/>
        <circle cx="50" cy="50" r="38" fill="none" stroke="${color}" stroke-width="9"${cap}
            stroke-dasharray="${(C * p / 100).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 50 50)"/></svg>
        <div class="dash-donut-c">${label}</div></div><div class="dash-donut-s">${sub}</div></div>`;
}

function dashKpi(key, label, value, sub, spark, color) {
    return actKpi(label, value, sub, spark, color).replace('<div class="act-kpi">',
        `<div class="act-kpi link" role="button" tabindex="0" title="Voir le détail" onclick="dashDetail('${key}')">`);
}

function dashCalc() {
    const D = DASH.data || {}, d = D.d || null;
    const k = d ? d.kpi : null;
    const e5 = k ? (k.err5xx ?? k.errors) : 0;
    const e4 = k ? (k.err4xx ?? 0) : 0;
    return {
        d, k, p: d ? (d.prev || {}) : {}, s: d ? (d.spark || {}) : {}, top: d ? (d.top || {}) : {},
        e5, e4,
        okRate: k && k.requests ? +(100 - e5 * 100 / k.requests).toFixed(1) : (D.isOnline ? 100 : 0),
        cacheRate: k ? (k.cache_rate || 0) : 0,
        isOnline: !!D.isOnline, threads: D.threads || [], system: D.system || null,
    };
}

function dashSetRange(r) { DASH.range = r; DASHLG.offset = 0; loadDashboard(); }

function dashBytes(value) {
    const n = Number(value) || 0;
    if (n <= 0) return '—';
    const units = ['o', 'Ko', 'Mo', 'Go'];
    const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
    return `${(n / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function dashGo(page) {
    if (document.body.classList.contains('premium-mode') && typeof premiumGoFree === 'function') {
        premiumGoFree(page);
        return;
    }
    navigate(page);
}

function dashHealthStrip(system) {
    const c = system && system.current;
    if (!c) return '';
    const cpu = c.cpu || {}, mem = c.memory || {}, disk = c.disk || {};
    const temp = c.temperature || null;
    const tone = (pct, warn, crit) => (pct == null ? '' : pct >= crit ? 'bad' : pct >= warn ? 'warn' : '');
    const tile = (label, value, sub, pct, warn, crit) => `<div class="dash-health-item ${tone(pct, warn, crit)}">
        <span class="dash-health-label">${label}</span><b>${value}</b><span class="dash-health-sub">${sub}</span></div>`;
    return `<div class="dash-health">
        ${tile('CPU', `${Math.round(cpu.pct || 0)} %`, cpu.limit ? `${cpu.limit} cœur` : 'hôte', cpu.pct, 80, 95)}
        ${tile('RAM', `${Math.round(mem.pct || 0)} %`, `${dashBytes(mem.used)} / ${dashBytes(mem.total)}`, mem.pct, 85, 95)}
        ${tile('Disque', `${Math.round(disk.pct || 0)} %`, `${dashBytes(disk.free)} libres`, disk.pct, 85, 95)}
        ${tile('Temp', temp ? `${Math.round(temp.c)} °C` : '—', temp ? temp.source : 'non exposée', temp ? temp.c : null, 75, 85)}
        <button class="act-select dash-health-link" onclick="premiumNavigate('metrics')">Détails</button>
    </div>`;
}

async function loadDashboard() {
    const root = $('#dash-root');
    if (!root) return;
    const [h, t, o, s] = await Promise.allSettled([
        api('/health'), api('/threads'),
        api('/admin/api/activity/overview?range=' + DASH.range),
        api('/admin/api/system/health'),
    ]);
    const health = h.status === 'fulfilled' ? h.value : null;
    DASH.data = {
        isOnline: !!health && health.status === 'ok',
        threads: t.status === 'fulfilled' && Array.isArray(t.value) ? t.value : [],
        d: o.status === 'fulfilled' ? o.value : null,
        system: s.status === 'fulfilled' ? s.value : null,
    };
    const dot = $('#server-dot');
    if (dot) {
        dot.style.background = DASH.data.isOnline ? 'var(--success)' : 'var(--danger)';
        dot.style.boxShadow = `0 0 8px ${DASH.data.isOnline ? 'var(--success)' : 'var(--danger)'}`;
    }
    const stt = $('#server-status-text');
    if (stt) stt.textContent = !health ? 'Hors ligne' : (DASH.data.isOnline ? 'En ligne' : 'Erreur');
    dashRender();

    if (!DASH.timer) DASH.timer = setInterval(() => {
        const pg = $('#page-premium-dashboard'), dr = $('#act-drawer');
        if (pg && pg.classList.contains('active') && !document.hidden && DASH.tab !== 'journal'
            && !(dr && dr.classList.contains('open'))) loadDashboard();
    }, 30000);
}

function dashRender() {
    const root = $('#dash-root');
    if (!root || !DASH.data) return;
    const c = dashCalc();
    const head = `<div class="dash-head">
        <select class="act-select" onchange="dashSetRange(this.value)">
            ${Object.entries(DASH_RANGES).map(([v, l]) => `<option value="${v}" ${DASH.range === v ? 'selected' : ''}>${l}</option>`).join('')}
        </select>
        <button class="act-select" onclick="loadDashboard()">Actualiser</button>
        <button class="act-select" onclick="premiumNavigate('activity')">Activité API</button>
        <button class="act-select" onclick="premiumNavigate('metrics')">Santé serveur</button>
        <button class="act-select" onclick="premiumNavigate('logs')">Logs</button>
        <button class="act-select" onclick="dashGo('chat')">Chat</button>
    </div>`;
    const errSub = c.e5 === 0 && c.e4 === 0
        ? '<span class="act-delta">aucune erreur</span>'
        : `<span class="act-delta">dont ${c.e4} client (4xx)</span>`;
    const kpis = c.k ? `<div class="act-kpis">${[
        dashKpi('requests', 'Requêtes', actN(c.k.requests), actDelta(c.k.requests, c.p.requests), c.s.requests, null),
        dashKpi('tokens', 'Tokens', actN(c.k.tokens), actDelta(c.k.tokens, c.p.tokens), c.s.tokens, null),
        dashKpi('errors', 'Erreurs serveur', String(c.e5), errSub, c.s.err5xx || c.s.errors, c.e5 > 0 ? 'var(--act-err)' : null),
        dashKpi('cost', 'Coût', actC(c.k.cost), actDelta(c.k.cost, c.p.cost), c.s.cost, null),
        dashKpi('latency', 'Latence p50', actMs(c.k.p50), `<span class="act-delta">p95 ${actMs(c.k.p95)}</span>`, c.s.latency, null),
        dashKpi('cache', 'Cache hit', actPct(c.k.cache_rate) + '%', actDelta(c.k.cache_rate, c.p.cache_rate), [], null),
    ].join('')}</div>` : '<div class="act-card"><div class="act-empty">Données d\'activité indisponibles</div></div>';
    const health = dashHealthStrip(c.system);

    root.innerHTML = head + kpis + health + `<div id="dash-pane">${dashPane('overview', c)}</div>`;
    initIcons();
}

function dashPane(tab, c) {
    if (tab === 'journal') return '<div id="dash-logs"></div>';
    if (tab === 'system') return dashSystem(c);
    if (!c.d) return '<div class="act-card"><div class="act-empty">Données d\'activité indisponibles</div></div>';
    if (tab === 'top') {
        const cards = [
            ['Top applications', c.top.app || [], 'app'],
            ['Top modèles', c.top.model || [], 'model'],
            ['Top IP', c.top.ip || [], 'ip'],
            ['Top routes', c.top.route || [], 'route'],
        ].filter(([, items]) => items.length);
        if (!cards.length) return '<div class="act-card"><div class="act-empty">Aucun classement sur la période</div></div>';
        return `<div class="act-grid2">${cards.map(([title, items, kind]) => dashTopCard(title, items, kind)).join('')}</div>`;
    }

    const ms = Object.entries(c.d.by_model || {}).map(([name, values], i) => ({
        name, values, color: (name === 'Autres' || name === 'Sans LLM') ? ACT_GRAY : ACT_COLORS[i % ACT_COLORS.length],
    }));
    const st = [
        { name: 'Succès', values: (c.d.by_status || {}).ok || [], color: '#22c55e' },
        { name: 'Erreurs', values: (c.d.by_status || {}).error || [], color: '#ef4444' },
    ];
    const okCol = c.okRate >= 99 ? '#22c55e' : c.okRate >= 95 ? '#f59e0b' : '#ef4444';
    const noLlm = !Number(c.k.tokens) && !Number(c.k.cost);
    return `
        <div class="dash-split">
            <div class="act-card"><div class="act-card-h">${ms.length ? 'Requêtes par modèle' : 'Requêtes'}</div>${actBars(c.d.buckets, c.d.bucket, ms.length ? ms : st, actN)}</div>
            <div class="act-card"><div class="act-card-h">Qualité de service</div><div class="dash-donuts">
                ${dashDonut(c.okRate, okCol, actPct(c.okRate) + '%', 'Disponibilité (hors 4xx)')}
                ${dashDonut(c.cacheRate, '#3b82f6', actPct(c.cacheRate) + '%', 'Cache hit')}
            </div></div>
        </div>
        ${noLlm
            ? '<div class="act-card"><div class="act-card-h">Activité LLM</div><div class="act-empty">Aucune activité LLM sur la période</div></div>'
            : `<div class="act-grid2">
            <div class="act-card"><div class="act-card-h">Tokens</div>${actBars(c.d.buckets, c.d.bucket, [{ name: 'Tokens', values: c.s.tokens || [], color: '#a855f7' }], actN)}</div>
            <div class="act-card"><div class="act-card-h">Coût</div>${actBars(c.d.buckets, c.d.bucket, [{ name: 'Coût', values: c.s.cost || [], color: '#f59e0b' }], actC)}</div>
        </div>`}`;
}

function dashSystem(c) {
    const CIRC2 = 113, mOffset = pct => CIRC2 - (CIRC2 * Math.min(100, pct) / 100);
    const mDonut = (pct, cls, icon, delay) => `
        <div class="mini-donut-wrap" style="--mdonut-delay:${delay}s">
            <svg width="44" height="44" viewBox="0 0 44 44">
                <circle class="mini-donut-track" cx="22" cy="22" r="18"/>
                <circle class="mini-donut-fill ${cls}" cx="22" cy="22" r="18" style="--mdonut-offset:${mOffset(pct)}"/>
            </svg>
            <div class="mini-donut-icon"><i data-lucide="${icon}" style="color:var(--${cls})"></i></div>
        </div>`;
    const item = (pct, cls, icon, label, value, delay) => `
        <div class="health-item premium">${mDonut(pct, cls, icon, delay)}
            <div class="health-info"><div class="health-label">${label}</div><div class="health-value">${value}</div></div>
        </div>`;
    const errs = c.d && (c.d.errors || []).length ? c.d.errors.map(e => `
        <div class="act-toprow link" onclick="actOpen(${e.id})">
            <span class="act-toprow-n">${actPill(e.status)} ${actEsc(e.route)}</span>
            <span class="act-toprow-m">${actEsc(e.error || '')} · ${actEsc(e.app)} · ${actDate(e.ts)}</span>
        </div>`).join('') : '<div class="act-empty">Aucune erreur sur la période</div>';
    const recent = c.threads.length ? c.threads.slice(0, 6).map(x => `
        <div class="activity-item">
            <div class="activity-icon primary"><i data-lucide="message-circle"></i></div>
            <div class="activity-content">
                <div class="activity-title">${escapeHtml(x.title)}</div>
                <div class="activity-time">${timeAgo(x.updated_at)}</div>
            </div>
        </div>`).join('') : '<div class="act-empty">Aucune conversation récente</div>';
    return `
        <div class="card-static mb-6"><div class="health-grid">
            ${item(c.isOnline ? 100 : 0, c.isOnline ? 'success' : 'danger', 'check-circle-2', 'Statut', c.isOnline ? 'En ligne' : 'Hors ligne', 0)}
            ${item(c.okRate, 'primary', 'shield-check', 'Disponibilité', actPct(c.okRate) + '%', 0.08)}
            ${item(c.cacheRate, 'secondary', 'database', 'Cache hit', actPct(c.cacheRate) + '%', 0.16)}
            ${item(Math.min(100, c.threads.length * 10), 'secondary', 'message-circle', 'Conversations', c.threads.length, 0.24)}
            ${item(100, 'primary', 'network', 'Port', '4500', 0.32)}
            ${item(100, 'warning', 'gauge', 'Rate Limit', '30/min par IP', 0.4)}
        </div></div>
        <div class="act-grid2">
            <div class="act-card"><div class="act-card-h">Dernières erreurs</div>${errs}</div>
            <div class="act-card"><div class="act-card-h">Dernières activités</div>${recent}</div>
        </div>`;
}

function dashTopCard(title, items, kind) {
    const max = Math.max(...items.map(i => i.calls), 1);
    const rows = items.length ? items.map(i => `
        <div class="act-toprow link" data-v="${actEsc(i.name)}" onclick="dashGoJournal('${kind}', this.dataset.v)">
            <div class="act-toprow-bar" style="width:${(i.calls / max * 100).toFixed(0)}%"></div>
            <span class="act-toprow-n">${actEsc(i.name)}</span>
            <span class="act-toprow-m">${i.errors ? `<b class="act-bad">${i.errors} err</b> · ` : ''}${actN(i.tokens)} tok · ${dashAppels(i.calls)} · ${actMs(i.avg_ms)}</span>
        </div>`).join('') : '<div class="act-empty">Aucune donnée</div>';
    return `<div class="act-card"><div class="act-card-h">${title}</div>${rows}</div>`;
}

function dashGoJournal(kind, v, status) {
    Object.assign(DASHLG, { status: status || '', model: '', app: '', ip: '', q: '', offset: 0 });
    if (kind === 'route') DASHLG.q = v; else if (kind) DASHLG[kind] = v;
    actCloseDrawer();
    DASH.tab = 'journal';
    dashRender();
}

/* ── Panneau de détail des cartes ── */
function dashDrawer(title, body) {
    actEnsureDrawer();
    const dr = $('#act-drawer'), cs = getComputedStyle(document.body);
    let bg = cs.backgroundColor;
    if (!bg || bg === 'rgba(0, 0, 0, 0)') bg = getComputedStyle(document.documentElement).backgroundColor;
    if (!bg || bg === 'rgba(0, 0, 0, 0)') bg = 'Canvas';
    dr.style.background = bg;
    dr.style.color = cs.color;
    dr.innerHTML = `<div class="act-dh"><div class="act-dh-t">${title}</div>
        <div class="act-dh-b"><button class="act-x" onclick="actCloseDrawer()" aria-label="Fermer">×</button></div></div>${body}`;
    $('#act-overlay').classList.add('open');
    dr.classList.add('open');
}

function dashPct(cur, prev) {
    if (!prev) return '—';
    const p = (cur - prev) / prev * 100;
    return Math.abs(p) < 0.1 ? '= stable' : (p > 0 ? '↑ ' : '↓ ') + Math.abs(p).toFixed(1) + '%';
}

function dashDetail(key) {
    const c = dashCalc();
    if (!c.k) return;
    const { d, k, p, s, top, e5, e4 } = c;
    const per = DASH_RANGES[DASH.range] || DASH.range;
    const kv = (a, b) => `<div class="act-kv"><span>${a}</span><b>${b}</b></div>`;
    const sec = (t, body) => `<section class="act-sec"><h4>${t}</h4>${body}</section>`;
    const rows = (items, f) => items.length ? items.map(i => kv(actEsc(i.name), f(i))).join('') : '<div class="act-empty">Aucune donnée</div>';
    const sortBy = (items, f) => [...(items || [])].sort((a, b) => f(b) - f(a)).slice(0, 6);
    const bars = (vals, color, name, fmt) => actBars(d.buckets, d.bucket, [{ name, values: vals || [], color }], fmt);
    const btn = (label, js) => `<button class="btn btn-sm btn-secondary" onclick="${js}">${label}</button>`;
    const acts = x => `<div class="act-actions">${x}</div>`;
    let title = '', body = '';

    if (key === 'requests') {
        title = 'Requêtes';
        body = acts(btn('Voir dans le journal', "dashGoJournal('', '', '')"))
            + sec('Résumé · ' + per, kv('Total', actN(k.requests)) + kv('Période précédente', actN(p.requests || 0))
                + kv('Évolution', dashPct(k.requests, p.requests)) + kv('Succès (hors erreurs)', actN(k.requests - k.errors))
                + kv('Erreurs serveur (5xx)', e5) + kv('Erreurs client (4xx)', e4))
            + sec('Succès et erreurs', actBars(d.buckets, d.bucket, [
                { name: 'Succès', values: (d.by_status || {}).ok || [], color: '#22c55e' },
                { name: 'Erreurs', values: (d.by_status || {}).error || [], color: '#ef4444' }], actN))
            + sec('Applications', rows(top.app || [], i => dashAppels(i.calls)))
            + sec('Routes', rows(top.route || [], i => dashAppels(i.calls)));
    } else if (key === 'tokens') {
        title = 'Tokens';
        body = sec('Résumé · ' + per, kv('Total', actN(k.tokens)) + kv('Période précédente', actN(p.tokens || 0))
                + kv('Évolution', dashPct(k.tokens, p.tokens)) + kv('Moyenne par requête', k.requests ? actN(k.tokens / k.requests) : '—'))
            + sec('Volume de tokens', bars(s.tokens, '#a855f7', 'Tokens', actN))
            + sec('Modèles', rows(sortBy(top.model, i => i.tokens), i => actN(i.tokens) + ' tok'))
            + sec('Applications', rows(sortBy(top.app, i => i.tokens), i => actN(i.tokens) + ' tok'));
    } else if (key === 'errors') {
        title = 'Erreurs';
        const E5 = d.errors_5xx || d.errors || [];
        const list = E5.length ? E5.map(e => `
            <div class="act-toprow link" onclick="actOpen(${e.id})">
                <span class="act-toprow-n">${actPill(e.status)} ${actEsc(e.route)}</span>
                <span class="act-toprow-m">${actEsc(e.error || '')} · ${actDate(e.ts)}</span>
            </div>`).join('') : '<div class="act-empty">Aucune erreur serveur sur la période</div>';
        body = acts(btn('Journal : erreurs serveur', "dashGoJournal('', '', '5xx')") + btn('Journal : erreurs client', "dashGoJournal('', '', '4xx')"))
            + sec('Résumé · ' + per, kv('Erreurs serveur (5xx)', e5) + kv('Erreurs client (4xx)', e4)
                + kv('Taux d\'erreur total', actPct(k.error_rate) + '%') + kv('Disponibilité (hors 4xx)', actPct(c.okRate) + '%'))
            + sec('Erreurs serveur dans le temps', bars(s.err5xx || s.errors, '#ef4444', 'Erreurs 5xx', dashInt))
            + sec('Dernières erreurs serveur', list);
    } else if (key === 'cost') {
        title = 'Coût';
        body = sec('Résumé · ' + per, kv('Total', actC(k.cost)) + kv('Période précédente', actC(p.cost || 0))
                + kv('Évolution', dashPct(k.cost, p.cost)) + kv('Moyenne par requête', k.requests ? actC(k.cost / k.requests) : '—'))
            + sec('Coût dans le temps', bars(s.cost, '#f59e0b', 'Coût', actC))
            + sec('Modèles', rows(sortBy(top.model, i => i.cost), i => actC(i.cost)))
            + sec('Applications', rows(sortBy(top.app, i => i.cost), i => actC(i.cost)));
    } else if (key === 'latency') {
        title = 'Latence';
        body = sec('Résumé · ' + per, kv('Médiane (p50)', actMs(k.p50)) + kv('p95', actMs(k.p95)) + kv('Période précédente (p50)', p.p50 ? actMs(p.p50) : '—'))
            + sec('Latence moyenne dans le temps', bars(s.latency, '#14b8a6', 'Latence moyenne', actMs))
            + sec('Routes les plus lentes', rows(sortBy(top.route, i => i.avg_ms), i => actMs(i.avg_ms)))
            + sec('Applications les plus lentes', rows(sortBy(top.app, i => i.avg_ms), i => actMs(i.avg_ms)));
    } else if (key === 'cache') {
        title = 'Cache';
        body = sec('Résumé · ' + per, kv('Taux de cache hit', k.cache_rate + '%') + kv('Période précédente', (p.cache_rate || 0) + '%')
                + kv('Hits estimés', actN(Math.round(k.requests * k.cache_rate / 100))) + kv('Requêtes', actN(k.requests)))
            + sec('Répartition', `<div class="dash-donuts">${dashDonut(k.cache_rate, '#3b82f6', k.cache_rate + '%', 'Servies par le cache')}</div>`);
    } else return;
    dashDrawer(title, body);
}

/* ── Journal des appels ── */
const DASHLG = { status: '', model: '', app: '', ip: '', q: '', offset: 0, limit: 10, sort: 'ts', dir: 'desc', facets: {}, t: null };
const DASH_COLS = [['ts', 'Heure'], ['status', 'Statut'], ['app', 'App'], ['model', 'Modèle'], ['ip', 'IP'],
                   ['route', 'Route'], ['duration', 'Durée'], ['tokens', 'Tokens'], ['cost', 'Coût']];

function dashLf(k, v) { DASHLG[k] = v; DASHLG.offset = 0; dashLogs(); }
function dashLq(v) { clearTimeout(DASHLG.t); DASHLG.t = setTimeout(() => dashLf('q', v), 300); }
function dashLpage(d) { DASHLG.offset = Math.max(0, DASHLG.offset + d * DASHLG.limit); dashLogs(); }
function dashLsort(k) {
    if (DASHLG.sort === k) DASHLG.dir = DASHLG.dir === 'asc' ? 'desc' : 'asc';
    else { DASHLG.sort = k; DASHLG.dir = 'desc'; }
    DASHLG.offset = 0; dashLogs();
}
function dashOpts(label, list, cur) {
    const l = [...(list || [])];
    if (cur && !l.includes(cur)) l.unshift(cur);
    return `<option value="">${label}</option>` + l.map(v =>
        `<option value="${actEsc(v)}" ${v === cur ? 'selected' : ''}>${actEsc(v)}</option>`).join('');
}

async function dashLogs() {
    const host = $('#dash-logs');
    if (!host) return;
    const l = DASHLG;
    if (!$('#dash-logs-body')) {
        host.innerHTML = `
        <div class="act-filters">
            <input class="act-input" id="dash-lq" placeholder="Rechercher route, erreur, request id, thread…" value="${actEsc(l.q)}" oninput="dashLq(this.value)">
            <select class="act-select" id="dash-ls" onchange="dashLf('status', this.value)">
                <option value="">Tous statuts</option><option value="ok">Succès</option>
                <option value="error">Toutes erreurs</option><option value="5xx">Serveur (5xx)</option><option value="4xx">Client (4xx)</option>
            </select>
            <select class="act-select" id="dash-lm" onchange="dashLf('model', this.value)"></select>
            <select class="act-select" id="dash-la" onchange="dashLf('app', this.value)"></select>
            <select class="act-select" id="dash-li" onchange="dashLf('ip', this.value)"></select>
        </div>
        <div style="display:flex;justify-content:flex-end;margin-bottom:8px">
            <div class="vm-switch" data-view-key="dash-journal" data-view-target="dash-logs-body" data-view-default="list"></div>
        </div>
        <div id="dash-logs-body"><div class="act-empty">Chargement…</div></div>`;
        $('#dash-ls').value = l.status;
    }
    const qs = new URLSearchParams({ range: DASH.range, status: l.status, model: l.model, app: l.app, ip: l.ip, q: l.q,
        limit: l.limit, offset: l.offset, ai: 0, sort: l.sort, dir: l.dir });
    let d;
    try { d = await api('/admin/api/activity/logs?' + qs); }
    catch (e) { $('#dash-logs-body').innerHTML = '<div class="act-empty">Journal indisponible</div>'; return; }

    ACT.ids = d.items.map(r => r.id);
    if (d.facets && Object.keys(d.facets).length) l.facets = d.facets;
    $('#dash-lm').innerHTML = dashOpts('Tous les modèles', l.facets.model, l.model);
    $('#dash-la').innerHTML = dashOpts('Toutes les apps', l.facets.app, l.app);
    $('#dash-li').innerHTML = dashOpts('Toutes les IP', l.facets.ip, l.ip);

    const th = DASH_COLS.map(([k, t]) =>
        `<th class="act-sort${l.sort === k ? ' on' : ''}" style="cursor:pointer" onclick="dashLsort('${k}')">${t}${l.sort === k ? (l.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`).join('');
    const rows = d.items.map(r => `
        <tr class="link" onclick="actOpen(${r.id})" ${r.error ? `title="${actEsc(r.error)}"` : ''}>
            <td data-l="Heure" class="act-mut">${actDate(r.ts)}</td>
            <td data-l="Statut">${actPill(r.status)}${r.cache_hit ? ' <span class="act-mut" style="font-size:10px">cache</span>' : ''}</td>
            <td data-l="App">${actEsc(r.app)}</td>
            <td data-l="Modèle">${r.model ? actEsc(r.model) : actDash}</td>
            <td data-l="IP" class="act-mono">${dashIp(r.ip)}</td>
            <td data-l="Route" class="act-mono">${actEsc(r.method)} ${actEsc(r.route)}</td>
            <td data-l="Durée">${actMs(r.duration_ms)}</td>
            <td data-l="Tokens">${(r.tokens_in || r.tokens_out) ? actN(r.tokens_in) + ' → ' + actN(r.tokens_out) : actDash}</td>
            <td data-l="Coût">${r.cost ? actC(r.cost) : actDash}</td>
        </tr>`).join('');
    const from = d.total ? l.offset + 1 : 0, to = Math.min(l.offset + l.limit, d.total);
    $('#dash-logs-body').innerHTML = `
        <div class="act-wrap"><table class="act-table vm-table">
            <thead><tr>${th}</tr></thead>
            <tbody>${rows || '<tr><td colspan="9" class="act-empty">Aucun appel</td></tr>'}</tbody>
        </table></div>
        <div class="act-pager">
            <span>${from}–${to} sur ${d.total}</span>
            <span>
                <button class="btn btn-sm btn-secondary" ${l.offset <= 0 ? 'disabled' : ''} onclick="dashLpage(-1)">Précédent</button>
                <button class="btn btn-sm btn-secondary" ${to >= d.total ? 'disabled' : ''} onclick="dashLpage(1)">Suivant</button>
            </span>
        </div>`;
}

function dashIp(ip) {
    const s = String(ip || '');
    return /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(s)
        ? actEsc(s) + ' <span class="act-mut" style="font-size:10px">passerelle</span>' : actEsc(s);
}

/* ── Point de statut du menu : ping /health toutes les 30 s ── */
async function dashPing() {
    const dot = $('#server-dot'), txt = $('#server-status-text');
    if (!dot) return;
    let ok = false;
    try { const h = await api('/health'); ok = !!h && h.status === 'ok'; } catch (e) { ok = false; }
    dot.style.background = ok ? 'var(--success)' : 'var(--danger)';
    dot.style.boxShadow = `0 0 8px ${ok ? 'var(--success)' : 'var(--danger)'}`;
    if (txt) txt.textContent = ok ? 'En ligne' : 'Hors ligne';
}
setInterval(() => { if (!document.hidden) dashPing(); }, 30000);

function dashAppels(n) { return actN(n) + (n > 1 ? ' appels' : ' appel'); }

function dashInt(v) { return Number.isInteger(v) ? actN(v) : ''; }
