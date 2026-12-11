// ─── Deepsearch : etat, formulaire, resultats, modeles, usage ───
const DS_HISTORY_KEY = 'deepsearch_history_v1';
const DS_TIER_BADGE = { free: 'badge-neutral', eco: 'badge-success', standard: 'badge-warning', high: 'badge-danger' };
const DS_SOURCE_COLOR = { corpus: '', web: 'ds-source-secondary' };
const DS_SOURCE_ICON = { corpus: 'database', web: 'globe' };
let _dsCatalog = [];
let _dsLastResult = null;
let _dsAbort = null;

function _dsIcons() { if (window.lucide && lucide.createIcons) lucide.createIcons(); }

function dsSwitchTab(name) {
    $$('.ds-tab').forEach(t => t.classList.toggle('active', t.dataset.dsTab === name));
    $$('.ds-panel').forEach(p => p.classList.toggle('active', p.dataset.dsPanel === name));
    if (name === 'models') dsLoadModels();
    if (name === 'usage') dsLoadUsage();
    if (name === 'history') dsRenderHistory();
    if (name === 'help') dsRenderHelp();
}

function dsSetMode(mode) {
    $('#ds-mode').value = mode;
    $$('#ds-mode-seg .ds-seg-btn').forEach(b => b.classList.toggle('active', b.dataset.mode === mode));
}

function dsFillExample(el) {
    const q = $('#ds-question');
    q.value = el.textContent.trim();
    const n = $('#ds-char-count');
    if (n) n.textContent = q.value.length;
    q.focus();
}

function dsInit() {
    const q = $('#ds-question');
    if (q && !q.dataset.bound) {
        q.dataset.bound = '1';
        q.addEventListener('keydown', e => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) dsRun();
        });
        q.addEventListener('input', () => {
            const n = $('#ds-char-count');
            if (n) n.textContent = q.value.length;
        });
    }
    dsLoadModels();
}

async function dsLoadModels(force) {
    try {
        const data = await api('/admin/api/models/catalog' + (force ? '?refresh=true' : ''));
        _dsCatalog = data.models || [];
        const select = $('#ds-model');
        if (select) {
            select.innerHTML = _dsCatalog
                .filter(m => m.available)
                .map(m => `<option value="${m.provider}:${m.id}">${escapeHtml(m.name)} · ${m.tier} · ${m.provider} · ${m.input_price}$/1M</option>`)
                .join('');
        }
        const summary = $('#ds-models-summary');
        if (summary) {
            const t = data.summary.tiers || {};
            summary.innerHTML = `Total ${data.summary.total} · disponibles ${data.summary.available} · free ${t.free} · eco ${t.eco} · standard ${t.standard} · high ${t.high}`;
        }
        const table = $('#ds-models-table');
        if (table) {
            table.innerHTML = `<table class="corpus-table"><thead><tr><th>Modele</th><th>Provider</th><th>Tier</th><th>Contexte</th><th>In/Out ($/1M)</th><th>Outils</th><th>Etat</th></tr></thead><tbody>`
                + _dsCatalog.map(m => `<tr>
                    <td class="mono">${escapeHtml(m.id)}</td>
                    <td>${escapeHtml(m.provider)}</td>
                    <td><span class="badge ${DS_TIER_BADGE[m.tier] || 'badge-neutral'}">${m.tier}</span></td>
                    <td>${m.context ? Math.round(m.context / 1000) + 'k' : '—'}</td>
                    <td>${m.input_price} / ${m.output_price}</td>
                    <td>${m.tools ? 'oui' : 'non'}</td>
                    <td>${m.available ? '<span class="badge badge-success">dispo</span>' : `<span class="badge badge-neutral" title="${escapeHtml(m.reason || '')}">indispo</span>`}</td>
                </tr>`).join('') + '</tbody></table>';
        }
    } catch (e) {
        console.error('[deepsearch] catalogue', e);
        toast('Catalogue indisponible : ' + e.message, 'error');
    }
}

function _dsPayload() {
    const model = ($('#ds-model') || {}).value || '';
    return {
        question: ($('#ds-question').value || '').trim(),
        mode: $('#ds-mode').value,
        use_corpus: $('#ds-use-corpus').checked,
        use_web: $('#ds-use-web').checked,
        include_answer: $('#ds-include-answer').checked,
        max_sources: Number($('#ds-max-sources').value) || 8,
        corpus_limit: Number($('#ds-corpus-limit').value) || 6,
        time_range: $('#ds-time-range').value || null,
        model: model || null,
    };
}

async function dsRun() {
    const payload = _dsPayload();
    const error = $('#ds-error');
    error.textContent = '';
    if (payload.question.length < 3) { error.textContent = 'Question trop courte (3 caracteres minimum).'; return; }
    const button = $('#ds-run');
    button.disabled = true;
    $('#ds-cancel').style.display = '';
    $('#ds-empty').style.display = 'none';
    $('#ds-result-card').style.display = 'none';
    $('#ds-loading').style.display = '';
    const started = Date.now();
    _dsAbort = new AbortController();
    try {
        const result = await api('/deepsearch', {
            method: 'POST', body: JSON.stringify(payload), signal: _dsAbort.signal,
        });
        _dsLastResult = result;
        dsRenderResult(result, Date.now() - started);
        dsPushHistory(payload, result);
    } catch (e) {
        if (e.name !== 'AbortError') {
            console.error('[deepsearch] run', e);
            error.textContent = e.message || 'Erreur inconnue';
            $('#ds-empty').style.display = '';
        }
    } finally {
        button.disabled = false;
        $('#ds-cancel').style.display = 'none';
        $('#ds-loading').style.display = 'none';
        _dsAbort = null;
    }
}

function dsCancel() {
    if (_dsAbort) _dsAbort.abort();
    $('#ds-loading').style.display = 'none';
    $('#ds-empty').style.display = _dsLastResult ? 'none' : '';
}

function _dsCoverageSvg(pct) {
    const r = 26, c = Math.round(2 * Math.PI * r);
    const ratio = Math.min(Math.max(pct || 0, 0), 1);
    const offset = Math.round(c - ratio * c);
    const color = ratio >= 0.7 ? 'success' : ratio >= 0.4 ? 'warning' : 'danger';
    return `<div class="donut-wrap" style="width:64px;height:64px">
        <svg viewBox="0 0 64 64" width="64" height="64">
            <circle class="donut-track" cx="32" cy="32" r="${r}"></circle>
            <circle class="donut-fill ${color}" cx="32" cy="32" r="${r}" style="stroke-dasharray:${c};stroke-dashoffset:${c};--donut-offset:${offset}"></circle>
        </svg>
        <div class="donut-center">${Math.round(ratio * 100)}%</div>
    </div>`;
}

function _dsFavicon(url) {
    try {
        const host = new URL(url).hostname;
        return `https://www.google.com/s2/favicons?sz=32&domain=${host}`;
    } catch (e) { return ''; }
}

function dsRenderResult(result, elapsed) {
    $('#ds-result-card').style.display = '';
    const usage = result.usage || {};
    const chips = [
        { icon: 'cpu', label: result.model || '—' },
        { icon: 'list', label: `${result.sources.length} sources` },
        { icon: 'dollar-sign', label: `${Number(usage.cost_usd || 0).toFixed(6)} $` },
        { icon: 'clock', label: `${elapsed} ms` },
        { icon: result.cached ? 'zap' : 'radio', label: result.cached ? 'cache' : 'live' },
    ];
    if (result.fallback) chips.push({ icon: 'alert-triangle', label: 'repli extractif', warn: true });
    $('#ds-meta').innerHTML = chips.map(c => `<span class="ds-chip-meta${c.warn ? ' warn' : ''}"><i data-lucide="${c.icon}"></i>${escapeHtml(String(c.label))}</span>`).join('');
    $('#ds-coverage').innerHTML = _dsCoverageSvg(result.coverage || 0);
    $('#ds-answer').innerHTML = result.answer
        ? marked.parse(escapeHtml(result.answer))
        : '<em>Aucune synthese (sources seules).</em>';
    const fbSlot = $('#ds-feedback');
    if (fbSlot) {
        fbSlot.innerHTML = typeof feedbackThumbsHtml === 'function'
            ? feedbackThumbsHtml(result.request_id || '')
            : '';
    }
    $('#ds-sources').innerHTML = (result.sources || []).map(s => {
        const kind = s.type || 'web';
        const colorClass = DS_SOURCE_COLOR[kind] || '';
        const icon = DS_SOURCE_ICON[kind] || 'link';
        const favicon = s.url
            ? `<img class="ds-favicon" src="${_dsFavicon(s.url)}" alt="" onerror="this.style.display='none'">`
            : `<i data-lucide="${icon}" class="ds-source-icon"></i>`;
        return `
        <div class="ds-source ${colorClass}">
            <div class="ds-source-id">[${s.id}]</div>
            <div class="ds-source-favicon">${favicon}</div>
            <div class="ds-source-body">
                <div class="ds-source-title">${escapeHtml(s.title || '')}</div>
                <div class="ds-source-meta">
                    <span class="ds-badge">${escapeHtml(kind)}</span>
                    ${s.url ? `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer"><i data-lucide="external-link"></i> ouvrir</a>` : `<span>${escapeHtml(s.path || '')}</span>`}
                    ${s.corpus ? `<span>${escapeHtml(s.corpus)}</span>` : ''}
                </div>
                <div class="ds-source-snippet">${escapeHtml(s.snippet || '')}</div>
            </div>
        </div>`;
    }).join('') || '<div class="ds-meta">Aucune source.</div>';
    _dsIcons();
}

function dsCopyAnswer() {
    if (!_dsLastResult || !_dsLastResult.answer) return;
    navigator.clipboard.writeText(_dsLastResult.answer)
        .then(() => toast('Reponse copiee', 'success'))
        .catch(e => { console.error('[deepsearch] copie', e); toast('Copie impossible', 'error'); });
}

function dsExport(kind) {
    if (!_dsLastResult) return;
    const blob = new Blob([kind === 'json' ? JSON.stringify(_dsLastResult, null, 2) : _dsAsMarkdown(_dsLastResult)],
        { type: kind === 'json' ? 'application/json' : 'text/markdown' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'deepsearch.' + (kind === 'json' ? 'json' : 'md');
    a.click();
    URL.revokeObjectURL(a.href);
}

function _dsAsMarkdown(result) {
    const lines = [`# ${result.question}`, '', result.answer || '', '', '## Sources'];
    result.sources.forEach(s => lines.push(`[${s.id}] (${s.type}) ${s.title} — ${s.url || s.path || ''}`));
    return lines.join('\n');
}

function dsHistory() {
    try { return JSON.parse(localStorage.getItem(DS_HISTORY_KEY) || '[]'); } catch (e) { console.error('[deepsearch] historique', e); return []; }
}

function dsPushHistory(payload, result) {
    const items = dsHistory();
    items.unshift({ at: Date.now(), payload, result: { answer: result.answer, sources: result.sources, model: result.model, usage: result.usage, coverage: result.coverage } });
    localStorage.setItem(DS_HISTORY_KEY, JSON.stringify(items.slice(0, 50)));
}

function dsRenderHistory() {
    const node = $('#ds-history');
    const kpis = $('#ds-history-kpis');
    const items = dsHistory();
    if (kpis) {
        const totalCost = items.reduce((a, it) => a + Number((it.result.usage || {}).cost_usd || 0), 0);
        const avgSources = items.length ? (items.reduce((a, it) => a + (it.result.sources || []).length, 0) / items.length) : 0;
        kpis.innerHTML = `
            <div class="ds-kpi"><i data-lucide="history"></i><div><b>${items.length}</b><span>Recherches</span></div></div>
            <div class="ds-kpi"><i data-lucide="layers"></i><div><b>${avgSources.toFixed(1)}</b><span>Sources / recherche</span></div></div>
            <div class="ds-kpi"><i data-lucide="dollar-sign"></i><div><b>${totalCost.toFixed(4)} $</b><span>Cout cumule</span></div></div>`;
    }
    if (!items.length) { node.innerHTML = '<div class="ds-meta">Aucune recherche pour le moment.</div>'; _dsIcons(); return; }
    node.innerHTML = items.map((item, i) => `
        <div class="ds-history-item" onclick="dsReplay(${i})">
            <div class="ds-history-q">${escapeHtml(item.payload.question)}</div>
            <div class="ds-meta">${new Date(item.at).toLocaleString('fr-FR')} · ${escapeHtml(item.result.model || '—')} · ${(item.result.sources || []).length} sources</div>
        </div>`).join('');
    _dsIcons();
}

function dsReplay(index) {
    const item = dsHistory()[index];
    if (!item) return;
    $('#ds-question').value = item.payload.question;
    const n = $('#ds-char-count');
    if (n) n.textContent = $('#ds-question').value.length;
    if (item.payload.mode) dsSetMode(item.payload.mode);
    _dsLastResult = { ...item.result, question: item.payload.question };
    dsSwitchTab('ask');
    $('#ds-empty').style.display = 'none';
    dsRenderResult(_dsLastResult, 0);
}

function dsClearHistory() {
    localStorage.removeItem(DS_HISTORY_KEY);
    dsRenderHistory();
    toast('Historique efface', 'success');
}

async function dsLoadUsage() {
    try {
        const data = await api('/admin/api/deepsearch/usage');
        const b = data.budget || {};
        const cap = Number(b.cap_usd || 0);
        const spent = Number(b.spent_usd || 0);
        const pct = cap ? Math.min(100, Math.round((spent / cap) * 100)) : 0;
        $('#ds-usage-budget').innerHTML = `
            <div class="ds-budget-top">
                <span>Mois ${escapeHtml(String(b.month || ''))}</span>
                <span>${b.spent_usd}$ / ${b.cap_usd}$ · reste ${b.remaining_usd}$ ${b.alert ? '<span class="badge badge-warning">alerte 80%</span>' : ''}</span>
            </div>
            <div class="ds-budget-bar"><i style="width:${pct}%"></i></div>`;
        $('#ds-usage-table').innerHTML = '<table class="corpus-table"><thead><tr><th>Date</th><th>Modele</th><th>Sources</th><th>Cout</th><th>Duree</th><th>Cache</th></tr></thead><tbody>'
            + (data.entries || []).slice().reverse().map(e => `<tr>
                <td>${new Date(e.ts * 1000).toLocaleString('fr-FR')}</td>
                <td class="mono">${escapeHtml(e.model || '—')}</td>
                <td>${e.sources}</td>
                <td>${Number(e.cost_usd || 0).toFixed(6)} $</td>
                <td>${e.duration_ms} ms</td>
                <td>${e.cache ? 'oui' : 'non'}</td>
            </tr>`).join('') + '</tbody></table>';
    } catch (e) {
        console.error('[deepsearch] usage', e);
        toast('Usage indisponible : ' + e.message, 'error');
    }
}

function dsRenderHelp() {
    const origin = window.location.origin;
    $('#ds-help-curl').textContent = `curl -X POST ${origin}/deepsearch \\
  -H "Authorization: Bearer VOTRE_CLE" \\
  -H "Content-Type: application/json" \\
  -d '{"question":"Comment configurer un VLAN sur FortiGate ?","mode":"fast","use_corpus":true,"use_web":true}'`;
}

document.addEventListener('DOMContentLoaded', dsInit);
