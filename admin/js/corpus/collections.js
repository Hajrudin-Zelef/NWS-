// ─── Corpus : collections ───

window.CorpusColUI = window.CorpusColUI || { q: '', sort: 'chunks', dir: -1, group: true, layer: '', collapsed: {}, selected: '' };

function corpusColPrefix(name) {
    const m = /^(.+?-\d{4,})-(.+)$/.exec(name || '');
    return m ? { group: m[1], short: m[2] } : { group: 'autres', short: name || '' };
}

function corpusColSet(key, value) {
    window.CorpusColUI[key] = value;
    corpusRenderCollections();
}

function corpusColSort(key) {
    const ui = window.CorpusColUI;
    if (ui.sort === key) ui.dir = -ui.dir;
    else { ui.sort = key; ui.dir = key === 'corpus' ? 1 : -1; }
    corpusRenderCollections();
}

function corpusColToggle(group) {
    const c = window.CorpusColUI.collapsed;
    c[group] = !c[group];
    corpusRenderCollections();
}

function corpusColSetup() {
    const body = document.getElementById('corpus-collections-body');
    const wrap = body && body.closest('.corpus-table-wrap');
    if (!wrap || wrap.parentElement.classList.contains('cc-left')) return;
    const left = document.createElement('div');
    left.className = 'cc-left';
    wrap.parentElement.insertBefore(left, wrap);
    left.appendChild(wrap);
    left.insertAdjacentHTML('afterbegin', `
        <div class="cc-toolbar">
            <div class="cc-search"><i data-lucide="search"></i><input id="cc-q" placeholder="Filtrer les collections…" oninput="corpusColSet('q', this.value)"></div>
            <div class="ch-filters" id="cc-chips"></div>
            <button class="btn btn-secondary btn-sm" id="cc-group" onclick="corpusColSet('group', !window.CorpusColUI.group)"><i data-lucide="folder-tree"></i> Grouper</button>
        </div>
        <div class="cc-count" id="cc-count"></div>`);
    const heads = [['corpus', 'Collection'], ['chunks', 'Chunks'], ['relationship', 'Relation'], ['layer', 'Couche'], ['updated_at', 'MAJ']];
    wrap.querySelector('thead').innerHTML = '<tr>' + heads.map(([k, l]) =>
        `<th class="cc-th" data-k="${k}" onclick="corpusColSort('${k}')">${l}<span class="cc-arrow"></span></th>`).join('') + '</tr>';
    corpusInitIcons();
}

async function corpusLoadCollections() {
    const body = document.getElementById('corpus-collections-body');
    if (!body) return;
    try {
        const data = await corpusApi('/admin/api/corpus/collections');
        window.CorpusState.collections = data.collections || [];
        corpusFillSelects(window.CorpusState.collections);
        corpusColSetup();
        corpusRenderCollections();
    } catch (error) {
        body.innerHTML = `<tr><td colspan="5">${corpusEmpty('Erreur : ' + error.message)}</td></tr>`;
    }
}

function corpusRenderCollections() {
    const body = document.getElementById('corpus-collections-body');
    if (!body) return;
    const ui = window.CorpusColUI;
    const all = window.CorpusState.collections || [];
    const total = all.reduce((s, c) => s + (c.chunks || 0), 0) || 1;
    const max = Math.max(1, ...all.map((c) => c.chunks || 0));
    const q = ui.q.trim().toLowerCase();
    const list = all.filter((c) =>
        (!ui.layer || (c.layer || 'base') === ui.layer) &&
        (!q || (c.corpus + ' ' + (c.title || '') + ' ' + (c.tags || '')).toLowerCase().includes(q)));
    const val = (c) => (ui.sort === 'chunks' || ui.sort === 'updated_at') ? (c[ui.sort] || 0) : String(c[ui.sort] || '').toLowerCase();
    list.sort((a, b) => { const x = val(a), y = val(b); return (x < y ? -1 : x > y ? 1 : 0) * ui.dir; });

    const chips = document.getElementById('cc-chips');
    if (chips) {
        const layers = [...new Set(all.map((c) => c.layer || 'base'))];
        chips.innerHTML = ['', ...layers].map((l) => {
            const n = l ? all.filter((c) => (c.layer || 'base') === l).length : all.length;
            return `<button class="ch-chip${ui.layer === l ? ' active' : ''}" data-l="${corpusAttr(l)}" onclick="corpusColSet('layer', this.dataset.l)">${escapeHtml(l || 'Toutes')}<span>${n}</span></button>`;
        }).join('');
    }
    const gbtn = document.getElementById('cc-group');
    if (gbtn) gbtn.classList.toggle('btn-primary', !!ui.group), gbtn.classList.toggle('btn-secondary', !ui.group);
    document.querySelectorAll('#corpus-panel-collections .cc-th').forEach((th) => {
        const on = th.dataset.k === ui.sort;
        th.classList.toggle('sorted', on);
        th.querySelector('.cc-arrow').textContent = on ? (ui.dir > 0 ? '↑' : '↓') : '';
    });
    const count = document.getElementById('cc-count');
    if (count) count.textContent = `${formatNumber(list.length)} / ${formatNumber(all.length)} collections · ${formatNumber(list.reduce((s, c) => s + (c.chunks || 0), 0))} chunks`;

    if (!list.length) {
        body.innerHTML = `<tr><td colspan="5">${corpusEmpty('Aucune collection ne correspond.')}</td></tr>`;
        return;
    }
    const row = (c, label) => {
        const pct = ((c.chunks || 0) / total * 100).toLocaleString('fr-FR', { maximumFractionDigits: 1 });
        return `
        <tr data-collection="${corpusAttr(c.corpus)}" class="${ui.selected === c.corpus ? 'selected' : ''}" onclick="corpusShowCollection(this.dataset.collection)">
            <td><strong>${escapeHtml(label)}</strong><div class="corpus-hint">${escapeHtml(c.title || '')}</div></td>
            <td><div class="mono">${formatNumber(c.chunks)}</div><div class="cc-bar" title="${pct} % du corpus"><i style="width:${Math.max(2, Math.round((c.chunks || 0) / max * 100))}%"></i></div></td>
            <td>${escapeHtml(c.relationship || '—')}${c.delta_of ? ' <span class="corpus-hint">→ ' + escapeHtml(c.delta_of) + '</span>' : ''}</td>
            <td>${corpusBadge(c.layer || 'base', c.layer === 'mixed' ? 'badge-warning' : 'badge-neutral')}</td>
            <td class="corpus-hint">${c.updated_at ? timeAgo(c.updated_at * 1000) : '—'}</td>
        </tr>`;
    };
    if (!ui.group) {
        body.innerHTML = list.map((c) => row(c, c.corpus)).join('');
    } else {
        const groups = new Map();
        for (const c of list) {
            const p = corpusColPrefix(c.corpus);
            if (!groups.has(p.group)) groups.set(p.group, []);
            groups.get(p.group).push([c, p.short]);
        }
        const sum = (items) => items.reduce((s, [c]) => s + (c.chunks || 0), 0);
        const entries = [...groups.entries()].sort((a, b) =>
            ui.sort === 'corpus' ? a[0].localeCompare(b[0]) * ui.dir : sum(b[1]) - sum(a[1]));
        let html = '';
        for (const [g, items] of entries) {
            const open = !!q || !ui.collapsed[g];
            html += `<tr class="cc-group-row" data-g="${corpusAttr(g)}" onclick="corpusColToggle(this.dataset.g)"><td colspan="5">
                <span class="cc-gchev${open ? ' open' : ''}">›</span><span class="cc-gname">${escapeHtml(g)}</span>
                <span class="cc-gmeta">${items.length} collections · ${formatNumber(sum(items))} chunks</span></td></tr>`;
            if (open) html += items.map(([c, s]) => row(c, s)).join('');
        }
        body.innerHTML = html;
    }
    corpusInitIcons();
}

async function corpusOpenCollection(name) {
    if (window.CorpusState.tab !== 'collections') corpusSwitchTab('collections');
    await corpusShowCollection(name);
}

async function corpusShowCollection(name) {
    const panel = document.getElementById('corpus-collection-detail');
    if (!panel) return;
    window.CorpusColUI.selected = name;
    document.querySelectorAll('#corpus-collections-body tr[data-collection]').forEach((tr) =>
        tr.classList.toggle('selected', tr.dataset.collection === name));
    panel.innerHTML = '<div class="corpus-empty">Chargement…</div>';
    try {
        const c = await corpusApi('/admin/api/corpus/collections/' + encodeURIComponent(name));
        const all = window.CorpusState.collections || [];
        const total = all.reduce((s, x) => s + (x.chunks || 0), 0) || 1;
        const share = ((c.chunks || 0) / total * 100).toLocaleString('fr-FR', { maximumFractionDigits: 1 });
        const mismatch = c.chunk_count != null && c.chunk_count !== c.chunks;
        const known = c.delta_of && all.some((x) => x.corpus === c.delta_of);
        const delta = c.delta_of
            ? (known ? `<a href="#" data-c="${corpusAttr(c.delta_of)}" onclick="corpusOpenCollection(this.dataset.c);return false">${escapeHtml(c.delta_of)}</a>` : escapeHtml(c.delta_of))
            : '';
        panel.innerHTML = `
            <div class="corpus-reader-head">
                <div style="min-width:0">
                    <div class="corpus-reader-title">${escapeHtml(c.corpus)}</div>
                    <div class="corpus-hint">${escapeHtml(c.title || '—')}</div>
                </div>
                ${corpusBadge(c.layer || 'base', c.layer === 'mixed' ? 'badge-warning' : 'badge-neutral')}
            </div>
            ${c.description ? `<p class="corpus-hint" style="margin-bottom:var(--sp-3)">${escapeHtml(c.description)}</p>` : ''}
            <div class="cc-tiles">
                <div class="cc-tile"><b>${formatNumber(c.chunks)}</b><span>Chunks live</span></div>
                <div class="cc-tile${mismatch ? ' warn' : ''}"><b>${formatNumber(c.chunk_count)}</b><span>${mismatch ? 'Manifeste · écart ' + formatNumber(Math.abs((c.chunks || 0) - (c.chunk_count || 0))) : 'Manifeste'}</span></div>
                <div class="cc-tile"><b>${share} %</b><span>Du corpus</span></div>
            </div>
            <dl class="corpus-kv">
                <dt>Relation</dt><dd>${escapeHtml(c.relationship || '—')}${delta ? ' → ' + delta : ''}</dd>
                <dt>Version</dt><dd>${escapeHtml(c.version || '—')}</dd>
                <dt>Source</dt><dd class="mono">${escapeHtml(c.source || '—')}</dd>
                <dt>Tags</dt><dd>${escapeHtml(c.tags || '—')}</dd>
            </dl>
            <div class="corpus-label" style="margin-bottom:8px">Répartition par domaine</div>
            ${corpusRenderDistribution((c.by_domain || []).slice(0, 8), 'domain', c.corpus)}
            <div class="corpus-label" style="margin:var(--sp-4) 0 8px">Répartition par rôle</div>
            ${corpusRenderDistribution((c.by_role || []).slice(0, 8), 'role', c.corpus)}
            <div class="corpus-reader-actions" style="margin-top:var(--sp-4)">
                <button class="btn btn-primary btn-sm" onclick="corpusExploreCollection(this.dataset.collection)" data-collection="${corpusAttr(c.corpus)}">
                    <i data-lucide="table-2"></i> Explorer
                </button>
                <button class="btn btn-secondary btn-sm" onclick="corpusCopyText(this.dataset.value)" data-value="${corpusAttr(c.corpus)}">
                    <i data-lucide="copy"></i> Copier le nom
                </button>
            </div>`;
        corpusInitIcons();
        corpusRevealDetail(panel);
    } catch (error) {
        panel.innerHTML = corpusEmpty('Erreur : ' + error.message);
        corpusRevealDetail(panel);
    }
}

function corpusRenderDistribution(items, key, collection) {
    if (!items || !items.length) return '<div class="corpus-hint">—</div>';
    const total = items.reduce((sum, item) => sum + (item.n || 0), 0) || 1;
    return items.map((item) => {
        const pct = Math.round((item.n / total) * 100);
        const label = item[key]
            ? escapeHtml(item[key])
            : `<button class="cc-dist-link" title="Voir les chunks sans ${key === 'role' ? 'rôle' : 'domaine'}"
                    onclick="corpusExploreEmpty('${key}', this.dataset.collection)"
                    data-collection="${corpusAttr(collection || '')}">(vide)</button>`;
        return `
        <div class="cc-dist-row">
            <div class="cc-dist-top"><span>${label}</span><span class="mono">${formatNumber(item.n)} · ${pct} %</span></div>
            <div class="cc-dist-bar"><i style="width:${Math.max(2, pct)}%"></i></div>
        </div>`;
    }).join('');
}

function corpusExploreEmpty(key, collection) {
    const state = window.CorpusState.explorer;
    state.emptyDomain = key === 'domain';
    state.emptyRole = key === 'role';
    state.page = 1;
    const input = document.getElementById('cx-' + key);
    if (input) input.value = '';
    const select = document.getElementById('cx-collection');
    if (select) select.value = collection || '';
    corpusSwitchTab('explorer');
}

function corpusExploreCollection(name) {
    corpusCloseDetail();
    const state = window.CorpusState.explorer;
    state.emptyDomain = false;
    state.emptyRole = false;
    const select = document.getElementById('cx-collection');
    if (select) select.value = name;
    window.CorpusState.explorer.page = 1;
    corpusSwitchTab('explorer');
}

function corpusCopyText(value) {
    navigator.clipboard?.writeText(value).then(() => corpusToast('Copié.', 'success'));
}
