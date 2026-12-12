// Dashboard gratuit — santé opérationnelle (sans analytique LLM).
// Le Dashboard Premium (dashboard.js) garde tokens, coûts, modèles, tendances.

const DASH_BASIC = { timer: null, data: null };

async function loadDashboardBasic() {
    const root = document.getElementById('dash-basic-root');
    if (!root) return;
    const [h, t, o, s] = await Promise.allSettled([
        api('/health'),
        api('/threads'),
        api('/admin/api/activity/overview?range=24h'),
        api('/admin/api/system/health'),
    ]);
    const health = h.status === 'fulfilled' ? h.value : null;
    DASH_BASIC.data = {
        health,
        threads: t.status === 'fulfilled' && Array.isArray(t.value) ? t.value : [],
        overview: o.status === 'fulfilled' ? o.value : null,
        system: s.status === 'fulfilled' ? s.value : null,
    };

    const online = !!health && health.status === 'ok';
    const dot = document.getElementById('server-dot');
    if (dot) {
        dot.style.background = online ? 'var(--success)' : 'var(--danger)';
        dot.style.boxShadow = `0 0 8px ${online ? 'var(--success)' : 'var(--danger)'}`;
    }
    const statusText = document.getElementById('server-status-text');
    if (statusText) statusText.textContent = !health ? 'Hors ligne' : (online ? 'En ligne' : 'Erreur');

    renderDashboardBasic();

    if (!DASH_BASIC.timer) {
        DASH_BASIC.timer = setInterval(() => {
            const page = document.getElementById('page-dashboard');
            if (page && page.classList.contains('active') && !document.hidden) {
                loadDashboardBasic();
            }
        }, 30000);
    }
}

function renderDashboardBasic() {
    const root = document.getElementById('dash-basic-root');
    const data = DASH_BASIC.data;
    if (!root || !data) return;

    const health = data.health || {};
    const online = health.status === 'ok';
    const overview = data.overview || {};
    const kpi = overview.kpi || {};
    const requests = Number(kpi.requests || 0);
    const errors = Number(kpi.err5xx ?? kpi.errors ?? 0);
    const okRate = requests ? Number((100 - (errors * 100) / requests).toFixed(1)) : (online ? 100 : 0);
    const threads = data.threads.length;
    const dbOk = health.db === 'ok';

    const status = `
        <div class="act-card">
            <div class="act-card-h">État du service</div>
            <div style="display:flex;gap:var(--sp-2);flex-wrap:wrap;align-items:center">
                <span class="badge ${online ? 'badge-success' : 'badge-danger'}">${online ? 'En ligne' : 'Hors ligne'}</span>
                <span class="badge ${dbOk ? 'badge-success' : 'badge-warning'}">Base ${escapeHtml(health.db || '?')}</span>
                <span class="badge badge-neutral">v${escapeHtml(health.version || '—')}</span>
                <span class="badge badge-neutral">Données : 24 h</span>
            </div>
            <div class="premium-meta" style="margin-top:var(--sp-3)">
                Vue opérationnelle gratuite. Tokens, coûts, modèles et tendances sont dans
                <b>Dashboard Premium</b>.
            </div>
        </div>`;

    const kpis = [
        actKpi('Requêtes (24 h)', actN(requests), '<span class="act-delta">volume</span>', null, null),
        actKpi('Erreurs 5xx', String(errors), `<span class="act-delta">${errors ? 'à surveiller' : 'aucune erreur'}</span>`, null, errors ? 'var(--act-err)' : null),
        actKpi('Taux de succès', actPct(okRate) + '%', '<span class="act-delta">hors 4xx</span>', null, null),
        actKpi('Conversations', String(threads), '<span class="act-delta">threads</span>', null, null),
    ].join('');

    const healthStrip = typeof dashHealthStrip === 'function' ? dashHealthStrip(data.system) : '';
    const links = `
        <div class="act-card">
            <div class="act-card-h">Explorer</div>
            <div style="display:flex;gap:var(--sp-2);flex-wrap:wrap">
                <button class="act-select" onclick="navigate('threads')">Activité API</button>
                <button class="act-select" onclick="navigate('logs')">Logs</button>
                <button class="act-select" onclick="openPremium('metrics')">Santé serveur</button>
                <button class="act-select" onclick="navigate('chat')">Chat</button>
            </div>
        </div>`;

    root.innerHTML = status + `<div class="act-kpis">${kpis}</div>` + healthStrip + links;
    if (typeof initIcons === 'function') initIcons();
}
