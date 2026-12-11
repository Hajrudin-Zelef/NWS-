// ─── Observabilité — onglets ajoutés au module Métriques ───
// Sources, Budget (cumul + prévision), Lentes/Coûteuses, Alertes + seuils.
// Réutilise les helpers d'activity.js (actEsc, actMs, actN, actBars, actOpen).

const OB = {
    tab: 'live',
    range: '24h',
    by: 'duration',
    ids: [],
    config: null,
    alerts: [],
};

const OB_RANGES = [['1h', '1 heure'], ['24h', '24 heures'], ['7d', '7 jours'], ['30d', '30 jours']];
const OB_COLORS = ['#3b82f6', '#22c55e', '#f59e0b', '#a855f7', '#ec4899'];

const OB_THRESHOLDS = [
    ['error_rate_pct', "Taux d'erreur 5xx (%)", 'float', 1, 100],
    ['p95_s', 'Latence p95 (s)', 'float', 1, 300],
    ['window_min', "Fenêtre d'analyse (min)", 'int', 1, 1440],
    ['min_requests', 'Requêtes minimum avant alerte', 'int', 1, 100000],
    ['budget_pct', 'Seuil budget LLM (%)', 'float', 10, 100],
    ['ip_max_5min', 'Requêtes max par IP / 5 min', 'int', 10, 100000],
    ['cooldown_min', 'Anti-répétition (min)', 'int', 1, 1440],
    ['interval_s', 'Intervalle de contrôle (s)', 'int', 15, 3600],
];

const OB_LABELS = {
    error_rate: "Taux d'erreur 5xx",
    error_spike: "Pic d'erreurs",
    p95: 'Latence p95',
    budget: 'Budget LLM',
    ip_abuse: 'IP très active',
};

function obInit() {
    mtTab('server');
}

function mtTab(name) {
    OB.tab = name;
    $$('#metrics-tabs .act-tab').forEach(b => b.classList.toggle('active', b.dataset.mt === name));
    $$('#page-metrics .ob-pane').forEach(p => { p.hidden = p.id !== 'mt-pane-' + name; });

    if (name === 'server') {
        if (typeof startMetricsPolling === 'function') startMetricsPolling();
    } else {
        if (typeof stopMetricsPolling === 'function') stopMetricsPolling();
        if (name === 'sources') obSources();
        else if (name === 'budget') obBudget();
        else if (name === 'alerts') obAlerts();
    }
    if (typeof initIcons === 'function') initIcons();
}

function obSetRange(v) {
    OB.range = v;
    if (OB.tab === 'sources') obSources();
    else if (OB.tab === 'slow') obSlow();
}

function obRangeSelect() {
    return `<select class="act-select" id="ob-range" onchange="obSetRange(this.value)">${
        OB_RANGES.map(([v, l]) => `<option value="${v}"${v === OB.range ? ' selected' : ''}>${l}</option>`).join('')
    }</select>`;
}

function obShell(title, desc, actions = '') {
    return `<div class="act-head">
        <div><div class="act-card-h" style="margin:0">${actEsc(title)}</div><div class="ob-hint">${actEsc(desc)}</div></div>
        <div class="ob-toolbar" style="margin:0">${actions}</div>
    </div><div id="ob-body"></div>`;
}

function obBody() {
    return $('#mt-pane-' + OB.tab + ' #ob-body') || $('#ob-body');
}

function obError(e) {
    const el = obBody();
    if (el) el.innerHTML = `<div class="act-empty">Impossible de charger les données. ${actEsc(e.message || e)}</div>`;
    console.error('[observability.js]', e);
}

/* ─── Sources ─── */

async function obSources() {
    const pane = $('#mt-pane-sources');
    pane.innerHTML = obShell('Sources', 'Appels, erreurs, latence et état du circuit par source',
        obRangeSelect() + '<button class="btn btn-sm btn-secondary" onclick="obSources()">Actualiser</button>');
    try {
        const d = await api('/admin/api/activity/sources?range=' + OB.range);
        const rows = d.sources || [];
        const total = rows.reduce((s, r) => s + (r.calls || 0), 0);
        const errors = rows.reduce((s, r) => s + (r.errors || 0), 0);
        const open = rows.filter(r => r.state === 'open').length;
        const worst = rows.reduce((m, r) => Math.max(m, r.p95_ms || 0), 0);
        const kpis = `<div class="act-kpis">
            ${actKpi('Sources actives', actN(rows.length), '', [], OB_COLORS[0])}
            ${actKpi('Appels', actN(total), '', [], OB_COLORS[1])}
            ${actKpi('Erreurs', actN(errors), errors ? `<span class="act-delta bad">${(errors * 100 / Math.max(total, 1)).toFixed(1)} %</span>` : '', [], OB_COLORS[2])}
            ${actKpi('Circuits ouverts', String(open), open ? '<span class="act-delta bad">à surveiller</span>' : '', [], OB_COLORS[3])}
            ${actKpi('p95 max', actMs(worst), '', [], OB_COLORS[4])}
        </div>`;
        const table = rows.length ? `<div class="act-card"><table class="act-table">
            <thead><tr><th>Source</th><th>Appels</th><th>Erreurs</th><th>p95</th><th>Moyenne</th><th>Circuit</th></tr></thead>
            <tbody>${rows.map(r => `<tr>
                <td data-l="Source">${actEsc(r.name)}</td>
                <td data-l="Appels">${actN(r.calls)}</td>
                <td data-l="Erreurs">${r.errors ? `<b style="color:var(--act-err)">${r.errors}</b> (${r.error_rate} %)` : '0'}</td>
                <td data-l="p95">${actMs(r.p95_ms)}</td>
                <td data-l="Moyenne">${actMs(r.avg_ms)}</td>
                <td data-l="Circuit"><span class="ob-state ${r.state === 'open' ? 'open' : 'closed'}">${r.state === 'open' ? 'ouvert' : 'fermé'}</span></td>
            </tr>`).join('')}</tbody></table></div>`
            : '<div class="act-empty">Aucun appel de source sur la période.</div>';
        obBody().innerHTML = kpis + table;
    } catch (e) {
        obError(e);
    }
}

/* ─── Budget ─── */

function obLine(vals, cap) {
    const W = 800, H = 230, L = 56, B = 24, T = 10, R = 10;
    const n = Math.max(vals.length, 1);
    const max = Math.max(...vals, cap || 0, 0.000001);
    const pw = W - L - R, ph = H - B - T;
    const x = i => L + (n === 1 ? pw / 2 : (i / (n - 1)) * pw);
    const y = v => T + ph - (v / max) * ph;
    let g = '';
    for (let t = 0; t <= 4; t++) {
        const yy = T + ph - (t / 4) * ph;
        g += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" class="act-grid"/>`
            + `<text x="${L - 8}" y="${yy + 4}" text-anchor="end" class="act-axis">${(max * t / 4).toFixed(2)} $</text>`;
    }
    if (cap) {
        const cy = y(cap).toFixed(1);
        g += `<line x1="${L}" x2="${W - R}" y1="${cy}" y2="${cy}" stroke="var(--act-warn)" stroke-dasharray="4 4" class="ob-cap"/>`
            + `<text x="${W - R}" y="${Number(cy) - 5}" text-anchor="end" class="act-axis" fill="var(--act-warn)">plafond</text>`;
    }
    const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
    const area = `${L},${T + ph} ${pts} ${x(n - 1).toFixed(1)},${T + ph}`;
    g += `<polygon points="${area}" fill="var(--act-acc)" opacity="0.12"/>`
        + `<polyline points="${pts}" fill="none" stroke="var(--act-acc)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    const step = Math.max(1, Math.ceil(n / 10));
    vals.forEach((v, i) => {
        if (i % step === 0 || i === n - 1) {
            g += `<text x="${x(i).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="act-axis">${i + 1}</text>`;
        }
    });
    return `<svg class="act-chart" viewBox="0 0 ${W} ${H}">${g}</svg>`;
}

async function obBudget() {
    const pane = $('#mt-pane-budget');
    pane.innerHTML = obShell('Budget LLM', 'Dépense du mois, courbe cumulée et prévision de fin de mois',
        '<button class="btn btn-sm btn-secondary" onclick="obBudget()">Actualiser</button>');
    try {
        const d = await api('/admin/api/activity/budget');
        const s = d.snapshot || {};
        const spent = Number(s.spent_usd || 0), cap = Number(s.cap_usd || 0);
        const pct = cap ? (spent * 100 / cap) : null;
        const cum = d.cumulative || [];
        const forecast = Number(d.forecast || 0);
        const fpct = d.forecast_pct == null ? '' : `<span class="act-delta ${d.forecast_pct >= 100 ? 'bad' : ''}">${d.forecast_pct} % du plafond</span>`;
        const kpis = `<div class="act-kpis">
            ${actKpi('Dépensé', spent.toFixed(4) + ' $', pct == null ? '' : `<span class="act-delta ${pct >= 100 ? 'bad' : ''}">${pct.toFixed(1)} % du plafond</span>`, cum, OB_COLORS[0])}
            ${actKpi('Plafond mensuel', cap ? cap.toFixed(2) + ' $' : 'aucun', '', [], OB_COLORS[1])}
            ${actKpi('Prévision fin de mois', forecast.toFixed(2) + ' $', fpct, [], OB_COLORS[2])}
            ${actKpi('Jour', d.today + ' / ' + d.days, '', [], OB_COLORS[3])}
        </div>`;
        const daily = (d.daily || []).slice(0, d.today || 0);
        const from = OB_MONTH_START(s.month);
        const buckets = daily.map((_, i) => from + i * 86400);
        const bars = daily.some(v => v > 0)
            ? `<div class="act-card"><div class="act-card-h">Dépense journalière</div>${actBars(buckets, 86400, [{ name: 'Coût', color: OB_COLORS[0], values: daily }], v => v.toFixed(3) + ' $')}</div>`
            : '';
        const line = cum.length
            ? `<div class="act-card"><div class="act-card-h">Cumul du mois</div>${obLine(cum, cap)}</div>`
            : '<div class="act-empty">Aucune dépense enregistrée ce mois.</div>';
        obBody().innerHTML = kpis + line + bars;
    } catch (e) {
        obError(e);
    }
}

function OB_MONTH_START(month) {
    const [y, m] = String(month || '').split('-').map(Number);
    if (!y || !m) return Math.floor(Date.now() / 1000);
    return Math.floor(new Date(y, m - 1, 1).getTime() / 1000);
}

/* ─── Lentes / coûteuses ─── */

async function obSlow(by) {
    if (by) OB.by = by;
    const pane = $('#mt-pane-slow');
    pane.innerHTML = obShell('Lentes / coûteuses', 'Appels les plus lourds de la période — cliquez une ligne pour le détail',
        obRangeSelect()
        + `<select class="act-select" onchange="obSlow(this.value)">
            <option value="duration"${OB.by === 'duration' ? ' selected' : ''}>Durée</option>
            <option value="cost"${OB.by === 'cost' ? ' selected' : ''}>Coût</option>
            <option value="tokens"${OB.by === 'tokens' ? ' selected' : ''}>Tokens</option>
        </select>`
        + '<button class="btn btn-sm btn-secondary" onclick="obSlow()">Actualiser</button>');
    try {
        const d = await api(`/admin/api/activity/slow?range=${OB.range}&by=${OB.by}&limit=25`);
        const items = d.items || [];
        OB.ids = items.map(i => i.id);
        const table = items.length ? `<div class="act-card"><table class="act-table">
            <thead><tr><th>Date</th><th>Route</th><th>Modèle</th><th>Durée</th><th>Coût</th><th>Tokens</th></tr></thead>
            <tbody>${items.map((r, i) => `<tr class="link" onclick="obOpenCall(${i})">
                <td data-l="Date">${actLab(r.ts, 3600)}</td>
                <td data-l="Route">${actEsc(r.route || '')}</td>
                <td data-l="Modèle">${actEsc(r.model || '—')}</td>
                <td data-l="Durée">${actMs(r.duration_ms)}</td>
                <td data-l="Coût">${r.cost ? '$' + Number(r.cost).toFixed(6) : '—'}</td>
                <td data-l="Tokens">${actN((r.tokens_in || 0) + (r.tokens_out || 0))}</td>
            </tr>`).join('')}</tbody></table></div>`
            : '<div class="act-empty">Aucun appel sur la période.</div>';
        obBody().innerHTML = table;
    } catch (e) {
        obError(e);
    }
}

function obOpenCall(i) {
    const id = OB.ids[i];
    if (!id) return;
    if (typeof ACT !== 'undefined') ACT.ids = OB.ids;
    actOpen(id);
}

/* ─── Alertes ─── */

function obAlertWhen(ts) {
    if (!ts) return 'maintenant';
    return new Date(ts * 1000).toLocaleString('fr-FR', {
        day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
    });
}

function obAlertRow(alert, index) {
    const kind = OB_LABELS[alert.kind] || alert.kind || 'Alerte';
    const severity = alert.severity === 'critical' ? 'critical' : 'warning';
    return `<button type="button" class="ob-alert-row ${severity}" onclick="obAlertOpen(${index})">
        <span class="ob-alert-time">${actEsc(obAlertWhen(alert.ts))}</span>
        <span class="ob-alert-type"><i class="ob-alert-dot ${severity}" aria-hidden="true"></i>${actEsc(kind)}</span>
        <span class="ob-alert-val">${actN(alert.value)} / ${actN(alert.threshold)}</span>
        <span class="ob-alert-chev" aria-hidden="true">›</span>
    </button>`;
}

function obAlertOpen(index) {
    const alert = (OB.alerts || [])[index];
    if (!alert) return;
    actEnsureDrawer();
    const dr = $('#act-drawer');
    if (!dr) return;
    const kind = OB_LABELS[alert.kind] || alert.kind || 'Alerte';
    const severity = alert.severity === 'critical' ? 'critical' : 'warning';
    const label = severity === 'critical' ? 'critique' : 'attention';
    const excess = alert.value != null && alert.threshold != null ? alert.value - alert.threshold : null;
    const row = (name, value) => `<div class="act-kv"><span>${name}</span><b>${value}</b></div>`;
    const when = new Date((alert.ts || Date.now() / 1000) * 1000).toLocaleString('fr-FR');
    const body = `
        <div class="act-sec">
            <div class="ob-alert-detail-top">
                <span class="ob-sev ${severity}">${label}</span>
                ${alert.active ? '<span class="ob-badge-live">active</span>' : ''}
            </div>
            <p class="ob-alert-message">${actEsc(alert.msg || '')}</p>
        </div>
        <div class="act-sec">
            <h4>Détails</h4>
            ${row('Date', actEsc(when))}
            ${row('Type', actEsc(kind))}
            ${row('Gravité', label)}
            ${row('Valeur', actEsc(actN(alert.value)))}
            ${row('Seuil', actEsc(actN(alert.threshold)))}
            ${excess != null ? row('Dépassement', `${excess > 0 ? '+' : ''}${actEsc(actN(excess))}`) : ''}
            ${OB.config && OB.config.window_min ? row("Fenêtre d'analyse", `${OB.config.window_min} min`) : ''}
            ${row('État', alert.active ? 'active' : 'historique')}
        </div>`;
    dr.style.background = 'var(--bg-surface)';
    dr.innerHTML = `<div class="act-dh">
        <div class="act-dh-t">${actEsc(kind)}</div>
        <div class="act-dh-b"><button class="act-x" onclick="actCloseDrawer()" aria-label="Fermer">×</button></div>
    </div>${body}`;
    $('#act-overlay').classList.add('open');
    dr.classList.add('open');
    const close = dr.querySelector('.act-x');
    if (close) close.focus();
}

async function obAlerts() {
    const pane = $('#mt-pane-alerts');
    pane.innerHTML = obShell('Alertes', 'Seuils, alertes actives et historique',
        '<button class="btn btn-sm btn-secondary" onclick="obAlerts()">Actualiser</button>');
    try {
        const d = await api('/admin/api/activity/alerts');
        OB.config = d.config || {};
        const now = Date.now() / 1000;
        const active = (d.active || []).map((a) => ({ ...a, ts: a.ts || now, active: true }));
        const history = (d.history || []).map((a) => ({ ...a, active: false }));
        OB.alerts = active.concat(history);
        const section = (title, items, offset) => `<div class="act-card">
            <div class="act-card-h">${title} (${items.length})</div>
            ${items.length
                ? items.map((a, i) => obAlertRow(a, offset + i)).join('')
                : '<div class="act-empty">Aucune alerte.</div>'}
        </div>`;
        const c = OB.config;
        const fields = OB_THRESHOLDS.map(([k, label, kind, min, max]) => `
            <div class="ob-field"><label for="ob-th-${k}">${label}</label>
            <input class="act-input" id="ob-th-${k}" type="number" step="${kind === 'float' ? 'any' : '1'}" min="${min}" max="${max}" value="${c[k] != null ? c[k] : ''}"></div>`).join('');
        const form = `<details class="ob-fold">
            <summary>Seuils & intervalle</summary>
            <div class="ob-form">${fields}</div>
            <div class="ob-actions">
                <button class="btn btn-primary btn-sm" onclick="obSaveThresholds()">Enregistrer</button>
                <button class="btn btn-secondary btn-sm" onclick="obAlerts()">Annuler</button>
                <span class="ob-hint">Contrôle toutes les ${c.interval_s || 60} s · anti-répétition ${c.cooldown_min || 60} min</span>
            </div>
        </details>`;
        obBody().innerHTML = section('Actives', active, 0)
            + section('Historique', history, active.length)
            + form;
    } catch (e) {
        obError(e);
    }
}

async function obSaveThresholds() {
    const payload = {};
    for (const [k, , kind] of OB_THRESHOLDS) {
        const input = $('#ob-th-' + k);
        if (!input || input.value === '') continue;
        const v = kind === 'int' ? parseInt(input.value, 10) : parseFloat(input.value);
        if (!Number.isFinite(v)) continue;
        payload[k] = v;
    }
    if (!Object.keys(payload).length) {
        toast('Aucun seuil à enregistrer', 'error');
        return;
    }
    try {
        await api('/admin/settings', { method: 'POST', body: JSON.stringify({ alerts: payload }) });
        await obAlerts();
        toast('Seuils enregistrés', 'success');
    } catch (e) {
        toast('Enregistrement impossible : ' + (e.message || e), 'error');
        console.error('[observability.js]', e);
    }
}
