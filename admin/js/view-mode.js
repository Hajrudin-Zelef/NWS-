// Sélecteur de vue global par panneau : Miniatures / Détail / Liste.
// Le mode est mémorisé par panneau et appliqué via data-view sur la cible.

const VIEW_MODES = [
    { id: 'mini', label: 'Miniatures' },
    { id: 'detail', label: 'Détail' },
    { id: 'list', label: 'Liste' },
];

function viewModeRead(key) {
    try {
        return localStorage.getItem('nws.view.' + key) || '';
    } catch (e) {
        return '';
    }
}

function viewModeStore(key, mode) {
    try {
        localStorage.setItem('nws.view.' + key, mode);
    } catch (e) {
        // stockage indisponible : le choix reste valable pour la session courante.
    }
}

function viewModeApply(sw, mode) {
    const target = document.getElementById(sw.dataset.viewTarget || '');
    if (target) target.dataset.view = mode;
    sw.querySelectorAll('button[data-mode]').forEach((btn) => {
        const on = btn.dataset.mode === mode;
        btn.classList.toggle('on', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
}

function viewModeBind(sw) {
    if (sw.dataset.ready === '1') return;
    sw.dataset.ready = '1';
    const key = sw.dataset.viewKey;
    if (!key) return;
    const mode = viewModeRead(key) || sw.dataset.viewDefault || 'list';
    sw.innerHTML = VIEW_MODES.map((item) => (
        `<button type="button" data-mode="${item.id}" aria-pressed="false">${item.label}</button>`
    )).join('');
    sw.addEventListener('click', (event) => {
        const btn = event.target.closest('button[data-mode]');
        if (!btn) return;
        viewModeStore(key, btn.dataset.mode);
        viewModeApply(sw, btn.dataset.mode);
    });
    viewModeApply(sw, mode);
}

function viewModeInit(root = document) {
    root.querySelectorAll('.vm-switch[data-view-key]').forEach(viewModeBind);
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => viewModeInit());
} else {
    viewModeInit();
}

let viewModeQueued = false;
new MutationObserver(() => {
    if (viewModeQueued) return;
    viewModeQueued = true;
    setTimeout(() => {
        viewModeQueued = false;
        viewModeInit();
    }, 50);
}).observe(document.documentElement, { childList: true, subtree: true });
