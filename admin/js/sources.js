const SOURCE_LOGOS = {
    wikipedia: '/admin/img/providers/web-search/wikipedia.svg',
    wikipedia_en: '/admin/img/providers/web-search/wikipedia-en.svg',
    news: '/admin/img/providers/web-search/news.svg',
    research: '/admin/img/providers/web-search/research.svg',
    tavily: '/admin/img/providers/web-search/tavily.png',
    brave: '/admin/img/providers/web-search/brave.svg',
    exa: '/admin/img/providers/web-search/exa.png',
    youcom: '/admin/img/providers/web-search/you-com.png',
    parallel: '/admin/img/providers/web-search/parallel.png',
    oxylabs: '/admin/img/providers/web-search/oxylabs.png',
    firecrawl: '/admin/img/providers/web-search/firecrawl.png',
    searxng: '/admin/img/providers/a-part/searxng.svg',
};

function sourcesLogo(name) {
    const src = SOURCE_LOGOS[name];
    if (src) return `<img src="${src}" alt="" loading="lazy">`;
    const icon = name === 'datasets' ? 'database' : 'search';
    return `<i data-lucide="${icon}"></i>`;
}

function sourcesStateBadge(state) {
    const kind = state === 'ok' ? 'badge-success'
        : state === 'down' ? 'badge-danger'
            : state === 'degraded' ? 'badge-warning'
                : 'badge-neutral';
    return `<span class="badge ${kind}">${escapeHtml(state || 'unknown')}</span>`;
}

function sourcesKpi(label, value, sub) {
    return `<div class="act-kpi"><div><div class="act-kpi-l">${label}</div>` +
        `<div class="act-kpi-v">${value}</div>${sub || ''}</div></div>`;
}

function sourcesAgo(ts) {
    if (!ts) return '—';
    const ms = Number(ts) * 1000;
    if (!Number.isFinite(ms) || typeof timeAgo !== 'function') return '—';
    return timeAgo(ms);
}

function sourcesCounts(source) {
    const counts = source.counts || {};
    const ok = Number(counts.ok || 0);
    const empty = Number(counts.empty || 0);
    const err = Number(counts.error || 0);
    const total = ok + empty + err;
    return { ok, empty, err, total, rate: total ? Math.round(ok * 100 / total) : null };
}

function sourcesQuota(source) {
    if (source.quota == null) return 'illimité';
    const remaining = source.remaining == null ? source.quota : source.remaining;
    const used = Math.max(0, source.quota - remaining);
    return `${used} / ${source.quota} · reste ${remaining}`;
}

function sourcesPool(source, pools) {
    if (!source.pool_base) return '—';
    const pool = (pools || {})[source.pool_base];
    if (!pool) return source.pool_size == null ? '—' : String(source.pool_size);
    return `${pool.alive} / ${pool.total}`;
}

function sourcesWeight(source) {
    const raw = Number(source && source.priority);
    const priority = Number.isFinite(raw) ? raw : 50;
    return Math.max(1, Math.floor((priority - 50) / 5));
}

function sourcesActionCell(source) {
    const name = escapeHtml(source.name);
    const group = source.group || 'autre';
    const options = ['payant', 'gratuit', 'data', 'autre'].map((value) =>
        `<option value="${value}"${value === group ? ' selected' : ''}>${value}</option>`
    ).join('');
    return `<div class="src-actions">
        <button class="btn btn-sm btn-ghost" title="Tester" onclick="testSource('${name}', this)">▶</button>
        <select class="input" title="Groupe de la source" onchange="setSourceGroup('${name}', this.value)">${options}</select>
        <div class="toggle ${source.enabled ? 'on' : ''}" onclick="toggleSource('${name}', this)" role="switch" aria-checked="${source.enabled}" tabindex="0"></div>
        <div class="test-result" id="testres-${name}"></div>
    </div>`;
}

let sourcesView = { sources: [], router: {}, pools: {}, actions: false };

async function sourcesReload(keepDrawerFor) {
    if (document.body.classList.contains('premium-mode') && typeof premiumSourcesLoad === 'function') {
        await premiumSourcesLoad();
    } else {
        await loadSources();
    }
    if (keepDrawerFor) openSourceDrawer(keepDrawerFor, true);
}

function sourcesHistory() {
    if (typeof openPremium === 'function') openPremium('metrics');
    if (typeof mtTab === 'function') mtTab('sources');
}

async function sourcesAnalyticsLoad(prefix, options) {
    options = options || {};
    const actions = Boolean(options.actions);
    const showPools = Boolean(options.pools);
    const showRouting = Boolean(options.routing);
    const kpis = document.getElementById(prefix + '-kpis');
    const list = document.getElementById(prefix + '-list');
    const banner = document.getElementById(prefix + '-banner');
    const poolsEl = document.getElementById(prefix + '-pools');
    const routingEl = document.getElementById(prefix + '-routing');
    if (list) list.innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
    if (poolsEl) poolsEl.innerHTML = '<div class="skeleton skeleton-text wide"></div>';
    if (routingEl) routingEl.innerHTML = '<div class="skeleton skeleton-text wide"></div>';
    try {
        const [data, router, pools] = await Promise.all([
            api('/admin/sources'),
            api('/admin/router').catch(() => ({})),
            api('/admin/sources/pools').catch(() => ({})),
        ]);
        const sources = data || [];
        sourcesView = { sources, router, pools, actions };
        const states = { ok: 0, degraded: 0, down: 0, unknown: 0 };
        sources.forEach((source) => {
            const state = source.state || 'unknown';
            states[state] = (states[state] || 0) + 1;
        });
        const paid = sources.filter((source) => source.requires_key || source.group === 'payant');
        const poolTotals = Object.values(pools || {}).reduce((acc, pool) => {
            acc.total += Number(pool.total || 0);
            acc.alive += Number(pool.alive || 0);
            return acc;
        }, { total: 0, alive: 0 });
        const nextPick = sources.find((source) => source.next);

        if (kpis) {
            kpis.innerHTML =
                sourcesKpi('Groupe actif', escapeHtml(router.active_group || '—'), '') +
                sourcesKpi('Sources saines', `${states.ok} / ${sources.length}`,
                    `<span class="act-delta">${states.degraded} dégradées · ${states.down} down · ${states.unknown} inconnues</span>`) +
                sourcesKpi('Payants', String(paid.length),
                    `<span class="act-delta">${Number(router.paid_used || 0)}${router.paid_cap ? ' / ' + router.paid_cap : ''} appels</span>`) +
                sourcesKpi('Pools de clés', `${poolTotals.alive} / ${poolTotals.total}`,
                    '<span class="act-delta">clés vivantes</span>') +
                sourcesKpi('Prochain tirage', nextPick ? escapeHtml(nextPick.name) : '—', '');
        }
        if (banner) {
            const summary = `${sources.length} sources · ${states.ok} ok · ${states.degraded} dégradées · ${states.down} down · ${states.unknown} inconnues`;
            if (actions) {
                const cap = Number(router.paid_cap || 0);
                banner.innerHTML = summary +
                    ' · <label style="display:inline-flex;align-items:center;gap:6px">plafond/jour' +
                    ` <input type="number" min="0" max="100000" step="50" value="${cap}"` +
                    ' style="width:90px;height:26px;padding:0 6px;background:var(--bg-input);border:1px solid var(--border);' +
                    'border-radius:6px;color:var(--text)" onchange="setPaidCap(this.value)"></label>';
            } else {
                banner.textContent = summary;
            }
        }

        if (list) {
            list.innerHTML = sources.length ? `<div class="source-grid">${sources.map((source) => {
                const name = escapeHtml(source.name);
                const group = escapeHtml(source.group || '—');
                const type = source.requires_key ? 'clé' : 'gratuit';
                return `<button type="button" class="source-card" data-source="${name}" data-actions="${actions ? 'true' : 'false'}" onclick="openSourceDrawer(this.dataset.source, this.dataset.actions === 'true')">
                    <span class="source-card-logo">${sourcesLogo(source.name)}</span>
                    <span class="source-card-info">
                        <span class="source-card-name">${escapeHtml(source.name)}</span>
                        <span class="source-card-desc">${escapeHtml(source.description || '')}</span>
                        <span class="source-card-badges">
                            <span class="badge badge-neutral">${group}</span>
                            <span class="badge ${source.requires_key ? 'badge-warning' : 'badge-success'}">${type}</span>
                        </span>
                    </span>
                </button>`;
            }).join('')}</div>` : '<div class="premium-empty">Aucune source enregistrée.</div>';
        }

        if (poolsEl && showPools) {
            const entries = Object.entries(pools || {});
            poolsEl.innerHTML = entries.length ? `<div class="act-wrap"><table class="act-table vm-table">
                <thead><tr><th>Provider</th><th>Clés</th><th>Vivantes</th><th>Détail</th></tr></thead>
                <tbody>${entries.map(([base, pool]) => {
                    const keys = (pool.keys || []).map((key) => {
                        const kind = key.state === 'alive' ? 'badge-success'
                            : key.state === 'dead' ? 'badge-danger' : 'badge-warning';
                        const until = key.until ? ` → ${new Date(key.until * 1000).toLocaleTimeString()}` : '';
                        return `<span class="badge ${kind}">${escapeHtml(key.masked)} · ${escapeHtml(key.state)}${until}</span>`;
                    }).join(' ') || '—';
                    return `<tr>
                        <td data-l="Provider">${escapeHtml(base.replace(/_API_KEY$/, ''))}</td>
                        <td data-l="Clés">${Number(pool.total || 0)}</td>
                        <td data-l="Vivantes">${Number(pool.alive || 0)}</td>
                        <td data-l="Détail">${keys}</td>
                    </tr>`;
                }).join('')}</tbody>
            </table></div>` : '<div class="premium-empty">Aucun pool de clés configuré.</div>';
        }

        if (routingEl && showRouting) {
            const groups = router.groups || {};
            const names = Object.keys(groups);
            routingEl.innerHTML = names.length ? `<div class="act-wrap"><table class="act-table vm-table">
                <thead><tr><th>Groupe</th><th>Actif</th><th>Membres utilisables</th><th>Outils</th><th>Dernier usage</th><th>Prochain</th></tr></thead>
                <tbody>${names.map((group) => {
                    const info = groups[group] || {};
                    const active = router.active_group === group ? '<span class="badge badge-success">actif</span>' : '—';
                    const members = (info.members || []).map((tool) => {
                        const source = sources.find((item) => (item.name.endsWith('_search') ? item.name : item.name + '_search') === tool) || {};
                        return `<span class="badge badge-neutral">${escapeHtml(tool)} ×${sourcesWeight(source)}</span>`;
                    }).join(' ') || '—';
                    const last = info.last_used
                        ? `${escapeHtml(info.last_used.tool)} · ${sourcesAgo(info.last_used.at)}`
                        : '—';
                    const next = sources.find((source) => source.next && source.group === group);
                    return `<tr>
                        <td data-l="Groupe">${escapeHtml(group)}</td>
                        <td data-l="Actif">${active}</td>
                        <td data-l="Membres">${members}</td>
                        <td data-l="Outils">${(info.tools || []).length}</td>
                        <td data-l="Dernier usage">${last}</td>
                        <td data-l="Prochain">${next ? escapeHtml(next.name) : '—'}</td>
                    </tr>`;
                }).join('')}</tbody>
            </table></div>` : '<div class="premium-empty">Aucun groupe de routage.</div>';
        }

        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        if (banner) banner.textContent = 'Erreur : ' + e.message;
        if (list) list.innerHTML = '';
        if (poolsEl) poolsEl.innerHTML = '';
        if (routingEl) routingEl.innerHTML = '';
    }
}

function openSourceDrawer(name, actions) {
    const source = (sourcesView.sources || []).find((item) => item.name === name);
    if (!source) return;
    const dialog = document.getElementById('source-drawer');
    const title = document.getElementById('source-drawer-title');
    const subtitle = document.getElementById('source-drawer-subtitle');
    const logo = document.getElementById('source-drawer-logo');
    const body = document.getElementById('source-drawer-body');
    if (!dialog || !body) return;

    if (title) title.textContent = source.name;
    if (subtitle) subtitle.textContent = source.description || '';
    if (logo) logo.innerHTML = sourcesLogo(source.name);

    const counts = sourcesCounts(source);
    const rate = counts.rate == null ? '' : ` (${counts.rate} %)`;
    const fields = [
        ['État', sourcesStateBadge(source.state)],
        ['Succès / erreurs', `${counts.ok} ok · ${counts.empty} vides · ${counts.err} err${rate}`],
        ['Latence', source.last_latency_ms == null ? '—' : source.last_latency_ms + ' ms'],
        ['Quota', sourcesQuota(source)],
        ['Pool', sourcesPool(source, sourcesView.pools)],
        ['Canary', source.canary ? 'oui' : '—'],
        ['Dernière utilisation', sourcesAgo(source.last_seen)],
        ['Dernière erreur', source.last_error ? escapeHtml(source.last_error) : '—'],
    ];
    let html = `<div class="source-details">${fields.map(([label, value]) =>
        `<div class="source-detail"><span class="source-detail-label">${label}</span><span class="source-detail-value">${value}</span></div>`
    ).join('')}</div>`;
    if (actions) {
        html += `<div class="source-drawer-actions"><div class="source-drawer-actions-title">Actions</div>${sourcesActionCell(source)}</div>`;
    }
    body.innerHTML = html;

    if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
    } else {
        dialog.setAttribute('open', '');
    }
    if (typeof initIcons === 'function') initIcons();
}

function closeSourceDrawer() {
    const dialog = document.getElementById('source-drawer');
    if (!dialog) return;
    if (typeof dialog.close === 'function') dialog.close();
    else dialog.removeAttribute('open');
}

async function loadSources() {
    return sourcesAnalyticsLoad('sources', { actions: false, pools: false, routing: false });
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
        sourcesReload(name);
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
        setTimeout(() => sourcesReload(name), 200);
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
        if (typeof loadModelsP1 === 'function') loadModelsP1();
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
        sourcesReload();
    } catch (e) {
        console.error('[sources.js]', e);
        toast('Enregistrement du plafond impossible', 'error');
    }
}

(function bindSourceDrawer() {
    const dialog = document.getElementById('source-drawer');
    if (!dialog) return;
    dialog.addEventListener('click', (event) => {
        if (event.target === dialog) closeSourceDrawer();
    });
})();
