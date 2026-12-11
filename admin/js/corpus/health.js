// ─── Corpus : santé / qualité ───

const CORPUS_VERIFY_KEY = 'websearch.corpus.verify';

function corpusRememberVerify(report) {
    try {
        const counts = report.counts || {};
        localStorage.setItem(CORPUS_VERIFY_KEY, JSON.stringify({
            ok: Boolean(report.ok),
            counts: {
                error: counts.error || 0,
                warn: counts.warn || 0,
                info: counts.info || 0,
            },
            checked: report.checked || 0,
            at: Date.now(),
        }));
    } catch {
        // stockage plein : le bandeau restera "non vérifié"
    }
}

async function corpusRunVerify() {
    const button = document.getElementById('btn-corpus-verify');
    if (button) button.disabled = true;
    corpusToast('Vérification en cours…');
    try {
        const report = await corpusApi('/admin/api/corpus/verify');
        window.CorpusState.health = report;
        corpusRememberVerify(report);
        corpusRenderHealth(report);
        if (typeof cvRenderStatus === 'function' && window.CorpusState.status) {
            cvRenderStatus(window.CorpusState.status);
        }
    } catch (error) {
        corpusToast('Vérification impossible : ' + error.message, 'error');
    } finally {
        if (button) button.disabled = false;
    }
}

async function corpusRunFix() {
    const button = document.getElementById('btn-corpus-fix');
    if (button) button.disabled = true;
    try {
        const report = await corpusApi('/admin/api/corpus/verify?fix=true', { method: 'POST', body: '{}' });
        window.CorpusState.health = report;
        corpusRememberVerify(report);
        corpusRenderHealth(report);
        corpusToast(`${report.fixed || 0} correction(s) appliquée(s).`, 'success');
        await corpusLoadOverview();
    } catch (error) {
        corpusToast('Correction impossible : ' + error.message, 'error');
    } finally {
        if (button) button.disabled = false;
    }
}

function corpusHealthFilter(kind) {
    window.CorpusState.healthFilter = kind;
    if (window.CorpusState.health) corpusRenderHealth(window.CorpusState.health);
}

function corpusRenderHealth(report) {
    const st = window.CorpusState;
    const badges = document.getElementById('ch-badges');
    const issuesNode = document.getElementById('ch-issues');
    const filtersNode = document.getElementById('ch-filters');
    if (!badges || !issuesNode) return;
    const counts = report.counts || {};
    if (!st.healthSeen) {
        st.healthFilter = counts.error ? 'error' : 'all';
        st.healthSeen = true;
    }
    const filter = st.healthFilter || 'all';

    badges.innerHTML = [
        report.ok ? corpusBadge('sain', 'badge-success') : corpusBadge('erreurs', 'badge-danger'),
        corpusBadge(formatNumber(report.checked || 0) + ' chunks vérifiés'),
    ].join('');

    if (filtersNode) {
        const total = (counts.error || 0) + (counts.warn || 0) + (counts.info || 0);
        const chips = [['all', 'Tout', total], ['error', 'Erreurs', counts.error || 0], ['warn', 'Alertes', counts.warn || 0], ['info', 'Infos', counts.info || 0]];
        filtersNode.innerHTML = chips.map(([k, label, n]) =>
            `<button class="ch-chip ${k}${filter === k ? ' active' : ''}" onclick="corpusHealthFilter('${k}')">${label}<span>${formatNumber(n)}</span></button>`
        ).join('');
    }

    const issues = (report.issues || []).filter((i) => filter === 'all' || i.severity === filter);
    if (!issues.length) {
        issuesNode.innerHTML = corpusEmpty(filter === 'all' ? 'Aucune anomalie détectée.' : 'Aucune anomalie pour ce filtre.');
        corpusInitIcons();
        return;
    }

    const rank = { error: 0, warn: 1, info: 2 };
    const map = new Map();
    for (const i of issues) {
        const k = i.kind || 'inconnu';
        if (!map.has(k)) map.set(k, { kind: k, sev: i.severity, items: [], fixable: 0 });
        const g = map.get(k);
        g.items.push(i);
        if (i.fixable) g.fixable++;
        if ((rank[i.severity] ?? 3) < (rank[g.sev] ?? 3)) g.sev = i.severity;
    }
    const groups = [...map.values()].sort((a, b) =>
        ((rank[a.sev] ?? 3) - (rank[b.sev] ?? 3)) || (b.items.length - a.items.length));

    issuesNode.innerHTML = groups.map((g) => `
        <details class="ch-group sev-${corpusAttr(g.sev)}" ${g.sev === 'error' ? 'open' : ''}>
            <summary>
                <span class="ch-kind">${escapeHtml(g.kind)}</span>
                <span class="ch-count">${formatNumber(g.items.length)}</span>
                ${corpusSeverityBadge(g.sev)}
                ${g.fixable ? corpusBadge(formatNumber(g.fixable) + ' réparables', 'badge-neutral') : ''}
                <i data-lucide="chevron-down" class="ch-chev"></i>
            </summary>
            <div class="ch-items">
                ${g.items.slice(0, 50).map((i) => `
                    <div class="ch-item">
                        <div class="ch-item-main">
                            <div class="path">${escapeHtml(i.path || '—')}</div>
                            ${i.detail ? `<div class="detail">${escapeHtml(i.detail)}</div>` : ''}
                        </div>
                        ${i.path ? `<button class="btn btn-ghost btn-sm" title="Ouvrir dans l'Explorateur" data-path="${corpusAttr(i.path)}" onclick="corpusOpenFromSearch(this.dataset.path)"><i data-lucide="arrow-right"></i></button>` : ''}
                    </div>`).join('')}
                ${g.items.length > 50 ? `<div class="ch-more">+ ${formatNumber(g.items.length - 50)} autres de ce type</div>` : ''}
            </div>
        </details>`).join('');
    corpusInitIcons();
}

// ─── Doublons (lecture seule) ───

async function corpusRunDuplicates() {
    const button = document.getElementById('btn-corpus-duplicates');
    const node = document.getElementById('ch-duplicates');
    if (!node) return;
    if (button) button.disabled = true;
    node.innerHTML = corpusEmpty('Analyse en cours… (quelques secondes)');
    try {
        const report = await corpusApi('/admin/api/corpus/duplicates');
        corpusRenderDuplicates(report);
    } catch (error) {
        node.innerHTML = corpusEmpty('Erreur : ' + error.message);
    } finally {
        if (button) button.disabled = false;
        corpusInitIcons();
    }
}

function corpusRenderDuplicates(report) {
    const node = document.getElementById('ch-duplicates');
    if (!node) return;
    if (!report.ok) {
        node.innerHTML = corpusEmpty('Analyse impossible : ' + (report.error || 'inconnue'));
        return;
    }
    const exact = report.exact || { groups: 0, duplicate_chunks: 0, savings_bytes: 0, items: [] };
    const near = report.near || { groups: 0, duplicate_chunks: 0, savings_bytes: 0, items: [] };
    const badges = [
        corpusBadge(`${formatNumber(report.chunks)} fiches analysées`),
        corpusBadge(`${formatNumber(exact.groups)} groupes exacts`, exact.groups ? 'badge-warning' : 'badge-success'),
        corpusBadge(`${formatNumber(near.groups)} groupes proches`, near.groups ? 'badge-warning' : 'badge-success'),
        corpusBadge(`${formatBytes((exact.savings_bytes || 0) + (near.savings_bytes || 0))} récupérables`),
    ].join('');
    const section = (title, data, kind) => {
        if (!data.items || !data.items.length) {
            return `<div class="corpus-label" style="margin-top:var(--sp-3)">${title}</div>
                <div class="corpus-hint">Aucun groupe détecté.</div>`;
        }
        return `<div class="corpus-label" style="margin-top:var(--sp-3)">${title} — ${formatNumber(data.duplicate_chunks)} fiche(s) en trop</div>` +
            data.items.slice(0, 30).map((item) => `
                <div class="corpus-issue" style="border-left-color:var(--border)">
                    <div style="min-width:0;flex:1">
                        <div style="display:flex;gap:var(--sp-2);flex-wrap:wrap;align-items:center">
                            ${corpusBadge(item.size + ' exemplaires', kind === 'exact' ? 'badge-warning' : 'badge-neutral')}
                            ${(item.collections || []).slice(0, 4).map((name) => corpusBadge(name)).join('')}
                        </div>
                        <div class="detail mono" style="margin-top:4px">${(item.paths || []).slice(0, 3).map(escapeHtml).join('<br>')}${item.paths && item.paths.length > 3 ? '<br>…' : ''}</div>
                    </div>
                    <button class="btn btn-ghost btn-sm" title="Ouvrir le premier exemplaire"
                        data-path="${corpusAttr((item.paths || [''])[0])}" onclick="corpusOpenFromSearch(this.dataset.path)">
                        <i data-lucide="arrow-right"></i>
                    </button>
                </div>`).join('');
    };
    const applyButton = exact.remove_count
        ? `<button class="btn btn-danger btn-sm" data-token="${corpusAttr(exact.token || '')}" onclick="corpusApplyDedup(this.dataset.token)">
                <i data-lucide="trash-2"></i> Supprimer ${formatNumber(exact.remove_count)} doublons exacts
            </button>`
        : '';
    node.innerHTML = `
        <div style="display:flex;gap:var(--sp-2);flex-wrap:wrap;margin-bottom:var(--sp-2);align-items:center">${badges}${applyButton}</div>
        <div class="corpus-hint">Seuil de proximité : Hamming ≤ ${report.near_threshold} sur 32 bits. Les quasi-doublons restent en revue manuelle ; seuls les exacts sont supprimables (tombstones réversibles).</div>
        ${section('Doublons exacts', exact, 'exact')}
        ${section('Quasi-doublons', near, 'near')}`;
    corpusInitIcons();
}


async function corpusApplyDedup(token) {
    if (!token) return;
    if (!confirm('Supprimer les doublons exacts ?\nUn exemplaire par groupe est conservé ; chaque suppression est un tombstone réversible.')) {
        return;
    }
    try {
        const result = await corpusApi('/admin/api/corpus/dedup/apply', {
            method: 'POST',
            body: JSON.stringify({ token }),
        });
        corpusToast(`${result.removed} doublon(s) supprimé(s).`, result.failed && result.failed.length ? 'error' : 'success');
        await corpusLoadOverview();
        await corpusRunDuplicates();
        if (window.CorpusState.tab === 'explorer') corpusExplorerLoad(window.CorpusState.explorer.page);
    } catch (error) {
        corpusToast('Suppression impossible : ' + error.message, 'error');
    }
}


// Vérification automatique à la première ouverture de l'onglet Santé
window.addEventListener('load', () => {
    const original = window.corpusSwitchTab;
    if (typeof original !== 'function') return;
    window.corpusSwitchTab = function (tab) {
        const result = original.apply(this, arguments);
        if (tab === 'health' && !window.CorpusState.health) corpusRunVerify();
        return result;
    };
});
