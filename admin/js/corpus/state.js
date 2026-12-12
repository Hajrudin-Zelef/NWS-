// ─── Corpus : état partagé et utilitaires ───

window.CorpusState = {
    status: null,
    collections: [],
    tab: 'overview',
    explorer: { page: 1, size: 50, total: 0, selected: null, sha: null, mode: 'view' },
    healthFilter: 'all',
    health: null,
    calibration: { filter: 'all', results: null },
};

function corpusApi(path, opts = {}) {
    return api(path, opts);
}

function corpusToast(message, kind = '') {
    if (typeof toast === 'function') {
        toast(message, kind || 'info', 4500);
        return;
    }
    console.log('[corpus]', message);
}

function formatNumber(value) {
    return new Intl.NumberFormat('fr-FR').format(value || 0);
}

function formatBytes(bytes) {
    if (!bytes) return '0 o';
    const units = ['o', 'Ko', 'Mo', 'Go'];
    const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
    const value = bytes / 1024 ** index;
    return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

function corpusDecode(value) {
    try {
        return decodeURIComponent(value);
    } catch {
        return value;
    }
}

function corpusPathUrl(path) {
    return path.split('/').map(encodeURIComponent).join('/');
}

function corpusAttr(value) {
    return escapeHtml(String(value == null ? '' : value)).replace(/"/g, '&quot;');
}

function corpusBadge(text, kind) {
    return `<span class="badge ${kind || 'badge-neutral'}">${escapeHtml(String(text))}</span>`;
}

function corpusInitIcons() {
    if (typeof initIcons === 'function') initIcons();
}

function corpusDetailMotion() {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return 'auto';
    return 'smooth';
}

// Mobile : le lecteur est sous la liste. Sur téléphone on l'ouvre dans un
// <dialog> natif (top layer) ; sur tablette on l'amène simplement à l'écran.
let _corpusModal = { panel: null, parent: null, next: null, pushed: false, fromHistory: false };

function corpusIsPhone() {
    return !!(window.matchMedia && window.matchMedia('(max-width: 700px)').matches);
}

function corpusModalTitle(panel) {
    const heading = panel && panel.querySelector ? panel.querySelector('.corpus-reader-title') : null;
    return heading && heading.textContent ? heading.textContent.trim() : 'Détail';
}

function corpusRevealDetail(panel) {
    if (!panel || !panel.closest) return;
    if (corpusIsPhone()) {
        corpusOpenDetailModal(panel);
        return;
    }
    panel.scrollTop = 0;
    if (window.matchMedia && window.matchMedia('(max-width: 1100px)').matches) {
        panel.scrollIntoView({ block: 'start', behavior: corpusDetailMotion() });
    }
}

function corpusOpenDetailModal(panel) {
    const modal = document.getElementById('corpus-modal');
    const body = document.getElementById('corpus-modal-body');
    const title = document.getElementById('corpus-modal-title');
    if (!modal || !body || !panel) return;
    if (title) title.textContent = corpusModalTitle(panel);
    if (_corpusModal.panel === panel) {
        if (!modal.open && typeof modal.showModal === 'function') modal.showModal();
        panel.scrollTop = 0;
        return;
    }
    if (!_corpusModal.panel) {
        _corpusModal = {
            panel,
            parent: panel.parentNode,
            next: panel.nextSibling,
            pushed: false,
            fromHistory: false,
        };
        body.appendChild(panel);
        document.body.classList.add('corpus-modal-open');
        if (typeof modal.showModal === 'function') modal.showModal();
        else modal.setAttribute('open', '');
        try {
            if (window.history && window.history.pushState) {
                window.history.pushState({ corpusModal: true }, '');
                _corpusModal.pushed = true;
            }
        } catch (error) { /* contexte sans history */ }
    }
    panel.scrollTop = 0;
    const close = modal.querySelector('.corpus-modal-x');
    if (close) close.focus();
    corpusInitIcons();
}

function corpusHasDirtyEditor() {
    const state = window.CorpusState && window.CorpusState.explorer;
    const editor = document.getElementById('cx-editor');
    return !!(state && state.mode === 'edit' && editor && editor.value !== state.content);
}

function corpusCloseDetail(fromHistory) {
    const modal = document.getElementById('corpus-modal');
    if (!modal || !modal.open) return;
    if (corpusHasDirtyEditor() && !window.confirm('Modifications non enregistrées. Fermer quand même ?')) return;
    _corpusModal.fromHistory = !!fromHistory;
    modal.close();
}

function corpusAfterModalClose() {
    const { panel, parent, next, pushed, fromHistory } = _corpusModal;
    if (panel && parent) {
        if (next && next.parentNode === parent) parent.insertBefore(panel, next);
        else parent.appendChild(panel);
    }
    document.body.classList.remove('corpus-modal-open');
    _corpusModal = { panel: null, parent: null, next: null, pushed: false, fromHistory: false };
    const row = document.querySelector('#page-premium-corpus .corpus-split tr.selected');
    if (row) {
        if (!row.hasAttribute('tabindex')) row.setAttribute('tabindex', '-1');
        row.focus();
    }
    if (pushed && !fromHistory && window.history && window.history.back) {
        window.history.back();
    }
}

// Échap : <dialog> gère la fermeture ; on intercepte seulement l'édition sale.
function corpusModalCancel(event) {
    if (corpusHasDirtyEditor() && !window.confirm('Modifications non enregistrées. Fermer quand même ?')) {
        event.preventDefault();
    }
}

function corpusModalBack(event) {
    const modal = document.getElementById('corpus-modal');
    if (!modal || !modal.open) return;
    if (corpusHasDirtyEditor() && !window.confirm('Modifications non enregistrées. Fermer quand même ?')) {
        if (window.history && window.history.pushState) window.history.pushState({ corpusModal: true }, '');
        _corpusModal.pushed = true;
        return;
    }
    _corpusModal.fromHistory = true;
    modal.close();
}

function corpusModalBind() {
    const modal = document.getElementById('corpus-modal');
    if (!modal || modal.dataset.bound) return;
    modal.dataset.bound = '1';
    modal.addEventListener('cancel', corpusModalCancel);
    modal.addEventListener('close', corpusAfterModalClose);
    modal.addEventListener('click', (event) => {
        if (event.target === modal) corpusCloseDetail();
    });
    window.addEventListener('popstate', corpusModalBack);
    window.addEventListener('resize', () => {
        if (_corpusModal.panel && !corpusIsPhone()) corpusCloseDetail(true);
    });
}

corpusModalBind();

function corpusDebounce(fn, delay) {
    let timer = null;
    return (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => fn(...args), delay);
    };
}

function corpusEmpty(message) {
    return `<div class="corpus-empty">${escapeHtml(message)}</div>`;
}

function corpusSeverityBadge(severity) {
    const map = { error: 'badge-danger', warn: 'badge-warning', info: 'badge-neutral' };
    return corpusBadge(severity, map[severity] || 'badge-neutral');
}

function corpusSplitBody(content) {
    const text = content || '';
    const match = text.match(/^---\s*\n[\s\S]*?\n---\s*\n/);
    return match ? text.slice(match[0].length) : text;
}

const CORPUS_DROP_TAGS = 'script,style,iframe,object,embed,link,meta,base,form,button,textarea,select,option,template';
const CORPUS_URL_ATTRS = ['href', 'src', 'xlink:href', 'action', 'formaction'];

// Sanitisation après parsing : on garde le Markdown (citations, code, tableaux)
// tout en neutralisant le HTML dangereux contenu dans un chunk.
function corpusSanitizeHtml(html) {
    if (typeof DOMParser === 'undefined') return escapeHtml(html || '');
    const doc = new DOMParser().parseFromString(html || '', 'text/html');
    doc.body.querySelectorAll(CORPUS_DROP_TAGS).forEach((node) => node.remove());
    doc.body.querySelectorAll('input').forEach((node) => {
        if ((node.getAttribute('type') || '').toLowerCase() !== 'checkbox') node.remove();
        else {
            node.setAttribute('disabled', '');
            node.removeAttribute('onclick');
        }
    });
    doc.body.querySelectorAll('*').forEach((node) => {
        [...node.attributes].forEach((attr) => {
            const name = attr.name.toLowerCase();
            if (name.startsWith('on') || name === 'srcdoc' || name === 'style' || name === 'srcset' || name === 'formaction') {
                node.removeAttribute(attr.name);
                return;
            }
            if (CORPUS_URL_ATTRS.includes(name) && /^\s*(javascript|vbscript|data:text\/html)/i.test(attr.value)) {
                node.removeAttribute(attr.name);
            }
        });
    });
    return doc.body.innerHTML;
}

function corpusSlug(text) {
    return String(text || '').toLowerCase()
        .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
        .slice(0, 60) || 'section';
}

function corpusFirstHeading(markdown) {
    const match = String(markdown || '').match(/^\s*#\s+(.+)$/m);
    return match ? match[1].trim() : '';
}

// Le titre est déjà affiché par l'en-tête du lecteur / du modal.
function corpusStripDuplicateTitle(root) {
    const first = root.querySelector('h1');
    if (first) first.remove();
}

// `## Metadata` + liste à puces -> fiche 2 colonnes (label / valeur + badge).
function corpusStructureMeta(root) {
    const heading = [...root.querySelectorAll('h1, h2, h3')]
        .find((node) => /^(metadata|m[ée]tadonn[ée]es)$/i.test(node.textContent.trim()));
    if (!heading) return;
    let list = heading.nextElementSibling;
    let hops = 0;
    while (list && list.tagName !== 'UL' && hops < 2) {
        list = list.nextElementSibling;
        hops += 1;
    }
    if (!list || list.tagName !== 'UL') return;
    const card = document.createElement('dl');
    card.className = 'md-meta';
    [...list.children].forEach((li) => {
        const strong = li.querySelector('strong');
        const anchor = li.querySelector('a[href]');
        let label = strong ? strong.textContent.replace(/[:\s]+$/, '').trim() : '';
        let value;
        if (strong) {
            value = li.textContent.replace(strong.textContent, '').replace(/^\s*[:\s]+/, '').trim();
        } else {
            const raw = li.textContent.trim();
            const colon = raw.indexOf(':');
            value = colon > 0 ? raw.slice(colon + 1).trim() : raw;
            if (colon > 0 && !label) label = raw.slice(0, colon).trim();
        }
        const dt = document.createElement('dt');
        dt.textContent = label || '—';
        const dd = document.createElement('dd');
        const status = value.match(/^(✅|⚠️|⛔|❌)\s*(.*)$/);
        if (status) {
            const kind = status[1] === '✅' ? 'ok' : status[1] === '⚠️' ? 'warn' : 'err';
            dd.innerHTML = `<span class="md-badge ${kind}">${status[1]} ${escapeHtml(status[2])}</span>`;
        } else if (anchor && /^https?:/i.test(anchor.getAttribute('href') || '')) {
            const link = document.createElement('a');
            link.href = anchor.getAttribute('href');
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = value || anchor.getAttribute('href');
            dd.appendChild(link);
        } else {
            dd.textContent = value || '—';
        }
        card.append(dt, dd);
    });
    heading.remove();
    list.replaceWith(card);
}

function corpusWrapTables(root) {
    root.querySelectorAll('table').forEach((table) => {
        const wrap = document.createElement('div');
        wrap.className = 'md-table-wrap';
        table.replaceWith(wrap);
        wrap.appendChild(table);
    });
}

function corpusExternalLinks(root) {
    root.querySelectorAll('a[href]').forEach((link) => {
        if (/^https?:/i.test(link.getAttribute('href') || '')) {
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
        }
    });
}

function corpusBuildToc(root) {
    const heads = [...root.querySelectorAll('h2, h3')];
    if (heads.length < 2) return;
    const box = document.createElement('details');
    box.className = 'md-toc';
    const summary = document.createElement('summary');
    summary.textContent = 'Sommaire';
    const list = document.createElement('ol');
    heads.forEach((heading, index) => {
        const id = 'md-' + corpusSlug(heading.textContent) + '-' + index;
        heading.id = id;
        const li = document.createElement('li');
        if (heading.tagName === 'H3') li.className = 'md-toc-3';
        const link = document.createElement('a');
        link.href = '#' + id;
        link.textContent = heading.textContent.trim();
        li.appendChild(link);
        list.appendChild(li);
    });
    box.append(summary, list);
    root.prepend(box);
}

function corpusRenderMarkdown(markdown) {
    const source = String(markdown || '');
    if (typeof marked === 'undefined') return `<pre>${escapeHtml(source)}</pre>`;
    return corpusSanitizeHtml(marked.parse(source, { gfm: true, breaks: false }));
}

// Rendu final : markdown sûr + titre dédupliqué + fiche métadonnées + sommaire.
function corpusRenderDocument(markdown) {
    const safe = corpusRenderMarkdown(markdown);
    if (typeof document === 'undefined') return safe;
    const root = document.createElement('div');
    root.innerHTML = safe;
    corpusStructureMeta(root);
    corpusStripDuplicateTitle(root);
    corpusWrapTables(root);
    corpusExternalLinks(root);
    corpusBuildToc(root);
    return root.innerHTML;
}

function corpusFillSelects(collections) {
    const options = '<option value="">Toutes</option>' + collections
        .map((c) => `<option value="${corpusAttr(c.corpus)}">${escapeHtml(c.corpus)} (${formatNumber(c.chunks)})</option>`)
        .join('');
    for (const id of ['cx-collection', 'cs-collection']) {
        const select = document.getElementById(id);
        if (!select) continue;
        const current = select.value;
        select.innerHTML = options;
        select.value = current;
    }
}

function corpusSwitchTab(name) {
    window.CorpusState.tab = name;
    document.querySelectorAll('#page-premium-corpus .corpus-tab').forEach((button) => {
        button.classList.toggle('active', button.dataset.corpusTab === name);
    });
    document.querySelectorAll('#page-premium-corpus .corpus-panel').forEach((panel) => {
        panel.classList.toggle('active', panel.id === 'corpus-panel-' + name);
    });
    if (name === 'collections') corpusLoadCollections();
    if (name === 'explorer') corpusExplorerLoad(window.CorpusState.explorer.page || 1);
    if (name === 'health' && window.CorpusState.health) corpusRenderHealth(window.CorpusState.health);
    corpusInitIcons();
}
