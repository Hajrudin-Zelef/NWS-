// ─── Navigation ───
function navigate(page) {
    const item = document.querySelector(`.nav-item[data-page="${page}"]`);
    if (item) item.click();
}

function openSettingsModal() {
    const modal = document.getElementById('settings-modal');
    if (!modal) return;
    if (typeof settingsBackToMenu === 'function') settingsBackToMenu();
    if (typeof renderSettingsMenu === 'function') renderSettingsMenu();
    if (typeof loadSettings === 'function') loadSettings();
    if (typeof modal.showModal === 'function') modal.showModal();
    else modal.setAttribute('open', '');
    const close = document.getElementById('settings-modal-x');
    if (close) close.focus();
}

function closeSettingsModal() {
    const modal = document.getElementById('settings-modal');
    if (modal && modal.open) modal.close();
}

(function bindSettingsModal() {
    const modal = document.getElementById('settings-modal');
    if (!modal) return;
    modal.addEventListener('click', (event) => {
        if (event.target === modal) closeSettingsModal();
    });
})();

function initNavigation() {
    $$('.nav-item').forEach(item => {
        item.addEventListener('click', () => {
            const page = item.dataset.page;
            if (!page) return; // lien non-nav (ex: Documentation)
            if ((page === 'deepsearch' || page === 'corpus')
                && typeof premiumIsLicensed === 'function' && !premiumIsLicensed()) {
                if (typeof openPremium === 'function') openPremium('license');
                if (window.innerWidth <= 768) closeSidebar();
                return;
            }
            if (page === 'settings') {
                openSettingsModal();
                if (window.innerWidth <= 768) closeSidebar();
                return;
            }
            $$('.nav-item').forEach(n => n.classList.remove('active'));
            $$('.page').forEach(p => p.classList.remove('active'));
            item.classList.add('active');
            const pageEl = $(`#page-${page}`);
            if (pageEl) pageEl.classList.add('active');
            if (page === 'apikeys') {
                if (typeof renderAPIKeysForm === 'function') renderAPIKeysForm();
                if (typeof loadAPIKeys === 'function') loadAPIKeys();
                if (typeof initIcons === 'function') initIcons();
            }
            if (page === 'threads') loadActivityBasic();
            if (page === 'corpus') loadCorpus();
            if (page === 'deepsearch' && typeof dsInit === 'function') dsInit();
            if (page === 'logs') loadLogsBasic();
            if (page === 'metrics') { startMetricsPolling(); if (typeof obInit === 'function') obInit(); }
            if (page === 'clients') loadClients();
            if (page !== 'logs') stopLogs();
            if (page !== 'metrics') stopMetricsPolling();
            if (window.innerWidth <= 768) closeSidebar();
        });
    });
}

// ─── Mobile Sidebar ───
function toggleSidebar() {
    const sidebar = $('#sidebar');
    const backdrop = $('#sidebar-backdrop');
    sidebar.classList.toggle('open');
    backdrop.classList.toggle('active');
    document.body.style.overflow = sidebar.classList.contains('open') ? 'hidden' : '';
}

function closeSidebar() {
    const sidebar = $('#sidebar');
    const backdrop = $('#sidebar-backdrop');
    sidebar.classList.remove('open');
    backdrop.classList.remove('active');
    document.body.style.overflow = '';
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeSidebar();
});

window.addEventListener('resize', () => {
    if (window.innerWidth > 768) closeSidebar();
});

// ─── Auth Check ───
(async () => {
    try {
        const res = await fetch('/admin/api/auth/check');
        const data = await res.json();
        if (!data.authenticated) {
            window.location.href = '/admin/login.html';
        }
    } catch (e) {
        window.location.href = '/admin/login.html';
    }
})();

// ─── Load CSRF Token ───
(function() {
    const token = localStorage.getItem('csrf_token');
    if (token && typeof setCsrfToken === 'function') {
        setCsrfToken(token);
    }
})();

// ─── Logout ───
async function logout() {
    try {
        await api('/admin/api/logout', { method: 'POST' });
        window.location.href = '/admin/login.html';
    } catch (e) {
        window.location.href = '/admin/login.html';
    }
}

// ─── Init ───
initNavigation();
initIcons();

// Charge le dashboard en priorite (visible)
loadDashboardBasic();

// Apparence persistante : appliquee des l'ouverture du dashboard, pas seulement
// quand on visite les parametres.
(async () => {
    try {
        const data = await api('/admin/settings');
        if (typeof applyAppearance === 'function') applyAppearance(data.appearance || {});
    } catch (e) { /* non bloquant */ }
})();

// Charge les autres pages en differe (non visibles)
setTimeout(() => {
    if (typeof renderAPIKeysForm === 'function') renderAPIKeysForm();
    if (typeof loadAPIKeys === 'function') loadAPIKeys();
    if (typeof loadSources === 'function') loadSources();
}, 100);
setTimeout(() => { loadModels(); loadServiceStatus(); }, 200);
setTimeout(() => { loadClients(); }, 300);
