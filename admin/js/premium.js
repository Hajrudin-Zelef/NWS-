// ─── Premium : licence d'instance + module plein écran ───
// Tâche 6 : ⭐ Premium, activation, sidebar dédiée, RAG, verrouillage.

const PREMIUM_PAGE_IDS = {
    dashboard: 'page-premium-dashboard',
    logs: 'page-premium-logs',
    activity: 'page-premium-activity',
    deepsearch: 'page-premium-deepsearch',
    corpus: 'page-premium-corpus',
    sources: 'page-premium-sources',
    models: 'page-models',
    apikeys: 'page-premium-apikeys',
    license: 'page-premium-license',
};

let premiumState = { licensed: false, features: [], expires: null };
let _premiumMainPage = 'dashboard';

const PREMIUM_MODE_KEY = 'nws.premiumMode';
const PREMIUM_PAGE_KEY = 'nws.premiumPage';

function premiumStore(page) {
    try {
        sessionStorage.setItem(PREMIUM_MODE_KEY, '1');
        sessionStorage.setItem(PREMIUM_PAGE_KEY, page);
    } catch (e) {
        // sessionStorage indisponible (mode privé strict) : on continue sans persistance.
    }
}

function premiumClearStored() {
    try {
        sessionStorage.removeItem(PREMIUM_MODE_KEY);
        sessionStorage.removeItem(PREMIUM_PAGE_KEY);
    } catch (e) {
        // rien à faire
    }
}

function premiumGoFree(page) {
    document.body.classList.remove('premium-mode');
    premiumClearStored();
    if (typeof stopLogs === 'function') stopLogs();
    if (typeof actStopAuto === 'function') actStopAuto();
    $$('.premium-nav-item').forEach((item) => item.classList.remove('active'));
    if (typeof navigate === 'function') navigate(page);
}

function premiumIsLicensed() {
    return Boolean(premiumState && premiumState.licensed);
}

function premiumHas(feature) {
    return (premiumState.features || []).includes(feature);
}

async function premiumRefreshState() {
    try {
        const state = await api('/premium/license/status');
        premiumState = state || { licensed: false, features: [], expires: null };
    } catch (e) {
        premiumState = { licensed: false, features: [], expires: null };
    }
    applyPremiumState();
    return premiumState;
}

function applyPremiumState() {
    const locked = !premiumIsLicensed();
    document.body.classList.toggle('premium-locked', locked);

    const status = document.getElementById('premium-brand-status');
    if (status) status.textContent = premiumIsLicensed() ? 'Licence active' : 'Licence à activer';

    const notice = document.getElementById('premium-settings-notice');
    if (notice) notice.hidden = !locked;

    if (typeof lucide !== 'undefined') {
        const sidebar = document.getElementById('premium-sidebar');
        if (sidebar) lucide.createIcons({ nodes: [sidebar] });
    }
}

function premiumNavigate(page) {
    if (!premiumIsLicensed() && page !== 'license') page = 'license';
    const target = page === 'usage' ? 'deepsearch' : page;
    const pageId = PREMIUM_PAGE_IDS[target];
    if (!pageId) return;

    document.body.classList.add('premium-mode');
    premiumStore(page);
    $$('.page').forEach((p) => p.classList.remove('active'));
    const pageEl = document.getElementById(pageId);
    if (pageEl) pageEl.classList.add('active');

    $$('.premium-nav-item').forEach((item) => {
        item.classList.toggle('active', item.dataset.premiumPage === page);
    });

    if (target === 'dashboard' && typeof loadDashboard === 'function') loadDashboard();
    if (target === 'logs' && typeof startLogs === 'function') startLogs();
    if (target !== 'logs' && typeof stopLogs === 'function') stopLogs();
    if (target === 'activity' && typeof loadThreads === 'function') loadThreads();
    if (target !== 'activity' && typeof actStopAuto === 'function') actStopAuto();
    if (target === 'deepsearch' && typeof dsInit === 'function') dsInit();
    if (target === 'corpus' && typeof loadCorpus === 'function') loadCorpus();
    if (target === 'sources') premiumSourcesLoad();
    if (target === 'models' && typeof loadModels === 'function') loadModels();
    if (target === 'apikeys') {
        if (typeof renderAPIKeysForm === 'function') renderAPIKeysForm();
        if (typeof loadAPIKeys === 'function') loadAPIKeys();
    }
    if (target === 'license') premiumLoadLicense();
    if (page === 'usage' && typeof dsSwitchTab === 'function') dsSwitchTab('usage');
    if (typeof initIcons === 'function') initIcons();
}

function openPremium(page) {
    if (!document.body.classList.contains('premium-mode')) {
        const active = document.querySelector('.nav-item.active');
        _premiumMainPage = active?.dataset.page || 'dashboard';
    }
    document.body.classList.add('premium-mode');
    premiumNavigate(page || (premiumIsLicensed() ? 'dashboard' : 'license'));
    if (window.innerWidth <= 768 && typeof closeSidebar === 'function') closeSidebar();
}

function exitPremiumMode() {
    document.body.classList.remove('premium-mode');
    premiumClearStored();
    if (typeof stopLogs === 'function') stopLogs();
    if (typeof actStopAuto === 'function') actStopAuto();
    $$('.premium-nav-item').forEach((item) => item.classList.remove('active'));
    const back = premiumIsLicensed() ? _premiumMainPage : 'dashboard';
    if (typeof navigate === 'function') navigate(back);
    window.scrollTo({ top: 0, behavior: 'smooth' });
}

function premiumRenderStatus() {
    const box = document.getElementById('premium-license-status');
    if (!box) return;
    const state = premiumState || {};
    const features = state.features || [];
    const chips = features.length
        ? `<div class="premium-chips">${features.map((f) => `<span class="premium-chip">${escapeHtml(f)}</span>`).join('')}</div>`
        : '';
    box.className = 'premium-status ' + (state.licensed ? 'is-on' : 'is-off');
    box.innerHTML = `
        <span class="premium-status-dot"></span>
        <div>
            <strong>${state.licensed ? 'Licence active' : 'Aucune licence active'}</strong>
            <span>${state.licensed
                ? 'Les fonctions DeepSearch, Corpus et l’API RAG sont débloquées sur cette instance.'
                : 'Activez un passe nws-prem-… pour débloquer DeepSearch, Corpus et l’API RAG.'}</span>
            ${state.expires ? `<span class="premium-expiry">Expiration : ${escapeHtml(String(state.expires))}</span>` : ''}
            ${chips}
        </div>`;

    const form = document.getElementById('premium-activate-form');
    if (form) form.hidden = Boolean(state.licensed);
    const revoke = document.getElementById('premium-revoke');
    if (revoke) revoke.hidden = !state.licensed;
}

async function premiumLoadLicense() {
    await premiumRefreshState();
    premiumRenderStatus();
}

async function premiumActivate(event) {
    if (event) event.preventDefault();
    const input = document.getElementById('premium-key');
    const key = (input?.value || '').trim();
    if (!key) {
        toast('Collez un passe premium.', 'warning');
        input?.focus();
        return;
    }
    const button = document.getElementById('premium-activate-btn');
    if (button) button.disabled = true;
    try {
        await api('/premium/license/activate', {
            method: 'POST',
            body: JSON.stringify({ key }),
        });
        if (input) input.value = '';
        toast('Licence premium activée.', 'success');
        await premiumRefreshState();
        premiumRenderStatus();
        premiumNavigate('deepsearch');
    } catch (e) {
        toast(e.message || 'Activation impossible.', 'error');
    } finally {
        if (button) button.disabled = false;
    }
}

async function premiumRevoke() {
    if (!window.confirm('Révoquer la licence premium sur cette instance ?')) return;
    try {
        await api('/premium/license/revoke', { method: 'POST' });
        toast('Licence premium révoquée.', 'success');
        await premiumRefreshState();
        premiumRenderStatus();
        premiumNavigate('license');
    } catch (e) {
        toast(e.message || 'Révocation impossible.', 'error');
    }
}

function premiumSourceLogo(name) {
    return (typeof SOURCE_LOGOS !== 'undefined' && SOURCE_LOGOS[name])
        ? `<img class="source-logo" src="${SOURCE_LOGOS[name]}" alt="" loading="lazy">`
        : '';
}

function premiumSourceStateBadge(state) {
    const kind = state === 'ok' ? 'badge-success'
        : state === 'down' ? 'badge-danger'
            : state === 'degraded' ? 'badge-warning'
                : 'badge-neutral';
    return `<span class="badge ${kind}">${escapeHtml(state || 'unknown')}</span>`;
}

function premiumSourceKpi(label, value, sub) {
    return `<div class="act-kpi"><div><div class="act-kpi-l">${label}</div>` +
        `<div class="act-kpi-v">${value}</div>${sub || ''}</div></div>`;
}

function premiumSourceAgo(ts) {
    if (!ts) return '—';
    const ms = Number(ts) * 1000;
    if (!Number.isFinite(ms) || typeof timeAgo !== 'function') return '—';
    return timeAgo(ms);
}

function premiumSourceCounts(source) {
    const counts = source.counts || {};
    const ok = Number(counts.ok || 0);
    const empty = Number(counts.empty || 0);
    const err = Number(counts.error || 0);
    const total = ok + empty + err;
    return { ok, empty, err, total, rate: total ? Math.round(ok * 100 / total) : null };
}

function premiumSourceQuota(source) {
    if (source.quota == null) return 'illimité';
    const remaining = source.remaining == null ? source.quota : source.remaining;
    const used = Math.max(0, source.quota - remaining);
    return `${used} / ${source.quota} · reste ${remaining}`;
}

function premiumSourcePool(source, pools) {
    if (!source.pool_base) return '—';
    const pool = (pools || {})[source.pool_base];
    if (!pool) return source.pool_size == null ? '—' : String(source.pool_size);
    return `${pool.alive} / ${pool.total}`;
}

function premiumSourceWeight(source) {
    const raw = Number(source && source.priority);
    const priority = Number.isFinite(raw) ? raw : 50;
    return Math.max(1, Math.floor((priority - 50) / 5));
}

function premiumSourcesHistory() {
    premiumGoFree('metrics');
    if (typeof mtTab === 'function') mtTab('sources');
}

async function premiumSourcesLoad() {
    const list = document.getElementById('premium-sources-list');
    const banner = document.getElementById('premium-sources-banner');
    const kpis = document.getElementById('premium-sources-kpis');
    const poolsEl = document.getElementById('premium-sources-pools');
    const routingEl = document.getElementById('premium-sources-routing');
    if (list) list.innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
    if (poolsEl) poolsEl.innerHTML = '<div class="skeleton skeleton-text wide"></div>';
    if (routingEl) routingEl.innerHTML = '<div class="skeleton skeleton-text wide"></div>';
    try {
        const [data, router, pools] = await Promise.all([
            api('/admin/sources'),
            api('/admin/router').catch(() => ({})),
            api('/admin/sources/pools').catch(() => ({})),
        ]);
        const sources = data || [];
        const states = { ok: 0, degraded: 0, down: 0, unknown: 0 };
        sources.forEach((source) => {
            const state = source.state || 'unknown';
            states[state] = (states[state] || 0) + 1;
        });
        const paid = sources.filter((source) => source.requires_key || source.group === 'payant');
        const poolTotals = Object.values(pools || {}).reduce((acc, pool) => {
            acc.total += Number(pool.total || 0);
            acc.alive += Number(pool.alive || 0);
            return acc;
        }, { total: 0, alive: 0 });
        const nextPick = sources.find((source) => source.next);

        if (kpis) {
            kpis.innerHTML =
                premiumSourceKpi('Groupe actif', escapeHtml(router.active_group || '—'), '') +
                premiumSourceKpi('Sources saines', `${states.ok} / ${sources.length}`,
                    `<span class="act-delta">${states.degraded} dégradées · ${states.down} down · ${states.unknown} inconnues</span>`) +
                premiumSourceKpi('Payants', String(paid.length),
                    `<span class="act-delta">${Number(router.paid_used || 0)}${router.paid_cap ? ' / ' + router.paid_cap : ''} appels</span>`) +
                premiumSourceKpi('Pools de clés', `${poolTotals.alive} / ${poolTotals.total}`,
                    '<span class="act-delta">clés vivantes</span>') +
                premiumSourceKpi('Prochain tirage', nextPick ? escapeHtml(nextPick.name) : '—', '');
        }
        if (banner) {
            banner.textContent = `${sources.length} sources · ${states.ok} ok · ${states.degraded} dégradées · ${states.down} down · ${states.unknown} inconnues`;
        }

        if (list) {
            list.innerHTML = sources.length ? `<div class="act-wrap"><table class="act-table vm-table">
                <thead><tr>
                    <th>Source</th><th>État</th><th>Succès / erreurs</th><th>Latence</th>
                    <th>Quota</th><th>Pool</th><th>Canary</th><th>Dernière utilisation</th><th>Dernière erreur</th>
                </tr></thead>
                <tbody>${sources.map((source) => {
                    const counts = premiumSourceCounts(source);
                    const rate = counts.rate == null ? '' : ` <span class="act-delta">${counts.rate} %</span>`;
                    const lastError = source.last_error ? escapeHtml(source.last_error) : '';
                    return `<tr>
                        <td data-l="Source"><div class="toggle-name">
                            ${premiumSourceLogo(source.name)}
                            <span class="toggle-name-text">${escapeHtml(source.name)}</span>
                            <span class="badge badge-neutral">${escapeHtml(source.group || '—')}</span>
                            ${source.requires_key ? '<span class="badge badge-warning">clé</span>' : '<span class="badge badge-success">gratuit</span>'}
                            ${source.next ? '<span class="badge badge-neutral">prochain</span>' : ''}
                        </div></td>
                        <td data-l="État">${premiumSourceStateBadge(source.state)}</td>
                        <td data-l="Succès / erreurs">${counts.ok} ok · ${counts.empty} vides · ${counts.err} err${rate}</td>
                        <td data-l="Latence">${source.last_latency_ms == null ? '—' : source.last_latency_ms + ' ms'}</td>
                        <td data-l="Quota">${premiumSourceQuota(source)}</td>
                        <td data-l="Pool">${premiumSourcePool(source, pools)}</td>
                        <td data-l="Canary">${source.canary ? 'oui' : '—'}</td>
                        <td data-l="Dernière utilisation">${premiumSourceAgo(source.last_seen)}</td>
                        <td data-l="Dernière erreur" title="${lastError}">${lastError || '—'}</td>
                    </tr>`;
                }).join('')}</tbody>
            </table></div>` : '<div class="premium-empty">Aucune source enregistrée.</div>';
        }

        if (poolsEl) {
            const entries = Object.entries(pools || {});
            poolsEl.innerHTML = entries.length ? `<div class="act-wrap"><table class="act-table vm-table">
                <thead><tr><th>Provider</th><th>Clés</th><th>Vivantes</th><th>Détail</th></tr></thead>
                <tbody>${entries.map(([base, pool]) => {
                    const keys = (pool.keys || []).map((key) => {
                        const kind = key.state === 'alive' ? 'badge-success'
                            : key.state === 'dead' ? 'badge-danger' : 'badge-warning';
                        const until = key.until ? ` → ${new Date(key.until * 1000).toLocaleTimeString()}` : '';
                        return `<span class="badge ${kind}">${escapeHtml(key.masked)} · ${escapeHtml(key.state)}${until}</span>`;
                    }).join(' ') || '—';
                    return `<tr>
                        <td data-l="Provider">${escapeHtml(base.replace(/_API_KEY$/, ''))}</td>
                        <td data-l="Clés">${Number(pool.total || 0)}</td>
                        <td data-l="Vivantes">${Number(pool.alive || 0)}</td>
                        <td data-l="Détail">${keys}</td>
                    </tr>`;
                }).join('')}</tbody>
            </table></div>` : '<div class="premium-empty">Aucun pool de clés configuré.</div>';
        }

        if (routingEl) {
            const groups = router.groups || {};
            const names = Object.keys(groups);
            routingEl.innerHTML = names.length ? `<div class="act-wrap"><table class="act-table vm-table">
                <thead><tr><th>Groupe</th><th>Actif</th><th>Membres utilisables</th><th>Outils</th><th>Dernier usage</th><th>Prochain</th></tr></thead>
                <tbody>${names.map((group) => {
                    const info = groups[group] || {};
                    const active = router.active_group === group ? '<span class="badge badge-success">actif</span>' : '—';
                    const members = (info.members || []).map((tool) => {
                        const source = sources.find((item) => (item.name.endsWith('_search') ? item.name : item.name + '_search') === tool) || {};
                        return `<span class="badge badge-neutral">${escapeHtml(tool)} ×${premiumSourceWeight(source)}</span>`;
                    }).join(' ') || '—';
                    const last = info.last_used
                        ? `${escapeHtml(info.last_used.tool)} · ${premiumSourceAgo(info.last_used.at)}`
                        : '—';
                    const next = sources.find((source) => source.next && source.group === group);
                    return `<tr>
                        <td data-l="Groupe">${escapeHtml(group)}</td>
                        <td data-l="Actif">${active}</td>
                        <td data-l="Membres">${members}</td>
                        <td data-l="Outils">${(info.tools || []).length}</td>
                        <td data-l="Dernier usage">${last}</td>
                        <td data-l="Prochain">${next ? escapeHtml(next.name) : '—'}</td>
                    </tr>`;
                }).join('')}</tbody>
            </table></div>` : '<div class="premium-empty">Aucun groupe de routage.</div>';
        }

        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        if (banner) banner.textContent = 'Erreur : ' + e.message;
        if (list) list.innerHTML = '';
        if (poolsEl) poolsEl.innerHTML = '';
        if (routingEl) routingEl.innerHTML = '';
    }
}

// Initialisation : état de licence + restauration du mode Premium après refresh.
premiumRefreshState().then(() => {
    let stored = null;
    let page = 'dashboard';
    try {
        stored = sessionStorage.getItem(PREMIUM_MODE_KEY);
        page = sessionStorage.getItem(PREMIUM_PAGE_KEY) || 'dashboard';
    } catch (e) {
        stored = null;
    }
    if (!premiumIsLicensed()) {
        premiumClearStored();
        return;
    }
    if (stored === '1') {
        openPremium(page);
    }
});
