// Corpus gratuit — état de l'index et présentation de l'add-on.
// L'administration complète (collections, explorateur, recherche, santé, édition)
// est dans Corpus Premium (corpus.js).

function corpusbNum(value) {
    return typeof formatNumber === 'function'
        ? formatNumber(value)
        : Number(value || 0).toLocaleString('fr-FR');
}

function corpusbBytes(value) {
    if (typeof formatBytes === 'function') return formatBytes(value);
    const n = Number(value) || 0;
    if (n <= 0) return '—';
    const units = ['o', 'Ko', 'Mo', 'Go'];
    const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
    return (n / Math.pow(1024, i)).toFixed(i ? 1 : 0) + ' ' + units[i];
}

function corpusbSet(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
}

function corpusbBind() {
    const open = document.getElementById('corpusb-open');
    if (open && !open.dataset.bound) {
        open.dataset.bound = '1';
        open.addEventListener('click', () => {
            if (typeof openPremium === 'function') openPremium('corpus');
        });
    }
    const license = document.getElementById('corpusb-license');
    if (license && !license.dataset.bound) {
        license.dataset.bound = '1';
        license.addEventListener('click', () => {
            if (typeof openPremium === 'function') openPremium('license');
        });
    }
}

async function corpusBasicInit() {
    corpusbBind();
    const state = document.getElementById('corpusb-state');
    if (state) {
        state.textContent = 'Chargement…';
        state.className = 'cv-status-value';
    }
    try {
        const stats = await api('/admin/api/corpus/stats');
        const chunks = Number(stats.chunks || 0);
        const collections = Number(stats.collections ?? stats.corpora ?? 0);
        const installed = chunks > 0 || Boolean(stats.corpusVersion);

        if (state) {
            state.textContent = installed ? 'Corpus installé' : 'Aucun corpus';
            state.className = 'cv-status-value ' + (installed ? 'ok' : 'muted');
        }
        corpusbSet('corpusb-version', stats.corpusVersion || '—');
        corpusbSet('corpusb-chunks', corpusbNum(chunks));
        corpusbSet('corpusb-collections', corpusbNum(collections));
        corpusbSet('corpusb-size', corpusbBytes(stats.indexSizeBytes || 0));
        corpusbSet('corpusb-schema', stats.schemaVersion ? 'v' + stats.schemaVersion : '—');
        if (stats.lastBuild) {
            const date = new Date(Number(stats.lastBuild) * 1000);
            corpusbSet('corpusb-lastbuild', Number.isNaN(date.getTime())
                ? String(stats.lastBuild)
                : date.toLocaleString('fr-FR'));
        } else {
            corpusbSet('corpusb-lastbuild', '—');
        }

        const badge = document.getElementById('corpus-count');
        if (badge) badge.textContent = String(collections);

        const hint = document.getElementById('corpusb-hint');
        if (hint) {
            hint.textContent = installed
                ? 'Corpus installé. L’administration complète est disponible dans Corpus Premium.'
                : 'Aucun corpus installé. Le corpus est un add-on payant, non inclus dans le dépôt ou l’image.';
        }
    } catch (e) {
        if (state) {
            state.textContent = 'Indisponible';
            state.className = 'cv-status-value bad';
        }
        const hint = document.getElementById('corpusb-hint');
        if (hint) hint.textContent = e.message || 'Impossible de lire l’état du corpus.';
    }

    const licensed = typeof premiumIsLicensed === 'function' && premiumIsLicensed();
    const open = document.getElementById('corpusb-open');
    const license = document.getElementById('corpusb-license');
    if (open) open.style.display = licensed ? '' : 'none';
    if (license) license.style.display = licensed ? 'none' : '';

    if (typeof initIcons === 'function') initIcons();
}
