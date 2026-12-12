const SOURCE_LOGOS = {
    tavily: '/admin/img/providers/web-search/tavily.png',
    brave: '/admin/img/providers/web-search/brave.svg',
    exa: '/admin/img/providers/web-search/exa.png',
    youcom: '/admin/img/providers/web-search/you-com.png',
    parallel: '/admin/img/providers/web-search/parallel.png',
    oxylabs: '/admin/img/providers/web-search/oxylabs.png',
    firecrawl: '/admin/img/providers/web-search/firecrawl.png',
    searxng: '/admin/img/providers/a-part/searxng.svg',
};

function sourceBadges(s) {
    var badges = s.requires_key
        ? '<span class="badge badge-warning">Cle requise</span>'
        : '<span class="badge badge-success">Gratuit</span>';
    badges += ' <span class="badge ' + (s.state === 'ok' ? 'badge-success' : (s.state === 'down' ? 'badge-danger' : 'badge-neutral')) + '">' + escapeHtml(s.state || '?') + '</span>';
    if (!s.enabled) badges += ' <span class="badge">désactivée</span>';
    if (s.next) badges += ' <span class="badge badge-neutral">prochain</span>';
    return badges;
}

function sourceMeta(s) {
    var parts = [];
    if (s.quota != null) parts.push('quota ' + s.remaining + '/' + s.quota);
    if (s.pool_size != null) parts.push('pool ' + s.pool_size);
    if (s.last_latency_ms != null) parts.push(s.last_latency_ms + ' ms');
    if (s.last_error) parts.push('<span class="text-danger">' + escapeHtml(s.last_error) + '</span>');
    return parts.join(' · ');
}

async function loadSources() {
    try {
        const data = await api('/admin/sources');
        var router = {};
        try { router = await api('/admin/router'); } catch (e2) { router = {}; }
        const count = $('#sources-count');
        if (count) count.textContent = data.length + ' sources disponibles';
        const ORDER = [['payant','Payant'],['gratuit','Gratuit'],['data','Data'],['autre','Autre']];
        const byGroup = {};
        data.forEach(function (s) { (byGroup[s.group] = byGroup[s.group] || []).push(s); });
        var banner = $('#sources-banner');
        if (banner) {
            var nextPick = data.find(function (s) { return s.next; });
            const cap = Number(router.paid_cap || 0);
            const used = Number(router.paid_used || 0);
            const capTxt = cap ? used + ' / ' + cap + ' appels payants' : used + ' appels payants';
            banner.innerHTML = 'Groupe actif : <b>' + escapeHtml(router.active_group || '?') + '</b>' +
                ' · ' + ORDER.map(function (pair) { return pair[1] + ' ' + (byGroup[pair[0]] || []).length; }).join(' · ') +
                ' · ' + capTxt +
                ' · <label style="display:inline-flex;align-items:center;gap:6px">plafond/jour' +
                ' <input type="number" min="0" max="100000" step="50" value="' + cap + '"' +
                ' style="width:90px;height:26px;padding:0 6px;background:var(--bg-input);border:1px solid var(--border);' +
                'border-radius:6px;color:var(--text)" onchange="setPaidCap(this.value)"></label>' +
                ' · Prochain tirage : ' + (nextPick ? '<b>' + escapeHtml(nextPick.name) + '</b>' : '—');
        }
        function renderSourceRow(s) {
            return `
            <div class="toggle-row">
                <div class="toggle-info">
                    <div class="toggle-name">
                        ${SOURCE_LOGOS[s.name] ? `<img class="source-logo" src="${SOURCE_LOGOS[s.name]}" alt="" loading="lazy">` : ''}
                        <span class="toggle-name-text">${escapeHtml(s.name)}</span>
                        ${sourceBadges(s)}
                    </div>
                    <div class="toggle-desc">${escapeHtml(s.description)}</div>
                    <div class="toggle-desc">${sourceMeta(s)}</div>
                    <div class="toggle-desc test-result" id="testres-${s.name}"></div>
                </div>
                <button class="btn btn-sm btn-ghost" title="Tester${s.enabled ? '' : ' (désactivée)'}" onclick="testSource('${s.name}', this)">▶</button>
                <select class="input" title="Groupe de la source" onchange="setSourceGroup('${s.name}', this.value)">
                    <option value="payant"${s.group === 'payant' ? ' selected' : ''}>Payant</option>
                    <option value="gratuit"${s.group === 'gratuit' ? ' selected' : ''}>Gratuit</option>
                    <option value="data"${s.group === 'data' ? ' selected' : ''}>Data</option>
                    <option value="autre"${s.group === 'autre' ? ' selected' : ''}>Autre</option>
                </select>
                <div class="toggle ${s.enabled ? 'on' : ''}" onclick="toggleSource('${s.name}', this)" role="switch" aria-checked="${s.enabled}" tabindex="0"></div>
            </div>
        `;
        }
        $('#sources-list').innerHTML = ORDER.map(function (pair) {
            const list = byGroup[pair[0]] || [];
            if (!list.length) return '';
            return '<div class="source-group"><div class="source-group-title">' + pair[1] +
                ' <span class="badge badge-neutral">' + list.length + '</span></div>' +
                list.map(renderSourceRow).join('') + '</div>';
        }).join('');
        initIcons();
    } catch (e) { console.error('[sources.js]', e); }
}

async function testSource(name, btn) {
    var tool = name.endsWith('_search') ? name : name + '_search';
    var box = document.getElementById('testres-' + name);
    if (btn) btn.disabled = true;
    if (box) box.textContent = 'Test en cours…';
    try {
        const r = await api('/admin/sources/' + tool + '/test', { method: 'POST', body: JSON.stringify({}) });
        const cost = r.billed ? ' · 1 appel facturé' : ' · gratuit';
        if (box) {
            box.textContent = r.ok
                ? '✓ ' + r.latency_ms + ' ms · ' + r.count + ' résultats · ' + r.first_title + cost
                : '✗ ' + (r.error || 'échec') + ' · ' + r.latency_ms + ' ms' + cost;
            box.style.color = r.ok ? 'var(--text-success, green)' : 'var(--text-danger, red)';
        }
    } catch (e) {
        if (box) { box.textContent = '✗ ' + (e.message || 'erreur'); box.style.color = 'var(--text-danger, red)'; }
    } finally {
        if (btn) btn.disabled = false;
        if (typeof initIcons === 'function') initIcons();
    }
}

async function setSourceGroup(name, group) {
    try {
        const body = {};
        body[name.endsWith('_search') ? name : name + '_search'] = group;
        await api('/admin/settings', { method: 'POST', body: JSON.stringify({ source_groups: body }) });
        toast(name + ' \u2192 ' + group, 'success');
    } catch (e) {
        toast('Erreur groupe source', 'error');
    }
}

async function toggleSource(name, el) {
    const isOn = el.classList.contains('on');
    try {
        await api('/admin/sources/' + name, {
            method: 'POST',
            body: JSON.stringify({ enabled: !isOn })
        });
        el.classList.toggle('on');
        el.setAttribute('aria-checked', !isOn);
        toast(`${name} ${isOn ? 'desactive' : 'active'}`, 'success');
    } catch (e) {
        toast('Erreur de mise a jour', 'error');
    }
}

async function loadModels() {
    try {
        const data = await api('/admin/models');
        const select = $('#models-current');
        if (!select) return;
        const catalog = data.catalog || [];
        select.innerHTML = catalog.map(m => {
            const price = typeof m.output_price === 'number'
                ? ` — ${m.output_price.toFixed(2)} $/M sortie`
                : '';
            const reasoning = m.reasoning ? ' · raisonneur' : '';
            return `<option value="${escapeHtml(m.id)}">${escapeHtml(m.name)}${price}${reasoning}</option>`;
        }).join('');
        if (data.current && !catalog.some(m => m.id === data.current)) {
            select.insertAdjacentHTML(
                'afterbegin',
                `<option value="${escapeHtml(data.current)}">${escapeHtml(data.current)} (hors catalogue)</option>`
            );
        }
        if (data.current) select.value = data.current;
        const hint = $('#models-current-hint');
        if (hint) {
            hint.textContent = catalog.length
                ? `${catalog.length} modeles disponibles dans le catalogue.`
                : 'Catalogue indisponible : le modele actuel est conserve.';
        }
        const last = data.last_served;
        if ($('#models-last-served')) {
            $('#models-last-served').textContent = last && last.model
                ? `Dernier modele servi : ${last.model}${last.ts ? ' — ' + timeAgo(Date.parse(last.ts)) : ''}`
                : 'Aucun appel modele enregistre pour le moment.';
        }
        const s = data.settings || {};
        if ($('#set-max-tokens-tool')) $('#set-max-tokens-tool').value = s.max_tokens_tool_selection ?? 300;
        if ($('#set-max-tokens-synthesis')) $('#set-max-tokens-synthesis').value = s.max_tokens_synthesis ?? 500;
        if ($('#set-reasoning-headroom')) $('#set-reasoning-headroom').value = s.reasoning_headroom ?? 1200;
        if ($('#set-tool-timeout')) $('#set-tool-timeout').value = s.tool_timeout ?? 5;
        if ($('#set-synthesis-timeout')) $('#set-synthesis-timeout').value = s.synthesis_timeout ?? 6;
    } catch (e) { console.error('[sources.js]', e); }
}

async function saveModelConfig() {
    try {
        await api('/admin/models', {
            method: 'POST',
            body: JSON.stringify({
                model: $('#models-current')?.value || undefined,
                settings: {
                    max_tokens_tool_selection: Number($('#set-max-tokens-tool')?.value || 0) || undefined,
                    max_tokens_synthesis: Number($('#set-max-tokens-synthesis')?.value || 0) || undefined,
                    reasoning_headroom: Number($('#set-reasoning-headroom')?.value ?? 0),
                    tool_timeout: Number($('#set-tool-timeout')?.value || 0) || undefined,
                    synthesis_timeout: Number($('#set-synthesis-timeout')?.value || 0) || undefined,
                },
            }),
        });
        toast('Configuration des modeles sauvegardee', 'success');
        loadModels();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
}


async function setPaidCap(value) {
    const cap = Math.max(0, Math.min(100000, parseInt(value, 10) || 0));
    try {
        await api('/admin/settings', { method: 'POST', body: JSON.stringify({ sources: { paid_daily_cap: cap } }) });
        toast(cap ? 'Plafond payant : ' + cap + ' appels/jour' : 'Plafond payant desactive', 'success');
        loadSources();
    } catch (e) {
        console.error('[sources.js]', e);
        toast('Enregistrement du plafond impossible', 'error');
    }
}
