// Apps — fonctions Premium : analytique, scopes/restrictions, quotas, export/audit.

let clientPremiumState = { id: null, name: '', tab: 'analytics', range: '24h' };

function clientPremiumInit() {
    const dialog = document.getElementById('client-premium-drawer');
    if (!dialog || dialog.dataset.bound === '1') return;
    dialog.dataset.bound = '1';
    dialog.addEventListener('click', (event) => {
        if (event.target === dialog) closeClientPremium();
    });
}

function clientPremiumBody() {
    return document.getElementById('client-premium-body');
}

function clientPremiumLoading() {
    const body = clientPremiumBody();
    if (body) body.innerHTML = '<div class="skeleton skeleton-text wide"></div><div class="skeleton skeleton-text"></div>';
}

function openClientPremium(clientId, clientName) {
    clientPremiumState.id = clientId;
    clientPremiumState.name = clientName || 'App';
    const title = document.getElementById('client-premium-title');
    const subtitle = document.getElementById('client-premium-subtitle');
    if (title) title.textContent = clientPremiumState.name;
    if (subtitle) subtitle.textContent = 'Fonctions Premium';
    const dialog = document.getElementById('client-premium-drawer');
    if (dialog && typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
    } else if (dialog) {
        dialog.setAttribute('open', '');
    }
    clientPremiumTab('analytics');
}

function closeClientPremium() {
    const dialog = document.getElementById('client-premium-drawer');
    if (!dialog) return;
    if (typeof dialog.close === 'function') dialog.close();
    else dialog.removeAttribute('open');
}

function clientPremiumTab(tab) {
    clientPremiumState.tab = tab;
    document.querySelectorAll('#client-premium-tabs [data-cp-tab]').forEach((button) => {
        button.classList.toggle('on', button.dataset.cpTab === tab);
    });
    if (tab === 'security') loadClientSecurity();
    else if (tab === 'audit') loadClientAudit();
    else loadClientAnalytics();
}

function clientPremiumRange(range) {
    clientPremiumState.range = range;
    loadClientAnalytics();
}

function cpKpi(label, value, sub) {
    return `<div class="act-kpi"><div><div class="act-kpi-l">${label}</div>` +
        `<div class="act-kpi-v">${value}</div>${sub || ''}</div></div>`;
}

function cpTopList(items, empty) {
    if (!items || !items.length) return `<div class="input-hint">${empty}</div>`;
    const max = Math.max(...items.map((item) => Number(item[1]) || 0), 1);
    return `<div class="client-premium-list">${items.map(([name, count]) => `
        <div class="client-premium-row">
            <span>${escapeHtml(name)}</span>
            <span class="badge badge-neutral">${count}</span>
            <span class="client-premium-mini-bar"><span style="width:${Math.round(count * 100 / max)}%"></span></span>
        </div>`).join('')}</div>`;
}

async function loadClientAnalytics() {
    if (!clientPremiumState.id) return;
    clientPremiumLoading();
    try {
        const data = await api(`/admin/clients/${clientPremiumState.id}/analytics?range=${clientPremiumState.range}`);
        const daily = data.daily || [];
        const maxDaily = Math.max(...daily.map((day) => Number(day.requests) || 0), 1);
        const body = clientPremiumBody();
        if (!body) return;
        body.innerHTML = `
            <div class="client-premium-range">
                ${['24h', '7d', '30d'].map((range) => `<button type="button" class="${clientPremiumState.range === range ? 'on' : ''}" onclick="clientPremiumRange('${range}')">${range}</button>`).join('')}
            </div>
            <div class="act-kpis client-premium-kpis">
                ${cpKpi('Requêtes', data.requests || 0, '')}
                ${cpKpi('Erreurs', `${data.errors || 0}`, `<span class="act-delta">${data.error_rate || 0} %</span>`)}
                ${cpKpi('Coût', `${(data.cost || 0).toFixed(4)} $`, '')}
                ${cpKpi('p95', `${data.p95_ms || 0} ms`, `<span class="act-delta">moy. ${data.avg_ms || 0} ms</span>`)}
                ${cpKpi('Tokens', `${data.tokens_in || 0} / ${data.tokens_out || 0}`, '<span class="act-delta">in / out</span>')}
                ${cpKpi('Cache', `${data.cache_rate || 0} %`, `<span class="act-delta">${data.cache_hits || 0} hits</span>`)}
            </div>
            <div class="client-premium-grid">
                <div class="client-premium-section">
                    <div class="client-premium-section-title">Top modèles</div>
                    ${cpTopList(data.top_models, 'Aucun modèle enregistré.')}
                </div>
                <div class="client-premium-section">
                    <div class="client-premium-section-title">Top sources</div>
                    ${cpTopList(data.top_sources, 'Aucune source enregistrée.')}
                </div>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">Requêtes par jour</div>
                <div class="client-premium-bars">
                    ${daily.map((day) => `<div class="client-premium-bar" style="height:${Math.max(2, Math.round(day.requests * 100 / maxDaily))}%" title="${escapeHtml(day.date)} : ${day.requests}"></div>`).join('') || '<div class="input-hint">Aucune donnée.</div>'}
                </div>
            </div>`;
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        const body = clientPremiumBody();
        if (body) body.innerHTML = `<div class="premium-empty">Erreur analytique : ${escapeHtml(e.message || 'inconnue')}</div>`;
    }
}

async function loadClientSecurity() {
    if (!clientPremiumState.id) return;
    clientPremiumLoading();
    try {
        const [client, scopes, models, sources, catalogData] = await Promise.all([
            api(`/admin/clients/${clientPremiumState.id}`),
            api('/admin/scopes').catch(() => ({ scopes: {} })),
            api('/admin/models').catch(() => ({ catalog: [] })),
            api('/admin/sources').catch(() => []),
            api('/admin/plugins/catalog').catch(() => ({ plugins: [] })),
        ]);
        const body = clientPremiumBody();
        if (!body) return;
        const scopeKeys = Object.keys(scopes.scopes || {});
        const selectedScopes = new Set(client.scopes || []);
        const selectedModels = new Set(client.allowed_models || []);
        const selectedSources = new Set(client.allowed_sources || []);
        const catalog = (models.catalog || []).slice(0, 80);
        const selectedPlugins = new Set(client.allowed_plugins || []);
        const pluginEntries = (catalogData.plugins || []).filter(
            (p) => p.installed && (p.type === 'connector' || p.type === 'mcp')
        );
        const allowedTools = (client.allowed_tools || []).join(', ');
        body.innerHTML = `
            <div class="client-premium-section">
                <div class="client-premium-section-title">Scopes</div>
                <div class="client-premium-checks" id="cp-scopes">
                    ${scopeKeys.map((scope) => `<label><input type="checkbox" value="${escapeHtml(scope)}" ${selectedScopes.has(scope) ? 'checked' : ''}> ${escapeHtml(scope)}</label>`).join('')}
                </div>
                <button type="button" class="btn btn-sm btn-primary" onclick="saveClientScopes()">Sauvegarder les scopes</button>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">Plug-ins autorisés</div>
                <div class="client-premium-checks" id="cp-plugins">
                    ${pluginEntries.length
                        ? pluginEntries.map((p) => `<label><input type="checkbox" value="${escapeHtml(p.id)}" ${selectedPlugins.has(p.id) ? 'checked' : ''}> ${escapeHtml(p.name)} <span class="input-hint">(${p.type})</span></label>`).join('')
                        : '<span class="input-hint">Aucun connecteur ou serveur MCP installé.</span>'}
                </div>
                <label>Outils MCP autorisés
                    <input id="cp-allowed-tools" type="text" value="${escapeHtml(allowedTools)}" placeholder="serveur:outil, serveur:*">
                </label>
                <p class="input-hint">Aucune sélection de plug-in = aucun accès. Outils vides = tous les outils des serveurs autorisés.</p>
                <button type="button" class="btn btn-sm btn-primary" onclick="saveClientRestrictions()">Sauvegarder les permissions</button>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">Restrictions</div>
                <div class="client-premium-form">
                    <label>Modèles autorisés
                        <select id="cp-models" multiple size="6">
                            ${catalog.map((model) => `<option value="${escapeHtml(model.id)}" ${selectedModels.has(model.id) ? 'selected' : ''}>${escapeHtml(model.name || model.id)}</option>`).join('')}
                        </select>
                    </label>
                    <label>Sources autorisées
                        <select id="cp-sources" multiple size="6">
                            ${(sources || []).map((source) => `<option value="${escapeHtml(source.name)}" ${selectedSources.has(source.name) ? 'selected' : ''}>${escapeHtml(source.name)}</option>`).join('')}
                        </select>
                    </label>
                </div>
                <p class="input-hint">Aucune sélection = tout est autorisé.</p>
                <button type="button" class="btn btn-sm btn-primary" onclick="saveClientRestrictions()">Sauvegarder les restrictions</button>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">Quotas</div>
                <div class="client-premium-form">
                    <label>Rate limit / min
                        <input id="cp-rate-limit" type="number" min="0" max="10000" value="${client.rate_limit || 30}">
                    </label>
                    <label>Concurrence
                        <input id="cp-concurrency" type="number" min="1" max="64" value="${client.concurrency ?? ''}" placeholder="plan">
                    </label>
                    <label>Plafond quotidien
                        <input id="cp-daily-cap" type="number" min="0" max="1000000" value="${client.daily_request_cap || 0}">
                    </label>
                </div>
                <button type="button" class="btn btn-sm btn-primary" onclick="saveClientQuota()">Sauvegarder les quotas</button>
            </div>`;
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        const body = clientPremiumBody();
        if (body) body.innerHTML = `<div class="premium-empty">Erreur sécurité : ${escapeHtml(e.message || 'inconnue')}</div>`;
    }
}

async function saveClientScopes() {
    const values = Array.from(document.querySelectorAll('#cp-scopes input:checked')).map((input) => input.value);
    try {
        await api(`/admin/clients/${clientPremiumState.id}/scopes`, {
            method: 'PUT',
            body: JSON.stringify({ scopes: values }),
        });
        toast('Scopes enregistrés', 'success');
        loadClientSecurity();
    } catch (e) {
        toast(e.message || 'Erreur scopes', 'error');
    }
}

async function saveClientRestrictions() {
    const models = Array.from(document.getElementById('cp-models')?.selectedOptions || []).map((option) => option.value);
    const sources = Array.from(document.getElementById('cp-sources')?.selectedOptions || []).map((option) => option.value);
    const plugins = Array.from(document.querySelectorAll('#cp-plugins input:checked')).map((input) => input.value);
    const tools = (document.getElementById('cp-allowed-tools')?.value || '')
        .split(/[,\n]/).map((value) => value.trim()).filter(Boolean);
    try {
        await api(`/admin/clients/${clientPremiumState.id}/restrictions`, {
            method: 'PUT',
            body: JSON.stringify({
                allowed_models: models,
                allowed_sources: sources,
                allowed_plugins: plugins,
                allowed_tools: tools,
            }),
        });
        toast('Restrictions enregistrées', 'success');
        loadClientSecurity();
    } catch (e) {
        toast(e.message || 'Erreur restrictions', 'error');
    }
}

async function saveClientQuota() {
    const rateLimit = Number(document.getElementById('cp-rate-limit')?.value || 0);
    const concurrencyRaw = document.getElementById('cp-concurrency')?.value || '';
    const concurrency = concurrencyRaw === '' ? null : Number(concurrencyRaw);
    const dailyCap = Number(document.getElementById('cp-daily-cap')?.value || 0);
    try {
        await api(`/admin/clients/${clientPremiumState.id}/rate-limit`, {
            method: 'PUT',
            body: JSON.stringify({ rate_limit: rateLimit }),
        });
        await api(`/admin/clients/${clientPremiumState.id}/quota`, {
            method: 'PUT',
            body: JSON.stringify({ concurrency, daily_request_cap: dailyCap }),
        });
        toast('Quotas enregistrés', 'success');
        loadClientSecurity();
    } catch (e) {
        toast(e.message || 'Erreur quotas', 'error');
    }
}

async function loadClientAudit() {
    if (!clientPremiumState.id) return;
    clientPremiumLoading();
    try {
        const data = await api(`/admin/clients/${clientPremiumState.id}/audit?limit=100`);
        const events = data.events || [];
        const body = clientPremiumBody();
        if (!body) return;
        body.innerHTML = `
            <div class="client-premium-section">
                <div class="client-premium-section-title">Export</div>
                <div class="src-actions">
                    <button type="button" class="btn btn-sm btn-secondary" onclick="exportClientLogs('csv')">CSV</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="exportClientLogs('json')">JSON</button>
                </div>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">RGPD</div>
                <div class="src-actions">
                    <button type="button" class="btn btn-sm btn-secondary" onclick="exportClientGdpr()">Export complet</button>
                    <button type="button" class="btn btn-sm btn-danger" onclick="deleteClientData()">Supprimer les donnees</button>
                </div>
                <div class="input-hint">Export : app, conversations, logs, appels et audit. Suppression : donnees de l'app, option app comprise.</div>
            </div>
            <div class="client-premium-section">
                <div class="client-premium-section-title">Historique</div>
                <div class="client-premium-list">
                    ${events.length ? events.map((event) => `
                        <div class="client-premium-row">
                            <span>${escapeHtml(event.event)}</span>
                            <span class="input-hint">${new Date(event.ts * 1000).toLocaleString('fr-FR')}</span>
                        </div>
                        ${event.detail ? `<div class="input-hint">${escapeHtml(event.detail)}</div>` : ''}
                    `).join('') : '<div class="input-hint">Aucun événement.</div>'}
                </div>
            </div>`;
        if (typeof initIcons === 'function') initIcons();
    } catch (e) {
        const body = clientPremiumBody();
        if (body) body.innerHTML = `<div class="premium-empty">Erreur audit : ${escapeHtml(e.message || 'inconnue')}</div>`;
    }
}

function exportClientLogs(format) {
    if (!clientPremiumState.id) return;
    window.open(`/admin/clients/${clientPremiumState.id}/export?format=${format}`, '_blank');
}

function exportClientGdpr() {
    if (!clientPremiumState.id) return;
    window.open(`/admin/clients/${clientPremiumState.id}/gdpr-export`, '_blank');
}

async function deleteClientData() {
    if (!clientPremiumState.id) return;
    if (prompt('Tapez SUPPRIMER pour effacer les donnees de cette app') !== 'SUPPRIMER') return;
    const alsoDelete = window.confirm('Supprimer aussi l\'application ? Annuler = conserver l\'app.');
    toast('Suppression dans 3 s — rechargez la page pour annuler', 'warning');
    await new Promise((resolve) => setTimeout(resolve, 3000));
    try {
        const result = await api(`/admin/clients/${clientPremiumState.id}/gdpr-delete`, {
            method: 'POST',
            body: JSON.stringify({ confirm: 'SUPPRIMER', delete_client: alsoDelete }),
        });
        toast(`Donnees supprimees : ${result.messages || 0} messages, ${result.logs || 0} logs`, 'success');
        if (alsoDelete) {
            if (typeof closeClientPremium === 'function') closeClientPremium();
            if (typeof loadClients === 'function') loadClients();
        } else {
            loadClientAudit();
        }
    } catch (e) {
        toast(e.message || 'Erreur suppression', 'error');
    }
}

clientPremiumInit();
