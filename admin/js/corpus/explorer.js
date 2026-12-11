// ─── Corpus : explorateur + lecteur / éditeur ───

async function corpusExplorerLoad(page) {
    const state = window.CorpusState.explorer;
    state.page = Math.max(1, page || 1);
    const body = document.getElementById('cx-body');
    if (!body) return;
    body.innerHTML = Array.from({ length: 8 }).map(() => `<tr class="cx-skel"><td><div class="skeleton" style="height:14px;width:55%"></div><div class="skeleton" style="height:10px;width:85%;margin-top:8px"></div></td><td><div class="skeleton" style="height:18px;width:70px"></div></td><td><div class="skeleton" style="height:18px;width:46px"></div></td><td><div class="skeleton" style="height:12px;width:50px"></div></td></tr>`).join('');

    const params = new URLSearchParams({ page: String(state.page), size: String(state.size) });
    const domainInput = document.getElementById('cx-domain');
    const roleInput = document.getElementById('cx-role');
    // Un texte saisi à la main reprend la main sur le filtre « (vide) ».
    if (domainInput?.value.trim()) state.emptyDomain = false;
    if (roleInput?.value.trim()) state.emptyRole = false;
    const filters = {
        q: document.getElementById('cx-q')?.value.trim(),
        collection: document.getElementById('cx-collection')?.value,
        domain: state.emptyDomain ? '__none__' : domainInput?.value.trim(),
        role: state.emptyRole ? '__none__' : roleInput?.value.trim(),
        layer: document.getElementById('cx-layer')?.value,
    };
    for (const [key, value] of Object.entries(filters)) {
        if (value) params.set(key, value);
    }
    corpusRenderEmptyFilters();

    try {
        const data = await corpusApi('/admin/api/corpus/chunks?' + params.toString());
        state.total = data.total;
        const from = data.total ? (data.page - 1) * state.size + 1 : 0;
        const to = Math.min(data.total, data.page * state.size);
        document.getElementById('cx-count').textContent =
            `${formatNumber(from)}–${formatNumber(to)} sur ${formatNumber(data.total)} chunks`;
        document.getElementById('cx-page').textContent =
            `page ${data.page} / ${Math.max(1, Math.ceil(data.total / state.size))}`;
        document.getElementById('cx-prev').disabled = data.page <= 1;
        document.getElementById('cx-next').disabled = data.page * state.size >= data.total;

        if (!data.chunks.length) {
            body.innerHTML = `<tr><td colspan="4">${corpusEmpty('Aucun chunk ne correspond aux filtres.')}</td></tr>`;
            return;
        }
        body.innerHTML = data.chunks.map((chunk) => {
            const name = (chunk.path || '').split('/').pop();
            const layerKind = chunk.layer === 'override' ? 'badge-warning' : chunk.layer === 'add' ? 'badge-success' : 'badge-neutral';
            return `
            <tr data-path="${corpusAttr(chunk.path)}" class="${chunk.path === state.selected ? 'selected' : ''}"
                onclick="corpusOpenChunk(this.dataset.path)">
                <td class="cx-cell">
                    <div class="cx-title" title="${corpusAttr(chunk.title || '')}">${escapeHtml(chunk.title || name)}</div>
                    <div class="cx-path mono" title="${corpusAttr(chunk.path)}">${escapeHtml(chunk.path)}</div>
                </td>
                <td>${chunk.domain ? corpusBadge(chunk.domain) : '<span class="cx-missing">vide</span>'}</td>
                <td>${corpusBadge(chunk.layer, layerKind)}</td>
                <td class="mono">${formatBytes(chunk.body_len || 0)}</td>
            </tr>`;
        }).join('');
        corpusInitIcons();
    } catch (error) {
        body.innerHTML = `<tr><td colspan="4">${corpusEmpty('Erreur : ' + error.message)}</td></tr>`;
    }
}

function corpusExplorerPage(delta) {
    const state = window.CorpusState.explorer;
    const next = state.page + delta;
    if (next < 1) return;
    if (delta > 0 && (next - 1) * state.size >= state.total) return;
    corpusExplorerLoad(next);
}

function corpusExplorerReset() {
    const state = window.CorpusState.explorer;
    state.emptyDomain = false;
    state.emptyRole = false;
    for (const id of ['cx-q', 'cx-domain', 'cx-role']) {
        const input = document.getElementById(id);
        if (input) input.value = '';
    }
    for (const id of ['cx-collection', 'cx-layer']) {
        const select = document.getElementById(id);
        if (select) select.value = '';
    }
    corpusExplorerLoad(1);
}

function corpusRenderEmptyFilters() {
    const node = document.getElementById('cx-empty-filter');
    if (!node) return;
    const state = window.CorpusState.explorer;
    const chips = [];
    if (state.emptyDomain) chips.push(corpusEmptyFilterChip('domain', 'domaine'));
    if (state.emptyRole) chips.push(corpusEmptyFilterChip('role', 'rôle'));
    node.innerHTML = chips.join('');
    node.classList.toggle('hidden', chips.length === 0);
    corpusInitIcons();
}

function corpusEmptyFilterChip(key, label) {
    return `<span class="cx-empty-chip">Filtre : ${label} vide
        <button type="button" title="Retirer ce filtre" onclick="corpusClearEmptyFilter('${key}')">✕</button>
    </span>`;
}

function corpusClearEmptyFilter(key) {
    const state = window.CorpusState.explorer;
    if (key === 'domain') state.emptyDomain = false;
    if (key === 'role') state.emptyRole = false;
    corpusExplorerLoad(1);
}

async function corpusOpenChunk(path) {
    const state = window.CorpusState.explorer;
    const ed = document.getElementById('cx-editor');
    if (state.mode === 'edit' && ed && ed.value !== state.content && !confirm('Modifications non enregistrées. Quitter l\'édition ?')) return;
    state.selected = path;
    document.querySelectorAll('#cx-body tr').forEach((row) => {
        row.classList.toggle('selected', row.dataset.path === path);
    });
    try {
        const data = await corpusApi('/admin/api/corpus/chunks/' + corpusPathUrl(path));
        state.sha = data.sha256;
        state.content = data.content;
        state.mode = 'view';
        corpusRenderReader(data);
    } catch (error) {
        corpusToast('Lecture impossible : ' + error.message, 'error');
    }
}

function corpusRenderReader(data) {
    const panel = document.getElementById('cx-reader');
    if (!panel) return;
    const chunk = data.chunk || {};
    const front = data.frontmatter || {};
    const title = front.title || chunk.title || corpusFirstHeading(data.content) || data.path;
    const documentHtml = corpusRenderDocument(corpusSplitBody(data.content));
    panel.innerHTML = `
        <div class="corpus-reader-head">
            <div style="min-width:0">
                <div class="corpus-reader-title">${escapeHtml(title)}</div>
                <div class="corpus-hint mono">${escapeHtml(data.path)}</div>
            </div>
            ${corpusBadge(data.layer, data.layer === 'override' ? 'badge-warning' : data.layer === 'add' ? 'badge-success' : 'badge-neutral')}
        </div>
        <div class="corpus-reader-actions">
            <button class="btn btn-primary btn-sm" onclick="corpusEnterEdit()"><i data-lucide="pencil"></i> Éditer</button>
            <button class="btn btn-secondary btn-sm" onclick="corpusCopyText(this.dataset.value)" data-value="${corpusAttr(data.path)}"><i data-lucide="copy"></i> Copier le chemin</button>
            <button class="btn btn-secondary btn-sm" onclick="corpusRestoreChunk()" title="Annule un tombstone ou une surcharge"><i data-lucide="rotate-ccw"></i> Restaurer</button>
            <button class="btn btn-ghost btn-sm text-danger" onclick="corpusDeleteChunk()"><i data-lucide="trash-2"></i> Supprimer</button>
        </div>
        <div class="corpus-preview" id="cx-preview">${documentHtml}</div>
        <details class="corpus-fold">
            <summary>Informations techniques</summary>
            <dl class="corpus-kv">
                <dt>Corpus</dt><dd>${escapeHtml(chunk.corpus || '—')}</dd>
                <dt>Domaine</dt><dd>${corpusKv(front.domain)}</dd>
                <dt>Rôle</dt><dd>${corpusKv(front.role)}</dd>
                <dt>Section</dt><dd>${escapeHtml(front.section || '—')}</dd>
                <dt>Acteurs</dt><dd>${escapeHtml(front.actors || '—')}</dd>
                <dt>Source</dt><dd class="mono">${escapeHtml(front.source || '—')}</dd>
                <dt>Lignes</dt><dd class="mono">${(front.source_lines || []).join('–') || '—'}</dd>
                <dt>sha256</dt><dd class="mono">${escapeHtml(String(data.sha256 || '').slice(0, 16))}…</dd>
                <dt>Indexé</dt><dd>${data.indexed ? 'oui' : 'non'}</dd>
            </dl>
        </details>
        <details class="corpus-fold">
            <summary>Historique</summary>
            <div id="cx-history" class="corpus-hint">Chargement…</div>
        </details>`;
    corpusInitIcons();
    corpusLoadHistory(data.path);
    corpusRevealDetail(panel);
}

async function corpusLoadHistory(path) {
    const node = document.getElementById('cx-history');
    if (!node) return;
    try {
        const params = new URLSearchParams({ path, limit: '10' });
        const data = await corpusApi('/admin/api/corpus/history?' + params.toString());
        const entries = data.entries || [];
        if (!entries.length) {
            node.textContent = 'Aucune mutation enregistrée.';
            return;
        }
        node.innerHTML = entries.map((entry) => `
            <div style="display:flex;gap:var(--sp-2);align-items:center;justify-content:space-between;padding:3px 0">
                <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                    ${corpusBadge(entry.action)}
                    ${escapeHtml(timeAgo(new Date(entry.at).getTime()))}
                    ${entry.reason ? '· ' + escapeHtml(entry.reason) : ''}
                </span>
                <button class="btn btn-ghost btn-sm" title="Restaurer cet état"
                    data-entry="${corpusAttr(entry.id)}" onclick="corpusRestoreHistory(this.dataset.entry)">
                    <i data-lucide="undo-2"></i>
                </button>
            </div>`).join('');
        corpusInitIcons();
    } catch {
        node.textContent = 'Historique indisponible.';
    }
}

async function corpusRestoreHistory(entryId) {
    const state = window.CorpusState.explorer;
    if (!state.selected) return;
    if (!confirm('Restaurer l\'état précédant cette mutation ?')) return;
    try {
        await corpusApi('/admin/api/corpus/history/' + encodeURIComponent(entryId) + '/restore', {
            method: 'POST',
        });
        corpusToast('État restauré et réindexé.', 'success');
        await corpusOpenChunk(state.selected);
        await corpusLoadOverview();
        corpusExplorerLoad(state.page);
    } catch (error) {
        corpusToast('Restauration impossible : ' + error.message, 'error');
    }
}

function corpusEnterEdit() {
    const state = window.CorpusState.explorer;
    const preview = document.getElementById('cx-preview');
    if (!preview || state.content == null) return;
    state.mode = 'edit';
    preview.outerHTML = `
        <textarea class="corpus-textarea" id="cx-editor" spellcheck="false">${escapeHtml(state.content)}</textarea>
        <div class="corpus-reader-actions" style="margin-top:var(--sp-3)">
            <button class="btn btn-primary btn-sm" onclick="corpusSaveChunk()"><i data-lucide="save"></i> Enregistrer</button>
            <button class="btn btn-secondary btn-sm" onclick="corpusCancelEdit()">Annuler</button>
            <span class="corpus-hint">Ctrl+S pour enregistrer</span><span class="corpus-hint" id="cx-ed-meta" style="margin-left:auto"></span>
        </div>`;
    const editor = document.getElementById('cx-editor');
    editor.focus();
    const meta = document.getElementById('cx-ed-meta');
    const upd = () => {
        const dirty = editor.value !== state.content;
        meta.innerHTML = (dirty ? '<span class="cx-dirty">● modifié</span> · ' : '') + formatNumber(editor.value.split('\n').length) + ' lignes · ' + formatNumber(editor.value.length) + ' car.';
    };
    editor.addEventListener('input', upd);
    upd();
    editor.addEventListener('keydown', (event) => {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
            event.preventDefault();
            corpusSaveChunk();
        }
    });
    corpusInitIcons();
}

function corpusCancelEdit() {
    const state = window.CorpusState.explorer;
    if (state.selected) corpusOpenChunk(state.selected);
}

async function corpusSaveChunk() {
    const state = window.CorpusState.explorer;
    const editor = document.getElementById('cx-editor');
    if (!editor || !state.selected) return;
    const content = editor.value;
    if (!content.trim()) {
        corpusToast('Le contenu est vide.', 'error');
        return;
    }
    try {
        await corpusApi('/admin/api/corpus/chunks', {
            method: 'POST',
            body: JSON.stringify({ path: state.selected, content, sha256: state.sha || undefined }),
        });
        state.mode = 'view';
        corpusToast('Chunk enregistré et indexé.', 'success');
        await corpusOpenChunk(state.selected);
        await corpusLoadOverview();
        corpusExplorerLoad(state.page);
    } catch (error) {
        if (String(error.message).toLowerCase().includes('changé')) {
            state.mode = 'view';
            corpusToast('Conflit : le chunk a changé. Rechargement…', 'error');
            await corpusOpenChunk(state.selected);
        } else {
            corpusToast('Enregistrement impossible : ' + error.message, 'error');
        }
    }
}

async function corpusDeleteChunk() {
    const state = window.CorpusState.explorer;
    if (!state.selected) return;
    if (!confirm(`Supprimer ${state.selected} ?\nUn chunk de base reçoit un tombstone réversible ; un ajout est effacé.`)) return;
    try {
        const result = await corpusApi('/admin/api/corpus/chunks/' + corpusPathUrl(state.selected), {
            method: 'DELETE',
        });
        corpusToast(result.action === 'tombstone' ? 'Tombstone posé (réversible).' : 'Chunk supprimé.', 'success');
        corpusCloseDetail();
        document.getElementById('cx-reader').innerHTML = corpusEmpty('Chunk supprimé.');
        state.selected = null;
        state.sha = null;
        await corpusLoadOverview();
        corpusExplorerLoad(state.page);
    } catch (error) {
        corpusToast('Suppression impossible : ' + error.message, 'error');
    }
}

async function corpusRestoreChunk() {
    const state = window.CorpusState.explorer;
    if (!state.selected) return;
    try {
        const result = await corpusApi('/admin/api/corpus/chunks/' + corpusPathUrl(state.selected) + '/restore', {
            method: 'POST',
        });
        const labels = {
            untombstoned: 'Chunk restauré.',
            override_removed: 'Surcharge retirée (retour à la base).',
            history_restored: 'Fiche restaurée depuis l\'historique.',
        };
        corpusToast(labels[result.action] || 'Restauré.', 'success');
        await corpusOpenChunk(state.selected);
        await corpusLoadOverview();
        corpusExplorerLoad(state.page);
    } catch (error) {
        corpusToast('Restauration impossible : ' + error.message, 'error');
    }
}

async function corpusNewChunk() {
    const path = prompt('Chemin du nouveau chunk (ex : ma-collection/dossier/article.md)');
    if (!path) return;
    if (!path.endsWith('.md')) {
        corpusToast('Le chemin doit se terminer par .md', 'error');
        return;
    }
    const collection = path.split('/')[0];
    const id = path.replace(/\.md$/, '').replace(/[^a-zA-Z0-9/_-]+/g, '-');
    const template = `---
id: ${id}
title: ""
domain: ""
role: reference
task: reference
keywords: []
source: ""
source_lines: []
---

# Titre

`;
    const state = window.CorpusState.explorer;
    state.selected = path;
    state.sha = null;
    state.content = template;
    corpusRenderReader({
        path,
        layer: 'add',
        sha256: '',
        content: template,
        frontmatter: {},
        chunk: { corpus: collection, title: '' },
        indexed: false,
    });
    corpusEnterEdit();
}


function corpusKv(value) {
    return value ? escapeHtml(String(value)) : '<span class="cx-missing">non renseigné</span>';
}

(function corpusExplorerLive() {
    const run = corpusDebounce(() => corpusExplorerLoad(1), 350);
    document.addEventListener('input', (e) => {
        if (e.target.matches && e.target.matches('#cx-q,#cx-domain,#cx-role')) run();
    });
    document.addEventListener('change', (e) => {
        if (e.target.matches && e.target.matches('#cx-collection,#cx-layer')) corpusExplorerLoad(1);
    });
    document.addEventListener('keydown', (e) => {
        if (window.CorpusState.tab !== 'explorer') return;
        const tag = (e.target.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.ctrlKey || e.metaKey) return;
        const down = e.key === 'ArrowDown' || e.key === 'j';
        const up = e.key === 'ArrowUp' || e.key === 'k';
        if (!down && !up) return;
        const rows = [...document.querySelectorAll('#cx-body tr[data-path]')];
        if (!rows.length) return;
        e.preventDefault();
        let i = rows.findIndex((r) => r.classList.contains('selected'));
        i = down ? Math.min(rows.length - 1, i + 1) : Math.max(0, i - 1);
        rows[i].scrollIntoView({ block: 'nearest' });
        corpusOpenChunk(rows[i].dataset.path);
    });
})();
