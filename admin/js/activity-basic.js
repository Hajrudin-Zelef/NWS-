// Activité gratuite — santé opérationnelle sur 24 h.
// L'Activité Premium (activity.js) garde explorer, tendances, coûts, détail et export.

const ACTB = { timer: null, data: null, offset: 0, limit: 10 };

function actbEsc(v) {
    return typeof escapeHtml === 'function' ? escapeHtml(String(v ?? '')) : String(v ?? '');
}
function actbN(v) {
    if (typeof actN === 'function') return actN(v);
    return String(Math.round(Number(v) || 0));
}
function actbMs(v) {
    if (typeof actMs === 'function') return actMs(v);
    const ms = Number(v) || 0;
    return ms >= 1000 ? (ms / 1000).toFixed(1) + ' s' : Math.round(ms) + ' ms';
}
function actbPct(v) {
    if (typeof actPct === 'function') return actPct(v);
    const n = Number(v) || 0;
    return Number.isInteger(n) ? String(n) : n.toFixed(1);
}
function actbDate(ts) {
    if (!ts) return '—';
    const d = new Date(Number(ts) * 1000);
    if (Number.isNaN(d.getTime())) return String(ts).slice(11, 19);
    return d.toLocaleString('fr-FR', {
        day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
}
function actbPill(status) {
    if (typeof actPill === 'function') return actPill(status);
    const st = Number(status) || 0;
    return `<span class="act-pill ${st < 400 ? 'ok' : st < 500 ? 'warn' : 'err'}">${st}</span>`;
}

function activityBasicFilter() {
    clearTimeout(ACTB.timer);
    ACTB.offset = 0;
    ACTB.timer = setTimeout(() => loadActivityBasic(), 250);
}

function activityBasicStatus() {
    ACTB.offset = 0;
    loadActivityBasic();
}

function activityBasicPage(dir) {
    ACTB.offset = Math.max(0, ACTB.offset + dir * ACTB.limit);
    loadActivityBasic();
}

async function loadActivityBasic() {
    const kpis = document.getElementById('actb-kpis');
    const body = document.getElementById('actb-body');
    if (!kpis || !body) return;

    const status = document.getElementById('actb-status')?.value || '';
    const q = (document.getElementById('actb-search')?.value || '').trim();
    const logParams = new URLSearchParams({
        range: '24h', limit: String(ACTB.limit), offset: String(ACTB.offset), ai: '0',
    });
    if (status) logParams.set('status', status);
    if (q) logParams.set('q', q);

    try {
        const [overview, calls] = await Promise.all([
            api('/admin/api/activity/overview?range=24h&ai=0'),
            api('/admin/api/activity/logs?' + logParams.toString()),
        ]);
        ACTB.data = { overview, calls };
        const updated = document.getElementById('actb-updated');
        if (updated) {
            updated.textContent = 'Maj ' + new Date().toLocaleTimeString('fr-FR', {
                hour: '2-digit', minute: '2-digit', second: '2-digit',
            });
        }
        renderActivityBasic();
    } catch (e) {
        body.innerHTML = `<div class="act-empty">Erreur de chargement : ${actbEsc(e.message || e)}</div>`;
    }
    if (typeof initIcons === 'function') initIcons();
}

function actbKpi(label, value, sub, color) {
    const accent = color ? ` style="color:${color}"` : '';
    return `<div class="act-kpi"><div><div class="act-kpi-l">${actbEsc(label)}</div><div class="act-kpi-v"${accent}>${value}</div>${sub || ''}</div></div>`;
}

function renderActivityBasic() {
    const { overview, calls } = ACTB.data || {};
    const kpiBox = document.getElementById('actb-kpis');
    const chartBox = document.getElementById('actb-chart');
    const errorsBox = document.getElementById('actb-errors');
    const body = document.getElementById('actb-body');
    if (!kpiBox || !body) return;

    const o = overview || {};
    const k = o.kpi || {};
    const requests = Number(k.requests || 0);
    const errors = Number(k.errors || 0);
    const errorRate = Number(k.error_rate || 0);

    kpiBox.innerHTML = [
        actbKpi('Requêtes (24 h)', actbN(requests), '<span class="act-delta">volume</span>', null),
        actbKpi("Taux d'erreur", actbPct(errorRate) + '%',
            `<span class="act-delta">${errors} erreur(s)</span>`, errors ? 'var(--act-err)' : null),
        actbKpi('Latence p50', actbMs(k.p50), '<span class="act-delta">médiane</span>', null),
        actbKpi('Latence p95', actbMs(k.p95), '<span class="act-delta">95e centile</span>', null),
    ].join('');

    if (chartBox) {
        if (typeof actBars === 'function' && Array.isArray(o.buckets) && o.by_status) {
            const series = [
                { name: 'Succès', values: o.by_status.ok || [], color: '#22c55e' },
                { name: 'Erreurs', values: o.by_status.error || [], color: '#ef4444' },
            ];
            chartBox.innerHTML = actBars(o.buckets, o.bucket, series, actbN);
        } else {
            chartBox.innerHTML = '<div class="act-empty">Indisponible</div>';
        }
    }

    if (errorsBox) {
        const recent = Array.isArray(o.errors) ? o.errors.slice(0, 6) : [];
        errorsBox.innerHTML = recent.length ? recent.map((e) => `
            <div class="act-toprow">
                <span class="act-toprow-n">${actbPill(e.status)} ${actbEsc(e.route || '')}</span>
                <span class="act-toprow-m">${actbEsc(e.error || '')} · ${actbEsc(e.app || '')} · ${actbDate(e.ts)}</span>
            </div>`).join('') : '<div class="act-empty">Aucune erreur sur la période</div>';
    }

    const rows = Array.isArray(calls?.items) ? calls.items : [];
    const total = Number(calls?.total || rows.length);
    if (!rows.length) {
        body.innerHTML = '<div class="act-empty">Aucun appel sur la période.</div>';
        return;
    }
    const from = ACTB.offset + 1;
    const to = Math.min(ACTB.offset + ACTB.limit, total);
    body.innerHTML = `<div class="act-wrap"><table class="act-table vm-table">
        <thead><tr><th>Heure</th><th>Statut</th><th>Route</th><th>Application</th><th>Durée</th></tr></thead>
        <tbody>${rows.map((r) => `
            <tr>
                <td data-l="Heure" class="act-mut">${actbDate(r.ts)}</td>
                <td data-l="Statut">${actbPill(r.status)}</td>
                <td data-l="Route" class="act-mono">${actbEsc(r.method || '')} ${actbEsc(r.route || '')}</td>
                <td data-l="Application">${actbEsc(r.app || '—')}</td>
                <td data-l="Durée">${actbMs(r.duration_ms)}</td>
            </tr>`).join('')}</tbody>
    </table></div>
    <div class="act-pager">
        <span>${from}–${to} sur ${actbN(total)}</span>
        <span>
            <button class="btn btn-sm btn-secondary" ${ACTB.offset <= 0 ? 'disabled' : ''} onclick="activityBasicPage(-1)">Précédent</button>
            <button class="btn btn-sm btn-secondary" ${to >= total ? 'disabled' : ''} onclick="activityBasicPage(1)">Suivant</button>
        </span>
    </div>`;
}
