// ─── Premium : licence d'instance + module plein écran ───
// Tâche 6 : ⭐ Premium, activation, sidebar dédiée, RAG, verrouillage.

const PREMIUM_PAGE_IDS = {
    dashboard: 'page-premium-dashboard',
    logs: 'page-premium-logs',
    activity: 'page-premium-activity',
    deepsearch: 'page-deepsearch',
    corpus: 'page-corpus',
    rag: 'page-rag',
    sources: 'page-premium-sources',
    models: 'page-models',
    apikeys: 'page-apikeys',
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

    $$('.nav-item[data-page="deepsearch"], .nav-item[data-page="corpus"]').forEach((item) => {
        item.classList.toggle('premium-locked', locked);
        let badge = item.querySelector('.premium-lock');
        if (locked && !badge) {
            badge = document.createElement('span');
            badge.className = 'badge badge-warning premium-lock';
            badge.textContent = 'Premium';
            item.appendChild(badge);
        } else if (!locked && badge) {
            badge.remove();
        }
    });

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
    if (target === 'rag') ragLoad();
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
                ? 'Les fonctions DeepSearch, Corpus et RAG sont débloquées sur cette instance.'
                : 'Activez un passe nws-prem-… pour débloquer DeepSearch, Corpus et RAG.'}</span>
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

async function premiumSourcesLoad() {
    const list = document.getElementById('premium-sources-list');
    const banner = document.getElementById('premium-sources-banner');
    if (list) {
        list.innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
    }
    try {
        const [data, router] = await Promise.all([
            api('/admin/sources'),
            api('/admin/router').catch(() => ({})),
        ]);
        const paid = (data || []).filter((source) => source.requires_key || source.group === 'payant');
        if (banner) {
            const cap = Number(router.paid_cap || 0);
            const used = Number(router.paid_used || 0);
            banner.textContent = `${paid.length} provider(s) payant(s) · ${used}${cap ? ' / ' + cap : ''} appels payants · groupe actif ${router.active_group || '—'}`;
        }
        if (!list) return;
        if (!paid.length) {
            list.innerHTML = '<div class="premium-empty">Aucun provider payant configuré.</div>';
            return;
        }
        list.innerHTML = paid.map((source) => `
            <div class="toggle-row">
                <div class="toggle-info">
                    <div class="toggle-name">
                        ${escapeHtml(source.name)}
                        ${typeof sourceBadges === 'function' ? sourceBadges(source) : ''}
                    </div>
                    <div class="toggle-desc">${escapeHtml(source.description || '')}</div>
                    <div class="toggle-desc">${typeof sourceMeta === 'function' ? sourceMeta(source) : ''}</div>
                    <div class="toggle-desc test-result" id="testres-${escapeHtml(source.name)}"></div>
                </div>
                <button class="btn btn-sm btn-ghost" title="Tester" onclick="testSource('${escapeHtml(source.name)}', this)">▶</button>
                <div class="toggle ${source.enabled ? 'on' : ''}" onclick="toggleSource('${escapeHtml(source.name)}', this)" role="switch" aria-checked="${source.enabled}" tabindex="0"></div>
            </div>`).join('');
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        if (banner) banner.textContent = 'Erreur : ' + e.message;
        if (list) list.innerHTML = '';
    }
}

async function ragLoad() {
    const version = document.getElementById('rag-version');
    const meta = document.getElementById('rag-meta');
    const select = document.getElementById('rag-collection');
    try {
        const [status, collections] = await Promise.all([
            api('/admin/api/corpus/stats'),
            api('/admin/api/corpus/collections'),
        ]);
        if (version) version.textContent = status?.corpusVersion || '—';
        if (meta) {
            meta.textContent = `${status?.chunks ?? 0} chunks · index ${status?.corpusVersion || 'inconnu'}`;
        }
        if (select) {
            const current = select.value;
            const items = collections?.collections || [];
            select.innerHTML = '<option value="">Tous les corpus</option>' + items.map((item) => {
                const name = item.corpus || item.name || '';
                const count = item.chunks ?? item.count ?? '';
                return `<option value="${escapeHtml(name)}">${escapeHtml(name)}${count !== '' ? ` (${count})` : ''}</option>`;
            }).join('');
            select.value = current;
        }
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        if (meta) meta.textContent = 'Index corpus indisponible : ' + e.message;
    }
}

async function ragSearch(event) {
    if (event) event.preventDefault();
    const input = document.getElementById('rag-query');
    const query = (input?.value || '').trim();
    if (!query) {
        input?.focus();
        return;
    }
    const results = document.getElementById('rag-results');
    const meta = document.getElementById('rag-meta');
    if (results) results.innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
    const params = new URLSearchParams({
        q: query,
        limit: String(Number(document.getElementById('rag-limit')?.value) || 5),
    });
    const collection = document.getElementById('rag-collection')?.value;
    if (collection) params.set('collection', collection);
    const started = performance.now();
    try {
        const data = await api('/admin/api/corpus/search?' + params.toString());
        const ms = Math.round(performance.now() - started);
        if (meta) {
            meta.textContent = `${data.hits?.length || 0} résultat(s) · BM25 ${data.bm25Top ?? 0} · ${ms} ms`;
        }
        const hits = data.hits || [];
        if (!results) return;
        if (!hits.length) {
            results.innerHTML = '<div class="premium-empty">Aucun chunk ne couvre cette requête.</div>';
            return;
        }
        results.innerHTML = hits.map((hit, index) => `
            <article class="premium-hit">
                <span class="premium-hit-index">${index + 1}</span>
                <div class="premium-hit-body">
                    <div class="premium-hit-title">${escapeHtml(hit.title || hit.path || 'Sans titre')}</div>
                    <div class="premium-hit-snippet">${escapeHtml(hit.snippet || '')}</div>
                    <div class="premium-hit-path">${escapeHtml(hit.path || '')}</div>
                </div>
                ${hit.corpus ? `<span class="badge badge-neutral">${escapeHtml(hit.corpus)}</span>` : ''}
            </article>`).join('');
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        if (meta) meta.textContent = 'Recherche impossible : ' + e.message;
        if (results) results.innerHTML = '';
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
