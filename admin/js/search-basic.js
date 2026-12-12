// Recherche web gratuite — résultats via /search, sans LLM ni corpus.
// DeepSearch Premium (deepsearch.js) garde corpus, réponse citée, historique, coûts.

const SRCH = { busy: false };

function srchEsc(value) {
    return typeof escapeHtml === 'function' ? escapeHtml(String(value ?? '')) : String(value ?? '');
}

function srchFavicon(url) {
    if (typeof _dsFavicon === 'function') return _dsFavicon(url);
    return '';
}

function searchBasicInit() {
    const q = document.getElementById('srch-q');
    if (q) setTimeout(() => q.focus(), 50);
}

function searchBasicSetEmpty(title, text) {
    const empty = document.getElementById('srch-empty');
    if (!empty) return;
    const h = empty.querySelector('h3');
    const p = empty.querySelector('p');
    if (h) h.textContent = title;
    if (p) p.textContent = text;
    empty.style.display = '';
}

async function searchBasicRun(event) {
    if (event) event.preventDefault();
    if (SRCH.busy) return;

    const q = (document.getElementById('srch-q')?.value || '').trim();
    const error = document.getElementById('srch-error');
    if (error) error.textContent = '';
    if (q.length < 2) {
        if (error) error.textContent = 'Question trop courte (2 caractères minimum).';
        return;
    }

    const limit = document.getElementById('srch-limit')?.value || '10';
    const range = document.getElementById('srch-range')?.value || '';
    const params = new URLSearchParams({ q, max_results: limit });
    if (range) params.set('time_range', range);

    const results = document.getElementById('srch-results');
    const meta = document.getElementById('srch-meta');
    const empty = document.getElementById('srch-empty');
    const loading = document.getElementById('srch-loading');
    const button = document.getElementById('srch-run');

    SRCH.busy = true;
    if (button) button.disabled = true;
    if (results) results.innerHTML = '';
    if (empty) empty.style.display = 'none';
    if (loading) loading.style.display = '';
    if (meta) meta.textContent = 'Recherche…';

    const started = performance.now();
    try {
        const data = await api('/search?' + params.toString());
        const sources = Array.isArray(data.sources) ? data.sources : [];
        const ms = Math.round(performance.now() - started);
        if (meta) {
            meta.textContent = `${data.count ?? sources.length} résultat(s) · ${ms} ms`
                + (data.truncated ? ' · tronqué' : '');
        }
        if (!sources.length) {
            searchBasicSetEmpty('Aucun résultat', 'Essayez d’autres mots-clés ou une période plus large.');
            return;
        }
        if (results) {
            results.innerHTML = sources.map((source, index) => {
                const url = source.url || '';
                const kind = source.type || 'web';
                const favicon = url
                    ? `<img class="ds-favicon" src="${srchEsc(srchFavicon(url))}" alt="" onerror="this.style.display='none'">`
                    : '<i data-lucide="link" class="ds-source-icon"></i>';
                return `
                    <article class="ds-source">
                        <div class="ds-source-id">${index + 1}</div>
                        <div class="ds-source-favicon">${favicon}</div>
                        <div class="ds-source-body">
                            <div class="ds-source-title">${srchEsc(source.title || url)}</div>
                            <div class="ds-source-meta">
                                <span class="ds-badge">${srchEsc(kind)}</span>
                                ${url ? `<a href="${srchEsc(url)}" target="_blank" rel="noopener noreferrer"><i data-lucide="external-link"></i> ouvrir</a>` : ''}
                            </div>
                            <div class="ds-source-snippet">${srchEsc(source.snippet || '')}</div>
                        </div>
                    </article>`;
            }).join('');
        }
        if (typeof initIcons === 'function') initIcons();
        else if (typeof _dsIcons === 'function') _dsIcons();
    } catch (e) {
        if (meta) meta.textContent = '';
        if (error) error.textContent = e.message || 'Recherche impossible.';
    } finally {
        SRCH.busy = false;
        if (button) button.disabled = false;
        if (loading) loading.style.display = 'none';
    }
}
