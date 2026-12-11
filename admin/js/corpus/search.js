// ─── Corpus : recherche + calibration ───

const CORPUS_CALIB = [
    { q: "Qu'est-ce que Kimi K3 et que vaut-il ?", expect: true },
    { q: 'vLLM ou SGLang : que choisir pour servir un LLM en 2026 ?', expect: true },
    { q: 'Nautobot 3.2 nouveautes', expect: true },
    { q: 'Configuration VLAN MikroTik', expect: true },
    { q: 'Quels sont les benchmarks marquants de 2026 ?', expect: true },
    { q: "Qu'est-ce que GLM-5.3 de Zhipu AI ?", expect: true },
    { q: 'Muse Spark : que vaut ce modele ?', expect: true },
    { q: 'Comment configurer un firewall FortiGate ?', expect: true },
    { q: "Que sait-on de GPT-6 Astra d'OpenAI ?", expect: true },
    { q: "CUDA, ROCm, PyTorch : comment s'y retrouver ?", expect: true },
    { q: 'recette de crepes bretonnes', expect: false },
    { q: "quel temps fait-il a Paris aujourd'hui", expect: false },
    { q: 'comment reparer un lave-vaisselle qui fuit', expect: false },
    { q: 'qui a gagne la coupe du monde 1998', expect: false },
    { q: 'meilleure playlist pour courir', expect: false },
    { q: 'prix du ticket de metro a Lyon', expect: false },
    { q: 'comment faire pousser des tomates', expect: false },
    { q: 'meilleur restaurant italien a Marseille', expect: false },
];

async function searchCorpus() {
    const input = document.getElementById('cs-q');
    const query = (input?.value || '').trim();
    if (!query) {
        input?.focus();
        return;
    }
    const button = document.getElementById('btn-corpus-search');
    if (button) button.disabled = true;
    document.getElementById('cs-results').innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
    document.getElementById('cs-badges').innerHTML = '';
    const started = performance.now();
    try {
        const params = new URLSearchParams({
            q: query,
            limit: String(Number(document.getElementById('cs-limit')?.value) || 3),
        });
        const collection = document.getElementById('cs-collection')?.value;
        if (collection) params.set('collection', collection);
        const data = await corpusApi('/admin/api/corpus/search?' + params.toString());
        const latency = Math.round(performance.now() - started);
        corpusRenderSearch(data, query, latency);
        corpusPushSearchHistory({ q: query, covered: Boolean(data.covered), ms: latency, at: Date.now() });
    } catch (error) {
        document.getElementById('cs-results').innerHTML = corpusEmpty('Erreur : ' + error.message);
    } finally {
        if (button) button.disabled = false;
        corpusInitIcons();
    }
}

function corpusRenderSearch(data, query, latency) {
    const terms = corpusSearchTerms(query);
    const badges = [];
    badges.push(data.covered
        ? corpusBadge('couvert', 'badge-success')
        : corpusBadge('non couvert', 'badge-warning'));
    badges.push(corpusBadge('BM25 ' + (data.bm25Top ?? 0)));
    badges.push(corpusBadge('rerank ' + (data.rerankTop != null ? data.rerankTop : '—')));
    badges.push(corpusBadge(latency + ' ms'));
    if (data.corpusVersion) badges.push(corpusBadge(data.corpusVersion));
    document.getElementById('cs-badges').innerHTML = badges.join('');

    const hits = data.hits || [];
    if (!hits.length) {
        document.getElementById('cs-results').innerHTML = corpusEmpty(
            'Le corpus ne couvre pas cette requête — le modèle répondrait avec sa connaissance propre.');
        return;
    }
    document.getElementById('cs-results').innerHTML = hits.map((hit, index) => `
        <div class="corpus-issue" style="border-left-color:var(--border)">
            <span class="badge badge-neutral">${index + 1}</span>
            <div style="min-width:0;flex:1">
                <div style="display:flex;gap:var(--sp-2);flex-wrap:wrap;align-items:center">
                    <strong>${corpusHighlight(hit.title || '', terms)}</strong>
                    ${corpusBadge(hit.corpus || '')}
                </div>
                <div class="detail">${corpusHighlight(hit.snippet || '', terms)}</div>
                <div class="detail mono" style="margin-top:4px">${escapeHtml(hit.path || '')}</div>
            </div>
            <button class="btn btn-ghost btn-sm" title="Ouvrir dans l'explorateur"
                data-path="${corpusAttr(hit.path || '')}" onclick="corpusOpenFromSearch(this.dataset.path)">
                <i data-lucide="arrow-right"></i>
            </button>
        </div>`).join('');
    corpusInitIcons();
}

function corpusOpenFromSearch(path) {
    window.CorpusState.explorer.page = 1;
    window.CorpusState.explorer.size = 50;
    corpusSwitchTab('explorer');
    corpusOpenChunk(path);
}

function corpusSearchTerms(query) {
    const stop = new Set(['le', 'la', 'les', 'un', 'une', 'des', 'de', 'du', 'et', 'ou', 'que',
        'qui', 'quoi', 'est', 'sont', 'qu', 'c', 's', 'n', 'd', 'l', 'a', 'en', 'dans', 'sur',
        'pour', 'par', 'avec', 'ce', 'cette', 'ces', 'il', 'elle', 'on', 'the', 'of', 'to', 'in',
        'quel', 'quelle', 'quels', 'quelles', 'comment', 'combien', 'pourquoi', 'quand',
        'fait', 'faire', 'peux', 'peut', 'veux', 'veut', 'dire', 'donner', 'sais', 'savoir',
        'connais', 'connaitre', 'parle', 'parler', 'explique', 'expliquer', 'merci', 'bonjour',
        'salut', 'stp', 'svp', 'aujourd', 'hui', 'hier', 'demain', 'j', 'm', 't']);
    return (query.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [])
        .filter((term) => term.length >= 2 && !stop.has(term))
        .slice(0, 8);
}

function corpusHighlight(text, terms) {
    let escaped = escapeHtml(text || '');
    if (!terms.length) return escaped;
    const pattern = terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    if (!pattern) return escaped;
    try {
        escaped = escaped.replace(new RegExp('(' + pattern + ')', 'gi'), '<mark>$1</mark>');
    } catch {
        // motif invalide : on rend le texte brut
    }
    return escaped;
}

// ─── Calibration ───

const CALIB_LAST_KEY = 'websearch.corpus.calib.last';
const CALIB_PREV_KEY = 'websearch.corpus.calib.prev';
let _calibStateLoaded = false;

function corpusReadCalibRun(key) {
    try {
        const raw = localStorage.getItem(key);
        const parsed = raw ? JSON.parse(raw) : null;
        return parsed && Array.isArray(parsed.results) ? parsed : null;
    } catch {
        return null;
    }
}

function corpusEnsureCalibState() {
    if (_calibStateLoaded) return;
    _calibStateLoaded = true;
    const calibration = window.CorpusState.calibration;
    calibration.last = corpusReadCalibRun(CALIB_LAST_KEY);
    calibration.prev = corpusReadCalibRun(CALIB_PREV_KEY);
    if (calibration.results == null && calibration.last) {
        calibration.results = calibration.last.results;
    }
}

function corpusCalibMean(values) {
    const list = values.filter((value) => typeof value === 'number' && Number.isFinite(value));
    if (!list.length) return 0;
    return list.reduce((sum, value) => sum + value, 0) / list.length;
}

function corpusCalibReason(result) {
    if (!result) return '';
    if (result.error) return 'erreur : ' + result.error;
    if (result.covered) return '';
    const status = window.CorpusState.status || {};
    if (!result.topTitle) {
        const minRatio = status.minRatio != null ? status.minRatio : '?';
        return `aucun document ancré (titre/mots-clés) ou ratio de termes < ${minRatio}`;
    }
    if (result.rerankTop != null && status.rerankMin != null && result.rerankTop < status.rerankMin) {
        return `rerank ${result.rerankTop} sous le seuil ${status.rerankMin}`;
    }
    return 'sous le seuil de couverture';
}

function corpusCalibDelta(current, previous) {
    if (previous == null || current == null) return '';
    if (!previous) return '<span class="cv-calib-delta muted">nouveau</span>';
    const pct = Math.round(((current - previous) / previous) * 100);
    if (!pct) return '<span class="cv-calib-delta muted">=</span>';
    const kind = pct < 0 ? 'bad' : 'ok';
    return `<span class="cv-calib-delta ${kind}">${pct > 0 ? '+' : ''}${pct} %</span>`;
}

function setCalibFilter(kind) {
    window.CorpusState.calibration.filter = kind;
    corpusRenderCalibration();
}

async function runCalibration() {
    const button = document.getElementById('btn-calib-all');
    if (button) button.disabled = true;
    const calibration = window.CorpusState.calibration;
    calibration.results = [];
    corpusRenderCalibration();
    for (const item of CORPUS_CALIB) {
        const started = performance.now();
        try {
            const params = new URLSearchParams({ q: item.q, limit: '1' });
            const data = await corpusApi('/admin/api/corpus/search?' + params.toString());
            const hit = (data.hits || [])[0] || null;
            calibration.results.push({
                q: item.q,
                expect: item.expect,
                covered: Boolean(data.covered),
                bm25Top: data.bm25Top ?? 0,
                rerankTop: data.rerankTop ?? null,
                topCorpus: hit ? hit.corpus || null : null,
                topTitle: hit ? hit.title || hit.path || null : null,
                ms: Math.round(performance.now() - started),
                at: Date.now(),
                error: null,
            });
        } catch (error) {
            calibration.results.push({
                q: item.q,
                expect: item.expect,
                covered: false,
                bm25Top: 0,
                rerankTop: null,
                topCorpus: null,
                topTitle: null,
                ms: Math.round(performance.now() - started),
                at: Date.now(),
                error: error.message,
            });
        }
        corpusRenderCalibration();
    }
    const results = calibration.results;
    const run = {
        at: Date.now(),
        conform: results.filter((result) => result.covered === result.expect).length,
        total: results.length,
        avgMs: Math.round(corpusCalibMean(results.map((result) => result.ms))),
        avgBm25: Number(corpusCalibMean(results.map((result) => result.bm25Top)).toFixed(2)),
        results,
    };
    calibration.prev = corpusReadCalibRun(CALIB_LAST_KEY);
    calibration.last = run;
    calibration.results = results;
    try {
        localStorage.setItem(CALIB_LAST_KEY, JSON.stringify(run));
        if (calibration.prev) localStorage.setItem(CALIB_PREV_KEY, JSON.stringify(calibration.prev));
    } catch {
        corpusToast('Calibration non enregistrée (stockage local plein).', 'error');
    }
    if (button) button.disabled = false;
    corpusRenderCalibration();
    if (typeof cvRenderStatus === 'function' && window.CorpusState.status) {
        cvRenderStatus(window.CorpusState.status);
    }
    corpusInitIcons();
}

function corpusExportCalibration() {
    corpusEnsureCalibState();
    const calibration = window.CorpusState.calibration;
    const last = calibration.last;
    if (!last) {
        corpusToast('Aucune calibration à exporter.', 'error');
        return;
    }
    const payload = {
        exportedAt: new Date().toISOString(),
        corpusVersion: (window.CorpusState.status || {}).corpusVersion || null,
        last,
        previous: calibration.prev || null,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const stamp = new Date(last.at).toISOString().slice(0, 16).replace(/[:T]/g, '-');
    link.href = url;
    link.download = `corpus-calibration-${stamp}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    corpusToast('Rapport de calibration exporté.', 'success');
}

function corpusRenderCalibration() {
    const list = document.getElementById('corpus-calib-list');
    const summary = document.getElementById('corpus-calib-summary');
    if (!list) return;
    corpusEnsureCalibState();
    const calibration = window.CorpusState.calibration;
    const items = CORPUS_CALIB.filter((item) => {
        if (calibration.filter === 'real') return item.expect;
        if (calibration.filter === 'off') return !item.expect;
        return true;
    });
    const results = calibration.results || [];
    const byQuery = new Map(results.map((result) => [result.q, result]));
    const previous = calibration.prev || null;
    const prevByQuery = new Map(((previous && previous.results) || []).map((result) => [result.q, result]));
    const conform = results.filter((result) => result.covered === result.expect).length;
    const regressions = results.filter((result) => {
        const before = prevByQuery.get(result.q);
        return before && before.covered === before.expect && result.covered !== result.expect;
    }).length;

    if (summary) {
        if (results.length) {
            const badges = [];
            const ok = conform === results.length;
            badges.push(corpusBadge(`${conform}/${results.length} conformes`, ok ? 'badge-success' : 'badge-warning'));
            if (regressions) badges.push(corpusBadge(`${regressions} régression${regressions > 1 ? 's' : ''}`, 'badge-danger'));
            badges.push(corpusBadge(`${Math.round(corpusCalibMean(results.map((result) => result.ms)))} ms moy.`));
            const measuredAt = results.length ? results[results.length - 1].at : null;
            badges.push(corpusBadge(measuredAt ? `run ${timeAgo(measuredAt)}` : 'run en mémoire'));
            summary.innerHTML = '<div class="cv-calib-summary">' + badges.join('') + '</div>' +
                `<div class="corpus-hint">${previous
                    ? `référence : run ${timeAgo(previous.at)} — les écarts de score sont calculés contre lui.`
                    : 'aucun run précédent à comparer : cette mesure servira de référence au prochain.'}</div>`;
        } else {
            summary.textContent = '18 requêtes de référence — vérifie que la porte tient après chaque mise à jour du corpus.';
        }
    }

    list.innerHTML = items.map((item) => {
        const result = byQuery.get(item.q);
        const before = prevByQuery.get(item.q);
        let badge = corpusBadge('non exécutée');
        let rowClass = '';
        if (result) {
            const good = result.covered === item.expect;
            const regressed = before && before.covered === before.expect && !good;
            badge = corpusBadge(
                regressed ? 'régression' : good ? 'conforme' : 'écart',
                regressed ? 'badge-danger' : good ? 'badge-success' : 'badge-warning');
            rowClass = good ? ' ok' : ' bad';
        }
        const reason = corpusCalibReason(result);
        const collectionChanged = Boolean(result && before && before.topCorpus && result.topCorpus !== before.topCorpus);
        return `
            <div class="corpus-issue cv-calib-row${rowClass}">
                <div style="min-width:0;flex:1">
                    <div class="cv-calib-q">${escapeHtml(item.q)}</div>
                    <div class="detail">attendu : ${item.expect ? 'couvert' : 'non couvert'}${result ? ' · obtenu : ' + (result.covered ? 'couvert' : 'non couvert') : ''}</div>
                    ${result ? `<div class="cv-calib-metrics">
                        <span>BM25 ${result.bm25Top}${corpusCalibDelta(result.bm25Top, before ? before.bm25Top : null)}</span>
                        <span>rerank ${result.rerankTop != null ? result.rerankTop : '—'}</span>
                        <span>${result.ms} ms</span>
                        <span class="${collectionChanged ? 'cv-calib-delta bad' : ''}" title="${corpusAttr(result.topTitle || '')}">${result.topCorpus ? escapeHtml(result.topCorpus) : 'aucun hit'}</span>
                    </div>` : ''}
                    ${reason ? `<div class="detail cv-calib-reason">${escapeHtml(reason)}</div>` : ''}
                </div>
                ${badge}
            </div>`;
    }).join('');
}


// ─── Historique de recherche (local) ───

const CORPUS_SEARCH_HISTORY_KEY = 'websearch.corpus.search.history';
const CORPUS_SEARCH_HISTORY_MAX = 20;

function corpusReadSearchHistory() {
    try {
        const raw = localStorage.getItem(CORPUS_SEARCH_HISTORY_KEY);
        const parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed : [];
    } catch {
        return [];
    }
}

function corpusPushSearchHistory(entry) {
    const history = corpusReadSearchHistory().filter((item) => item.q !== entry.q);
    history.unshift(entry);
    localStorage.setItem(CORPUS_SEARCH_HISTORY_KEY, JSON.stringify(history.slice(0, CORPUS_SEARCH_HISTORY_MAX)));
    corpusRenderSearchHistory();
}

function corpusRenderSearchHistory() {
    const node = document.getElementById('cs-history');
    if (!node) return;
    const history = corpusReadSearchHistory();
    if (!history.length) {
        node.innerHTML = corpusEmpty('Aucune recherche pour l\'instant.');
        return;
    }
    node.innerHTML = history.map((entry) => `
        <div class="corpus-issue" style="border-left-color:var(--border)">
            <div style="min-width:0;flex:1">
                <div class="path" style="cursor:pointer" data-query="${corpusAttr(entry.q)}"
                    onclick="corpusReplaySearch(this.dataset.query)">${escapeHtml(entry.q)}</div>
                <div class="detail">${timeAgo(entry.at)}${entry.ms ? ' · ' + entry.ms + ' ms' : ''}</div>
            </div>
            ${entry.covered ? corpusBadge('couvert', 'badge-success') : corpusBadge('non couvert', 'badge-warning')}
        </div>`).join('');
}

function corpusReplaySearch(query) {
    const input = document.getElementById('cs-q');
    if (input) input.value = query || '';
    searchCorpus();
}

function corpusClearSearchHistory() {
    localStorage.removeItem(CORPUS_SEARCH_HISTORY_KEY);
    corpusRenderSearchHistory();
}
