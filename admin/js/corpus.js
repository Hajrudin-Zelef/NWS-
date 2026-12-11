// ─── Corpus : orchestrateur (navigation, réindexation, raccourcis) ───

let _corpusListenersBound = false;

async function loadCorpus() {
    if (!_corpusListenersBound) {
        _corpusListenersBound = true;
        const filter = document.getElementById('cx-q');
        if (filter) {
            filter.addEventListener('keydown', (event) => {
                if (event.key === 'Enter') {
                    event.preventDefault();
                    corpusExplorerLoad(1);
                }
            });
            filter.addEventListener('input', corpusDebounce(() => corpusExplorerLoad(1), 450));
        }
        const query = document.getElementById('cs-q');
        if (query) {
            query.addEventListener('keydown', (event) => {
                if (event.key === 'Enter') {
                    event.preventDefault();
                    searchCorpus();
                } else if (event.key === 'Escape') {
                    query.value = '';
                    query.focus();
                }
            });
        }
    }

    corpusSwitchTab(window.CorpusState.tab || 'overview');
    await corpusLoadOverview();
    corpusRenderCalibration();
    corpusRenderSearchHistory();
    corpusInitIcons();
}

let _corpusRebuildRunning = false;
let _corpusRebuildTimer = null;

async function rebuildCorpus() {
    if (_corpusRebuildRunning) return;
    const button = document.getElementById('btn-corpus-rebuild');
    const status = document.getElementById('corpus-rebuild-status');
    const forceBox = document.getElementById('corpus-force');
    const force = Boolean(forceBox?.checked);
    if (!confirm(force
        ? 'Réindexer en relisant TOUS les chunks ? (environ 30 s sur le corpus complet)'
        : 'Réindexer le corpus (incrémental) ?')) return;

    _corpusRebuildRunning = true;
    if (button) button.disabled = true;
    if (forceBox) forceBox.disabled = true;
    const startedAt = Date.now();
    const tick = () => {
        if (!status) return;
        const seconds = Math.round((Date.now() - startedAt) / 1000);
        status.innerHTML = `<span class="corpus-spinner"></span>Réindexation ${force ? 'complète' : 'incrémentale'}… ${seconds} s`;
    };
    tick();
    _corpusRebuildTimer = setInterval(tick, 1000);

    try {
        const result = await corpusApi(`/admin/api/corpus/reindex?force=${force ? 'true' : 'false'}`, { method: 'POST' });
        if (result.ok) {
            const added = Number(result.added || 0);
            const updated = Number(result.updated || 0);
            const removed = Number(result.removed || 0);
            const seconds = result.seconds != null ? result.seconds : Math.round((Date.now() - startedAt) / 1000);
            if (status) {
                status.innerHTML = [
                    corpusBadge(`+${formatNumber(added)} ajouté${added > 1 ? 's' : ''}`, added ? 'badge-success' : 'badge-neutral'),
                    corpusBadge(`~${formatNumber(updated)} mis à jour`, updated ? 'badge-warning' : 'badge-neutral'),
                    corpusBadge(`−${formatNumber(removed)} retiré${removed > 1 ? 's' : ''}`, removed ? 'badge-danger' : 'badge-neutral'),
                    corpusBadge(`${formatNumber(result.chunks)} chunks`),
                    corpusBadge(`${seconds} s`),
                ].join(' ') + ` <span class="corpus-hint">${force ? 'complète' : 'incrémentale'}</span>`;
            }
            corpusToast('Index reconstruit.', 'success');
            await corpusLoadOverview();
            if (window.CorpusState.tab === 'explorer') corpusExplorerLoad(window.CorpusState.explorer.page);
            if (window.CorpusState.tab === 'collections') corpusLoadCollections();
        } else if (status) {
            status.innerHTML = corpusBadge('échec', 'badge-danger') + ' ' + escapeHtml(result.error || 'inconnu');
            corpusToast('Réindexation en échec.', 'error');
        }
    } catch (error) {
        if (status) status.innerHTML = corpusBadge('erreur', 'badge-danger') + ' ' + escapeHtml(error.message);
        corpusToast('Réindexation impossible : ' + error.message, 'error');
    } finally {
        clearInterval(_corpusRebuildTimer);
        _corpusRebuildTimer = null;
        _corpusRebuildRunning = false;
        if (button) button.disabled = false;
        if (forceBox) forceBox.disabled = false;
    }
}
