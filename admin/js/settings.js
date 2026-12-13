let refusalTags = [];

const SETTINGS_ICONS = {
    general: 'user', appearance: 'palette', ai: 'sparkles', account: 'circle-user',
    security: 'shield', integrations: 'plug', modules: 'blocks', plugins: 'puzzle',
    developer: 'code', data: 'database', danger: 'trash-2',
};

function renderSettingsMenu() {
    const menu = $('#settings-mobile-menu');
    if (!menu) return;
    const groups = new Map();
    $$('.settings-sidebar-item[data-settings]').forEach((item) => {
        const group = item.dataset.group || 'Application';
        if (!groups.has(group)) groups.set(group, []);
        groups.get(group).push(item);
    });
    menu.innerHTML = [...groups.entries()].map(([group, items]) => `
        <div class="settings-menu-group">
            <div class="settings-menu-group-title">${group === 'Danger' ? 'Zone danger' : group}</div>
            <div class="settings-menu-list">
                ${items.map((item) => {
                    const section = item.dataset.settings;
                    const label = item.textContent.trim();
                    const icon = SETTINGS_ICONS[section] || 'circle';
                    const danger = group === 'Danger' ? ' danger' : '';
                    return `<button type="button" class="settings-menu-row${danger}" data-settings="${section}">
                        <span class="settings-menu-icon"><i data-lucide="${icon}"></i></span>
                        <span class="settings-menu-label">${label}</span>
                        <span class="settings-menu-chev">›</span>
                    </button>`;
                }).join('')}
            </div>
        </div>`).join('');
    if (typeof initIcons === 'function') initIcons();
    menu.querySelectorAll('.settings-menu-row').forEach((row) => {
        row.addEventListener('click', () => {
            settingsSelect(row.dataset.settings, row.querySelector('.settings-menu-label').textContent);
        });
    });
}

function settingsSelect(section, label) {
    $$('.settings-sidebar-item').forEach((item) => {
        item.classList.toggle('active', item.dataset.settings === section);
    });
    $$('.settings-section').forEach((item) => {
        item.classList.toggle('active', item.id === 'settings-' + section);
    });
    if (window.innerWidth > 768) return;
    const modal = $('#settings-modal');
    if (!modal) return;
    modal.classList.add('mobile-detail');
    const title = $('#settings-modal-title');
    const desc = $('#settings-modal-desc');
    const back = $('#settings-back');
    const fallback = Array.from($$('.settings-sidebar-item')).find((item) => item.dataset.settings === section);
    if (title) title.textContent = label || (fallback ? fallback.textContent.trim() : 'Paramètres');
    if (desc) desc.hidden = true;
    if (back) back.hidden = false;
    const body = $('.settings-modal-body');
    if (body) body.scrollTop = 0;
}

function settingsBackToMenu() {
    const modal = $('#settings-modal');
    if (modal) modal.classList.remove('mobile-detail');
    const title = $('#settings-modal-title');
    const desc = $('#settings-modal-desc');
    const back = $('#settings-back');
    if (title) title.textContent = 'Paramètres';
    if (desc) desc.hidden = false;
    if (back) back.hidden = true;
    const body = $('.settings-modal-body');
    if (body) body.scrollTop = 0;
}

document.addEventListener('DOMContentLoaded', () => {
    $$('.settings-sidebar-item').forEach(item => {
        item.addEventListener('click', () => {
            settingsSelect(item.dataset.settings, item.textContent.trim());
        });
    });
    renderSettingsMenu();

    $$('.radio-card').forEach(card => {
        card.addEventListener('click', () => {
            const group = card.closest('.radio-cards');
            group.querySelectorAll('.radio-card').forEach(c => c.classList.remove('selected'));
            card.classList.add('selected');
            card.querySelector('input').checked = true;
        });
    });

    const tagInput = $('#tag-input-refusal');
    if (tagInput) {
        tagInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ',') {
                e.preventDefault();
                addRefusalTag(tagInput.value.replace(',', ''));
                tagInput.value = '';
            }
            if (e.key === 'Backspace' && !tagInput.value && refusalTags.length > 0) {
                refusalTags.pop();
                renderRefusalTags();
            }
        });
    }

    const prompt = $('#set-system-prompt');
    if (prompt) {
        prompt.addEventListener('input', () => {});
    }
});

async function loadSettings() {
    try {
        const data = await api('/admin/settings');

        $('#set-fullname').value = data.general?.fullname || '';
        $('#set-displayname').value = data.general?.displayname || '';
        $('#set-language').value = data.general?.language || 'fr';
        $('#set-timezone').value = data.general?.timezone || 'Europe/Paris';

        $('#set-system-prompt').value = data.agent?.system_prompt || '';
        $('#set-ai-name').value = data.ai?.name || 'WebSearch Agent';

        const markers = data.agent?.refusal_markers || '';
        refusalTags = markers.split(',').map(s => s.trim()).filter(Boolean);
        renderRefusalTags();

        const appearance = data.appearance || {};
        applyAppearance(appearance);
        $('#set-font-size').value = normalizeFontSize(appearance.font_size);
        $$(`#theme-selector .radio-card`).forEach(c => {
            c.classList.toggle('selected', c.dataset.theme === (appearance.theme || 'dark'));
            c.querySelector('input').checked = c.dataset.theme === (appearance.theme || 'dark');
        });

        const responseStyle = data.ai?.response_style || 'balanced';
        $$(`#response-style-selector .radio-card`).forEach(c => {
            c.classList.toggle('selected', c.dataset.style === responseStyle);
            c.querySelector('input').checked = c.dataset.style === responseStyle;
        });

        const privacy = data.privacy || {};
        const anon = $('#set-anonymize-ip');
        if (anon) anon.checked = privacy.anonymize_ip !== false;
        const retention = $('#set-retention-days');
        if (retention) retention.value = privacy.retention_days || 30;
        if ($('#set-auto-purge')) $('#set-auto-purge').checked = !!privacy.auto_purge;

        const searchSpeed = data.ai?.search_speed || 'normal';
        $$(`#search-speed-selector .radio-card`).forEach(c => {
            c.classList.toggle('selected', c.dataset.speed === searchSpeed);
            c.querySelector('input').checked = c.dataset.speed === searchSpeed;
        });

        initIcons();
        if (typeof loadAIModelSummary === 'function') loadAIModelSummary();
    } catch (e) {
        toast('Erreur de chargement des parametres', 'error');
    }

    loadSessions();
    loadSecurity();
    loadModules();
    loadCatalog();
    loadDeveloper();
    loadDataOverview();
    loadBackups();
    loadUsage();
    loadDangerAudit();
    loadWebhookDeliveries();
}

async function loadAccount() {
    // L'email n'est plus expose : il n'etait lu par aucune fonctionnalite.
}

async function loadSecurity() {
    try {
        const data = await api('/admin/security');
        const toggle2fa = $('#set-2fa');
        if (toggle2fa) toggle2fa.checked = data.two_factor_enabled;
        const badge = document.querySelector('#settings-security .status-badge.warning');
        if (badge) {
            badge.textContent = data.two_factor_enabled ? 'Activee' : 'Non activee';
            badge.className = `status-badge ${data.two_factor_enabled ? 'success' : 'warning'}`;
        }
    } catch (e) { console.error('[settings.js]', e); }
}

async function loadModules() {
    try {
        const data = await api('/admin/modules');
        (data.modules || []).forEach(mod => {
            const card = document.querySelector(`[data-module="${mod.name}"]`);
            if (!card) return;
            const toggle = card.querySelector('input[type="checkbox"]');
            if (!toggle) return;
            toggle.checked = mod.enabled;
            toggle.onchange = function() { toggleModule(mod.name, this.checked); };
        });
    } catch (e) { console.error('[settings.js]', e); }
}

async function toggleModule(name, enabled) {
    try {
        await api(`/admin/modules/${name}/toggle`, {
            method: 'POST',
            body: JSON.stringify({ enabled }),
        });
        toast(`${name} ${enabled ? 'activé' : 'désactivé'}`, 'success');
    } catch (e) {
        toast('Erreur', 'error');
    }
}

// ── Catalogue de plug-ins ──────────────────────────────────────────────
let pluginCatalog = [];
let pluginCatalogPremium = true;
let pluginFilter = 'all';
let pluginEditingId = null;

async function loadCatalog() {
    try {
        const data = await api('/admin/plugins/catalog');
        pluginCatalog = data.plugins || [];
        pluginCatalogPremium = data.premium !== false;
        renderCatalog();
        if (typeof loadCodePlugins === 'function') loadCodePlugins();
    } catch (e) {
        console.error('[settings.js] catalog', e);
        const list = document.getElementById('plugin-catalog-list');
        if (list) list.innerHTML = '<div class="plugin-catalog-empty">Catalogue indisponible.</div>';
    }
}

function pluginTypeLabel(type) {
    return {
        connector: 'Connecteur', mcp: 'Serveur MCP', skill: 'Skill',
        native: 'Intégration native', bundle: 'Connecteur et skills',
    }[type] || type;
}

function catalogFilter(value) {
    renderCatalog();
}

function catalogFilterType(type, btn) {
    pluginFilter = type;
    document.querySelectorAll('.plugin-filter').forEach((b) => {
        b.classList.toggle('active', b === btn);
    });
    renderCatalog();
}

function catalogMatches(p, query) {
    if (pluginFilter !== 'all' && p.type !== pluginFilter) return false;
    const q = (query || '').toLowerCase().trim();
    if (!q) return true;
    return `${p.name} ${p.author} ${p.description} ${p.category}`.toLowerCase().includes(q);
}

function pluginRow(p) {
    const typeLabel = pluginTypeLabel(p.type);
    const status = p.status === 'included' ? 'Inclus'
        : p.status === 'coming_soon' ? 'Bientôt' : '';
    const state = p.installed ? (p.enabled ? 'Actif' : 'Désactivé') : status;
    const logo = p.logo
        ? `<img class="plugin-logo-light" src="${p.logo}" alt="" loading="lazy">` +
          (p.logo_dark ? `<img class="plugin-logo-dark" src="${p.logo_dark}" alt="" loading="lazy">` : '')
        : '<i data-lucide="puzzle"></i>';
    const verified = p.verified ? '<i data-lucide="badge-check" class="plugin-verified" title="Vérifié"></i>' : '';
    const locked = p.locked ? '<span class="plugin-locked">Premium</span>' : '';
    let actions;
    if (!pluginCatalogPremium) {
        actions = p.status === 'included'
            ? '<span class="plugin-included">Inclus</span>'
            : '<span class="plugin-locked">Lecture seule</span>';
    } else if (p.status === 'coming_soon') {
        actions = '<span class="plugin-soon">Bientôt</span>';
    } else if (p.installed) {
        actions = `<label class="toggle"><input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="catalogToggle('${p.id}', this.checked)"><span class="toggle-slider"></span></label>
            <button type="button" class="btn btn-sm btn-secondary" onclick="catalogOpenConfig('${p.id}')">Configurer</button>
            <button type="button" class="btn btn-sm btn-ghost" onclick="catalogTest('${p.id}')">Tester</button>
            <button type="button" class="btn btn-sm btn-ghost" onclick="catalogUninstall('${p.id}')">Supprimer</button>`;
    } else if (p.status === 'included') {
        actions = '<span class="plugin-included">Inclus</span>';
    } else {
        actions = `<button type="button" class="btn btn-sm btn-primary" onclick="catalogOpenConfig('${p.id}')">${p.locked ? 'Premium' : 'Installer'}</button>`;
    }
    return `<div class="plugin-row" data-id="${p.id}">
        <div class="plugin-row-logo">${logo}</div>
        <div class="plugin-row-info">
            <div class="plugin-row-name">${escapeHtml(p.name)} ${verified} ${locked}</div>
            <div class="plugin-row-meta">${typeLabel} · ${escapeHtml(p.author)}${state ? ' · ' + state : ''}</div>
        </div>
        <div class="plugin-row-actions">${actions}</div>
    </div>`;
}

function renderCatalog() {
    const list = document.getElementById('plugin-catalog-list');
    if (!list) return;
    const query = document.getElementById('plugin-catalog-search')?.value || '';
    const items = pluginCatalog.filter((p) => catalogMatches(p, query));
    if (!items.length) {
        list.innerHTML = '<div class="plugin-catalog-empty">Aucun plug-in ne correspond.</div>';
        return;
    }
    const order = ['Inclus', 'Recherche web', 'Productivité', 'Données', 'MCP', 'Skills'];
    let html = '';
    if (!pluginCatalogPremium) {
        html += '<div class="plugin-catalog-empty">Catalogue en lecture seule — une licence Premium est requise pour installer ou configurer un plug-in.</div>';
    }
    const seen = new Set();
    for (const category of order) {
        const rows = items.filter((p) => p.category === category);
        if (!rows.length) continue;
        seen.add(category);
        html += `<div class="plugin-catalog-section"><div class="plugin-catalog-section-title">${escapeHtml(category)}</div>${rows.map(pluginRow).join('')}</div>`;
    }
    const others = items.filter((p) => !seen.has(p.category));
    if (others.length) {
        html += `<div class="plugin-catalog-section"><div class="plugin-catalog-section-title">Autres</div>${others.map(pluginRow).join('')}</div>`;
    }
    list.innerHTML = html;
    if (typeof initIcons === 'function') initIcons();
}

function catalogOpenConfig(id) {
    const p = pluginCatalog.find((x) => x.id === id);
    if (!p) return;
    if (!pluginCatalogPremium) { toast('Catalogue en lecture seule — Premium requis', 'warning'); return; }
    if (p.locked) { toast('Premium requis pour ce plug-in', 'warning'); return; }
    if (p.status === 'coming_soon') { toast('Ce plug-in sera disponible en v2', 'info'); return; }
    pluginEditingId = id;
    const title = document.getElementById('plugin-config-title');
    const sub = document.getElementById('plugin-config-sub');
    const body = document.getElementById('plugin-config-body');
    const save = document.getElementById('plugin-config-save');
    if (title) title.textContent = (p.installed ? 'Configurer ' : 'Installer ') + p.name;
    if (sub) sub.textContent = p.description || '';
    if (save) save.textContent = p.installed ? 'Enregistrer' : 'Installer';
    const fields = p.config || [];
    if (!fields.length) {
        body.innerHTML = '<p class="plugin-config-empty">Aucune configuration requise.</p>';
    } else {
        body.innerHTML = fields.map((f) => {
            const isPwd = f.type === 'password';
            const value = isPwd ? '' : (f.value || '');
            const placeholder = isPwd && f.configured ? '•••••• (configuré)' : (f.hint || '');
            return `<label class="plugin-config-field">
                <span>${escapeHtml(f.label || f.key)}${f.required ? ' *' : ''}</span>
                <input type="${isPwd ? 'password' : 'text'}" data-key="${escapeHtml(f.key)}" value="${escapeHtml(value)}" placeholder="${escapeHtml(placeholder)}" autocomplete="off">
                ${f.hint ? `<small>${escapeHtml(f.hint)}</small>` : ''}
            </label>`;
        }).join('');
    }
    const modal = document.getElementById('plugin-config-modal');
    if (modal && typeof modal.showModal === 'function') modal.showModal();
}

function closePluginConfig() {
    const modal = document.getElementById('plugin-config-modal');
    if (modal && modal.open) modal.close();
    pluginEditingId = null;
}

async function savePluginConfig() {
    if (!pluginEditingId) return;
    const p = pluginCatalog.find((x) => x.id === pluginEditingId);
    if (!p) return;
    const values = {};
    document.querySelectorAll('#plugin-config-body input[data-key]').forEach((inp) => {
        if (inp.value) values[inp.dataset.key] = inp.value;
    });
    try {
        await api(`/admin/plugins/catalog/${pluginEditingId}/install`, {
            method: 'POST',
            body: JSON.stringify({ config: values }),
        });
        toast(`${p.name} ${p.installed ? 'mis à jour' : 'installé'}`, 'success');
        closePluginConfig();
        loadCatalog();
    } catch (e) {
        toast(e.message || 'Erreur', 'error');
    }
}

async function catalogToggle(id, enabled) {
    try {
        await api(`/admin/plugins/catalog/${id}/toggle`, {
            method: 'POST',
            body: JSON.stringify({ enabled }),
        });
        toast(`${id} ${enabled ? 'activé' : 'désactivé'}`, 'success');
        loadCatalog();
    } catch (e) {
        toast('Erreur', 'error');
    }
}

async function catalogTest(id) {
    try {
        const result = await api(`/admin/plugins/catalog/${id}/test`, { method: 'POST' });
        toast(result.message || (result.ok ? 'Configuration valide' : 'Configuration incomplète'),
              result.ok ? 'success' : 'warning');
    } catch (e) {
        toast('Erreur', 'error');
    }
}

async function catalogUninstall(id) {
    if (!confirm('Supprimer ce plug-in ?')) return;
    try {
        await api(`/admin/plugins/catalog/${id}`, { method: 'DELETE' });
        toast('Plug-in supprimé', 'success');
        loadCatalog();
    } catch (e) {
        toast('Erreur', 'error');
    }
}

async function loadDeveloper() {
    try {
        const data = await api('/admin/developer');
        if ($('#set-webhooks')) $('#set-webhooks').checked = data.webhooks_enabled;
        if ($('#set-log-level')) $('#set-log-level').value = data.log_level || 'INFO';
        if ($('#set-log-format')) $('#set-log-format').value = data.log_format || 'text';
        if ($('#set-log-redaction')) $('#set-log-redaction').checked = data.log_redaction !== false;
        if ($('#set-log-sampling')) $('#set-log-sampling').value = data.log_sampling ?? 100;
        if ($('#set-webhook-url')) $('#set-webhook-url').value = data.webhook_url || '';
        if ($('#set-webhook-secret')) $('#set-webhook-secret').placeholder = data.webhook_secret_set ? '•••••• (configuré)' : 'Secret HMAC';
        if ($('#set-webhook-retries')) $('#set-webhook-retries').value = data.webhook_retries ?? 3;
        const events = data.webhook_events || [];
        document.querySelectorAll('.webhook-event').forEach((el) => { el.checked = events.includes(el.value); });
        const flags = data.feature_flags || {};
        const flagMap = { 'flag-streaming': 'streaming', 'flag-rag': 'rag', 'flag-deepsearch': 'deepsearch', 'flag-anonymous': 'anonymous', 'flag-debug': 'debug' };
        Object.entries(flagMap).forEach(([id, key]) => {
            const el = document.getElementById(id);
            if (el) el.checked = !!flags[key];
        });
        const cache = data.cache || {};
        const search = cache.search || {};
        const cacheEl = $('#developer-cache-stats');
        if (cacheEl) cacheEl.textContent = `Agent : ${cache.agent_entries || 0} entrées · Recherche : ${search.entries || 0} entrées (${Math.round((search.hit_rate || 0) * 100)}% hit)`;
        const sys = data.system || {};
        const sysEl = $('#developer-system');
        if (sysEl) sysEl.textContent = `${sys.version || '?'} (${sys.commit || 'dev'}) · ${sys.db_mode || '?'} · Redis ${sys.redis ? (sys.redis_ok ? 'OK' : 'KO') : 'non configuré'} · uptime ${Math.floor((sys.uptime_s || 0) / 60)} min`;

        const limits = data.limits || {};
        const limitsEl = $('#developer-limits');
        if (limitsEl) {
            limitsEl.textContent = `Concurrence LLM ${limits.max_concurrent_llm ?? '?'} · attente ${limits.concurrency_wait_s ?? '?'} s · rate-limit defaut ${limits.rate_limit_default ?? '?'}/min · outils ${limits.tool_timeout ?? '?'} s · synthese ${limits.synthesis_timeout ?? '?'} s`;
        }
        const api = data.api || {};
        const links = $('#developer-api-links');
        if (links) {
            const parts = [];
            if (api.docs_url) parts.push(`<a href="${api.docs_url}" target="_blank" rel="noopener">OpenAPI / Docs</a>`);
            if (api.openapi_url) parts.push(`<a href="${api.openapi_url}" target="_blank" rel="noopener">openapi.json</a>`);
            links.innerHTML = parts.length ? parts.join(' · ') : 'OpenAPI desactive en production.';
        }
        const examples = $('#developer-api-examples');
        if (examples) {
            examples.innerHTML = `<pre style="white-space:pre-wrap;margin:0">${escapeHtml(api.chat_curl || '')}\n${escapeHtml(api.search_curl || '')}</pre>`;
        }
        const mig = data.migrations || {};
        const migEl = $('#developer-migrations');
        if (migEl) {
            migEl.textContent = `Migrations appliquees : ${(mig.applied || []).join(', ') || '—'} · en attente : ${(mig.pending || []).join(', ') || 'aucune'} · Alembic : ${mig.alembic || '—'}`;
        }
        loadDeveloperKeys();
        loadDeveloperRequests();
    } catch (e) { console.error('[settings.js]', e); }
}

function playgroundEndpointChanged() {
    const path = document.getElementById('developer-playground-path')?.value;
    const query = document.getElementById('developer-playground-query');
    if (query) query.style.display = path === '/search' ? 'block' : 'none';
}

async function runPlayground(btn) {
    const path = document.getElementById('developer-playground-path')?.value || '/health';
    const query = document.getElementById('developer-playground-query')?.value || '';
    const out = document.getElementById('developer-playground-result');
    if (btn) btn.disabled = true;
    if (out) out.textContent = 'Appel en cours...';
    try {
        const payload = { path };
        if (path === '/search') payload.query = query;
        const data = await api('/admin/developer/playground', {
            method: 'POST',
            body: JSON.stringify(payload),
        });
        if (out) {
            out.textContent = `HTTP ${data.status} · ${data.latency_ms} ms\n\n${data.body || ''}`;
        }
    } catch (e) {
        if (out) out.textContent = `Echec · ${e.message || 'erreur'}`;
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function loadDeveloperRequests(btn) {
    const host = document.getElementById('developer-requests');
    if (!host) return;
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/developer/requests?limit=50');
        const rows = data.requests || [];
        if (!rows.length) {
            host.textContent = 'Aucune requete enregistree.';
            return;
        }
        host.innerHTML = rows.map((r) => {
            const status = r.status_code || 0;
            const badge = status >= 500 ? 'error' : status >= 400 ? 'warning' : 'success';
            const when = r.timestamp ? new Date(r.timestamp * 1000).toLocaleTimeString() : '—';
            return `<div class="code-plugin-row">
                <div>
                    <div><strong>${escapeHtml(r.method || 'GET')} ${escapeHtml(r.endpoint || '')}</strong></div>
                    <div class="input-hint">${escapeHtml(r.client_id || 'anonyme')} · ${when} · ${r.response_time_ms || 0} ms${r.models_used ? ' · ' + escapeHtml(r.models_used) : ''}</div>
                </div>
                <div><span class="status-badge ${badge}">${status || '—'}</span></div>
            </div>`;
        }).join('');
    } catch (e) {
        host.textContent = 'Requetes indisponibles.';
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function loadDeveloperKeys(btn) {
    const summary = document.getElementById('developer-keys-summary');
    const host = document.getElementById('developer-keys');
    if (!summary || !host) return;
    if (btn) btn.disabled = true;
    try {
        const [dev, providers] = await Promise.all([
            api('/admin/developer'),
            api('/admin/models/providers').catch(() => ({ providers: [] })),
        ]);
        const keys = dev.api_keys || {};
        const configured = Object.entries(keys).filter(([, ok]) => ok).map(([name]) => name);
        const counts = dev.keys_summary || { configured: configured.length, total: Object.keys(keys).length };
        summary.textContent = `${counts.configured}/${counts.total} cles configurees`;
        const providerRows = (providers.providers || []).map((p) => {
            const badge = p.blocked_s > 0
                ? `<span class="status-badge error">Bloque ${Math.ceil(p.blocked_s)} s</span>`
                : p.configured
                    ? '<span class="status-badge success">Configure</span>'
                    : '<span class="status-badge warning">Cle absente</span>';
            return `<div class="models-provider-row"><div class="models-provider-name">${escapeHtml(p.label || p.id)}</div><div class="models-provider-meta">${escapeHtml(p.key_env || '')}</div><div>${badge}</div></div>`;
        }).join('');
        host.innerHTML = `${providerRows || '<div>Aucun provider.</div>'}<div class="settings-form-hint" style="margin-top:8px">Cles configurees : ${configured.length ? configured.map(escapeHtml).join(', ') : 'aucune'}.</div>`;
    } catch (e) {
        host.textContent = 'Cles et providers indisponibles.';
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function applyMigrations(btn) {
    const confirm = prompt('Tapez MIGRER pour appliquer les migrations en attente');
    if (confirm !== 'MIGRER') return;
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/developer/migrations/apply', {
            method: 'POST',
            body: JSON.stringify({ confirm }),
        });
        toast(`Migrations appliquees : ${(result.applied || []).join(', ') || 'aucune'}`, 'success');
        loadDeveloper();
    } catch (e) {
        toast(e.message || 'Erreur migrations', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function vacuumDatabase(btn) {
    const confirm = prompt('Tapez VACUUM pour compacter la base SQLite');
    if (confirm !== 'VACUUM') return;
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/developer/vacuum', {
            method: 'POST',
            body: JSON.stringify({ confirm }),
        });
        toast(`Vacuum : ${result.file} (${Math.round((result.saved_bytes || 0) / 1024)} Ko liberes)`, 'success');
    } catch (e) {
        toast(e.message || 'Erreur vacuum', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

function applyTheme(theme) {
    const root = document.documentElement;
    if (theme === 'light') {
        root.style.setProperty('--bg', '#ffffff');
        root.style.setProperty('--bg-surface', '#f4f4f5');
        root.style.setProperty('--bg-elevated', '#e4e4e7');
        root.style.setProperty('--bg-hover', '#d4d4d8');
        root.style.setProperty('--bg-active', '#a1a1aa');
        root.style.setProperty('--bg-input', '#f4f4f5');
        root.style.setProperty('--bg-sidebar', '#fafafa');
        root.style.setProperty('--border', 'rgba(0,0,0,0.08)');
        root.style.setProperty('--border-hover', 'rgba(0,0,0,0.14)');
        root.style.setProperty('--text', '#18181b');
        root.style.setProperty('--text-secondary', '#52525b');
        root.style.setProperty('--text-muted', '#71717a');
        root.style.setProperty('--text-faint', '#a1a1aa');
        root.style.setProperty('--shadow-xs', '0 1px 2px rgba(0,0,0,0.06)');
        root.style.setProperty('--shadow-sm', '0 2px 4px rgba(0,0,0,0.08)');
        root.style.setProperty('--shadow-md', '0 4px 12px rgba(0,0,0,0.1)');
        root.style.setProperty('--shadow-lg', '0 8px 24px rgba(0,0,0,0.12)');
    } else {
        root.style.removeProperty('--bg');
        root.style.removeProperty('--bg-surface');
        root.style.removeProperty('--bg-elevated');
        root.style.removeProperty('--bg-hover');
        root.style.removeProperty('--bg-active');
        root.style.removeProperty('--bg-input');
        root.style.removeProperty('--bg-sidebar');
        root.style.removeProperty('--border');
        root.style.removeProperty('--border-hover');
        root.style.removeProperty('--text');
        root.style.removeProperty('--text-secondary');
        root.style.removeProperty('--text-muted');
        root.style.removeProperty('--text-faint');
        root.style.removeProperty('--shadow-xs');
        root.style.removeProperty('--shadow-sm');
        root.style.removeProperty('--shadow-md');
        root.style.removeProperty('--shadow-lg');
    }
}

const FONT_SIZES = { small: '14px', medium: '16px', large: '18px' };

function normalizeFontSize(v) {
    if (v === 'small' || v === 'medium' || v === 'large') return v;
    if (v === 14 || v === '14px') return 'small';
    if (v === 18 || v === '18px') return 'large';
    return 'medium';
}

function applyAppearance(appearance) {
    // Source unique : admin/js/appearance.js (theme + variables --chat-*).
    if (typeof applyAppearancePrefs === 'function') {
        applyAppearancePrefs(appearance);
        return;
    }
    applyTheme(appearance?.theme || 'dark');
    const fontSize = normalizeFontSize(appearance?.font_size);
    document.documentElement.style.fontSize = FONT_SIZES[fontSize];
    const wide = appearance?.wide_messages ?? false;
    document.documentElement.classList.toggle('wide-messages', wide);
    document.documentElement.classList.toggle('no-animations', appearance?.animations === false);
}

function renderRefusalTags() {
    const container = $('#tags-refusal');
    const input = $('#tag-input-refusal');
    if (!container || !input) return;

    container.querySelectorAll('.tag').forEach(t => t.remove());

    refusalTags.forEach((tag, i) => {
        const el = document.createElement('span');
        el.className = 'tag';
        el.innerHTML = `${escapeHtml(tag)}<button class="tag-remove" onclick="removeRefusalTag(${i})"><i data-lucide="x"></i></button>`;
        container.insertBefore(el, input);
    });

    initIcons();
}

function addRefusalTag(text) {
    const val = text.trim().toLowerCase();
    if (!val || refusalTags.includes(val)) return;
    refusalTags.push(val);
    renderRefusalTags();
}

function removeRefusalTag(index) {
    refusalTags.splice(index, 1);
    renderRefusalTags();
}

async function saveSettings() {
    const btn = $('#btn-save-settings');
    const btnText = $('#btn-save-text');

    btn.classList.add('saving');
    btn.disabled = true;
    btnText.textContent = 'Sauvegarde...';

    const getSelected = (selector) => {
        const el = document.querySelector(`${selector} .radio-card.selected input`);
        return el ? el.value : null;
    };

    const settings = {
        general: {
            fullname: $('#set-fullname')?.value || '',
            displayname: $('#set-displayname')?.value || '',
            language: $('#set-language')?.value || 'fr',
            timezone: $('#set-timezone')?.value || 'Europe/Paris',
        },
        appearance: {
            theme: getSelected('#theme-selector') || 'dark',
            font_size: $('#set-font-size')?.value || 'medium',
            animations: $('#set-animations')?.checked ?? true,
            wide_messages: $('#set-wide-messages')?.checked ?? false,
        },
        ai: {
            name: $('#set-ai-name')?.value || 'WebSearch Agent',
            response_style: getSelected('#response-style-selector') || 'balanced',
            search_speed: getSelected('#search-speed-selector') || 'normal',
        },
        agent: {
            system_prompt: $('#set-system-prompt')?.value || '',
            refusal_markers: refusalTags.join(','),
        },
        privacy: {
            anonymize_ip: $('#set-anonymize-ip')?.checked ?? true,
            retention_days: parseInt($('#set-retention-days')?.value || '30', 10) || 30,
            auto_purge: $('#set-auto-purge')?.checked ?? false,
        },
    };

    try {
        await api('/admin/settings', {
            method: 'POST',
            body: JSON.stringify(settings),
        });

        btn.classList.remove('saving');
        btn.classList.add('saved');
        btnText.textContent = 'Sauvegarde !';

        toast('Parametres sauvegardes', 'success');

        setTimeout(() => {
            btn.classList.remove('saved');
            btn.disabled = false;
            btnText.textContent = 'Sauvegarder';
        }, 2000);
    } catch (e) {
        btn.classList.remove('saving');
        btn.disabled = false;
        btnText.textContent = 'Sauvegarder';
        toast('Erreur de sauvegarde', 'error');
    }
}

async function changePassword() {
    const current = $('#pw-current')?.value;
    const newPw = $('#pw-new')?.value;
    const confirm = $('#pw-confirm')?.value;
    if (!current || !newPw) { toast('Remplissez tous les champs', 'error'); return; }
    if (newPw !== confirm) { toast('Les mots de passe ne correspondent pas', 'error'); return; }
    if (newPw.length < 6) { toast('Minimum 6 caracteres', 'error'); return; }
    try {
        await api('/admin/account/password', {
            method: 'POST',
            body: JSON.stringify({ current, new: newPw }),
        });
        toast('Mot de passe mis a jour. Les autres sessions ont ete deconnectees.', 'success');
        $('#pw-current').value = '';
        $('#pw-new').value = '';
        $('#pw-confirm').value = '';
    } catch (e) {
        toast(e.message || 'Erreur', 'error');
    }
}

async function loadSessions() {
    try {
        const data = await api('/admin/account/sessions');
        const list = $('#sessions-list');
        if (!list) return;
        list.innerHTML = data.sessions.map(s => `
            <div class="session-item">
                <div class="session-icon"><i data-lucide="${s.is_current ? 'monitor' : 'smartphone'}"></i></div>
                <div class="session-info">
                    <div class="session-device">Session ${s.token_prefix}...</div>
                    <div class="session-meta">Expire dans ${s.expires_in_hours}h</div>
                </div>
                ${s.is_current ? '<span class="session-current">Actuel</span>' :
                    `<button class="btn-danger" style="font-size:11px;padding:4px 10px" onclick="disconnectSession('${s.token_prefix}')">Deconnecter</button>`}
            </div>
        `).join('');
        initIcons();
    } catch (e) { console.error('[settings.js]', e); }
}

async function disconnectSession(prefix) {
    try {
        await api(`/admin/account/sessions/${prefix}`, { method: 'DELETE' });
        toast('Session deconnectee', 'success');
        loadSessions();
    } catch (e) { toast('Erreur', 'error'); }
}

async function toggle2FA(enabled) {
    try {
        const data = await api('/admin/security/2fa', {
            method: 'POST',
            body: JSON.stringify({ enabled }),
        });
        const badge = $('#badge-2fa');
        if (badge) {
            badge.textContent = enabled ? 'Activee' : 'Non activee';
            badge.className = `status-badge ${enabled ? 'success' : 'warning'}`;
        }
        const box = $('#twofa-setup');
        if (box) box.remove();
        if (enabled && data.secret) {
            const panel = document.createElement('div');
            panel.id = 'twofa-setup';
            panel.className = 'settings-form-hint';
            panel.style.marginTop = 'var(--sp-3)';
            panel.innerHTML = `
                <div>Secret TOTP : <code>${escapeHtml(data.secret)}</code></div>
                <div style="margin-top:6px;word-break:break-all">URI :
                    <code>${escapeHtml(data.otpauth || '')}</code></div>
                <div style="margin-top:6px">Ajoute ce secret dans ton application
                    d'authentification, puis reconnecte-toi avec le code a 6 chiffres.</div>`;
            document.querySelector('#settings-security .settings-card')?.appendChild(panel);
            toast('2FA activee', 'success');
        } else {
            toast(enabled ? '2FA activee' : '2FA desactivee', 'success');
        }
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
}

async function saveDeveloper() {
    const events = [...document.querySelectorAll('.webhook-event')]
        .filter((el) => el.checked).map((el) => el.value);
    const flags = {};
    const flagMap = { 'flag-streaming': 'streaming', 'flag-rag': 'rag', 'flag-deepsearch': 'deepsearch', 'flag-anonymous': 'anonymous', 'flag-debug': 'debug' };
    Object.entries(flagMap).forEach(([id, key]) => {
        const el = document.getElementById(id);
        if (el) flags[key] = el.checked;
    });
    const secret = $('#set-webhook-secret')?.value || '';
    const payload = {
        log_level: $('#set-log-level')?.value || 'INFO',
        log_format: $('#set-log-format')?.value || 'text',
        log_redaction: $('#set-log-redaction')?.checked ?? true,
        log_sampling: Number($('#set-log-sampling')?.value ?? 100),
        webhooks_enabled: $('#set-webhooks')?.checked ?? false,
        webhook_url: $('#set-webhook-url')?.value || '',
        webhook_events: events,
        webhook_retries: Number($('#set-webhook-retries')?.value || 3),
        feature_flags: flags,
    };
    if (secret) payload.webhook_secret = secret;
    try {
        await api('/admin/developer', { method: 'POST', body: JSON.stringify(payload) });
        if ($('#set-webhook-secret')) $('#set-webhook-secret').value = '';
        toast('Parametres developpeur sauvegardes', 'success');
        loadDeveloper();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
}

// ── Developpeur : webhooks, caches, systeme ─────────────────────────────
async function testWebhook(btn) {
    const status = document.getElementById('webhook-last-status');
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/developer/webhook/test', { method: 'POST' });
        if (status) status.textContent = result.message || (result.ok ? 'OK' : 'Echec');
        toast(result.ok ? 'Webhook envoye' : (result.message || 'Echec'), result.ok ? 'success' : 'error');
    } catch (e) {
        if (status) status.textContent = e.message || 'Erreur';
        toast(e.message || 'Erreur', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function clearCaches(btn) {
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/developer/cache/clear', { method: 'POST' });
        toast(`Caches vides (${result.agent_entries || 0} agent, ${result.search_entries || 0} recherche)`, 'success');
        loadDeveloper();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function loadDeveloperSystem(btn) {
    if (btn) btn.disabled = true;
    try {
        const sys = await api('/admin/developer/system');
        const el = document.getElementById('developer-system');
        if (el) el.textContent = `${sys.version || '?'} (${sys.commit || 'dev'}) · ${sys.db_mode || '?'} · Redis ${sys.redis ? (sys.redis_ok ? 'OK' : 'KO') : 'non configuré'} · uptime ${Math.floor((sys.uptime_s || 0) / 60)} min`;
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function loadWebhookDeliveries(btn) {
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/developer/webhook/deliveries?limit=20');
        const el = document.getElementById('webhook-deliveries');
        if (!el) return;
        const rows = data.deliveries || [];
        el.innerHTML = rows.length
            ? rows.map((d) => `<div>${new Date((d.ts || 0) * 1000).toLocaleString()} · ${escapeHtml(d.event || '')} · ${d.status || 0} ${d.ok ? '✓' : '✗'}</div>`).join('')
            : 'Aucune livraison.';
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function resetDeveloper(btn) {
    if (!confirm('Reinitialiser les reglages developpeur ?')) return;
    if (btn) btn.disabled = true;
    try {
        await api('/admin/developer/reset', { method: 'POST' });
        toast('Reglages developpeur reinitialises', 'success');
        loadDeveloper();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

// ── Donnees : stockage, export, purge, sauvegardes, usage ───────────────
async function loadDataOverview(btn) {
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/data/overview');
        const sizes = data.sizes || {};
        const disk = data.disk || {};
        const el = document.getElementById('data-sizes');
        if (el) el.textContent = `Data ${sizes.data_mb || 0} Mo · Logs ${sizes.logs_mb || 0} Mo · Corpus ${sizes.corpus_mb || 0} Mo · Backups ${sizes.backups_mb || 0} Mo · Disque libre ${disk.free_mb || 0} Mo`;
        const usage = data.usage || {};
        const uel = document.getElementById('data-usage');
        if (uel) uel.textContent = `${usage.calls || 0} appels · ${(usage.tokens_in || 0) + (usage.tokens_out || 0)} tokens · ${(usage.cost || 0).toFixed(4)} $`;
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function exportDataFormat(btn) {
    const format = document.getElementById('data-export-format')?.value || 'json';
    const days = Number(document.getElementById('data-export-days')?.value || 0);
    if (btn) btn.disabled = true;
    try {
        const response = await fetch(`/admin/data/export?format=${encodeURIComponent(format)}&days=${days}`, { credentials: 'include' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = `nws-export-${new Date().toISOString().slice(0, 10)}.${format}`;
        link.click();
        URL.revokeObjectURL(link.href);
        toast('Export telecharge', 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function purgeData(dryRun, btn) {
    const days = Number(document.getElementById('data-purge-days')?.value || 30);
    if (!dryRun && !confirm(`Purger les donnees de plus de ${days} jours ?`)) return;
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/data/purge', {
            method: 'POST',
            body: JSON.stringify({ days, dry_run: !!dryRun }),
        });
        const el = document.getElementById('data-purge-result');
        const text = `${result.dry_run ? '[simulation] ' : ''}${result.messages || 0} messages, ${result.threads || 0} conversations, ${result.client_logs || 0} logs, ${result.api_calls || 0} appels`;
        if (el) el.textContent = text;
        toast(text, 'success');
        if (!dryRun) loadDataOverview();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function loadUsage(btn) {
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/data/usage?days=30');
        const el = document.getElementById('data-usage');
        if (el) el.textContent = `${data.calls || 0} appels · ${(data.tokens_in || 0) + (data.tokens_out || 0)} tokens · ${(data.cost || 0).toFixed(4)} $ · ${data.llm_errors || 0} erreurs LLM`;
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function createBackup(btn) {
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/data/backup', { method: 'POST' });
        toast(`Sauvegarde ${result.name} (${result.size_mb} Mo)`, 'success');
        loadBackups();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function loadBackups(btn) {
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/data/backups');
        const list = data.backups || [];
        const el = document.getElementById('data-backups');
        if (el) el.textContent = list.length ? `${list.length} sauvegarde(s)` : 'Aucune sauvegarde.';
        const host = document.getElementById('data-backups-list');
        if (host) {
            host.innerHTML = list.length
                ? list.slice(0, 10).map((b) => `<div class="code-plugin-row">
                    <div>
                        <div class="code-plugin-name">${escapeHtml(b.name)}</div>
                        <div class="input-hint">${b.size_mb} Mo · ${b.sha256 ? 'SHA256 verifie' : 'sans checksum'}</div>
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap">
                        <a class="btn btn-sm btn-ghost" href="/admin/data/backups/${encodeURIComponent(b.name)}">Telecharger</a>
                        <button type="button" class="btn btn-sm btn-secondary" onclick="stageRestore('${escapeHtml(b.name)}', this)">Restaurer</button>
                    </div>
                </div>`).join('')
                : 'Aucune sauvegarde.';
        }
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function importData(dryRun, btn) {
    const kind = document.getElementById('data-import-kind')?.value || 'conversations';
    const file = document.getElementById('data-import-file')?.files?.[0];
    const out = document.getElementById('data-import-result');
    if (!file) { if (out) out.textContent = 'Choisir un fichier JSON.'; return; }
    if (btn) btn.disabled = true;
    if (out) out.textContent = 'Lecture...';
    try {
        const data = JSON.parse(await file.text());
        const result = await api('/admin/data/import', {
            method: 'POST',
            body: JSON.stringify({ kind, data, dry_run: !!dryRun }),
        });
        if (out) {
            out.textContent = dryRun
                ? `Validation OK · ${result.threads ?? 0} conversation(s), ${result.messages ?? 0} message(s) · sections ${(result.sections || []).join(', ') || '—'}`
                : `Importe · conversations ${result.threads ?? 0}, messages ${result.messages ?? 0}, sections ${(result.sections || []).join(', ') || '—'}`;
        }
        if (!dryRun) { toast('Import termine', 'success'); loadBackups(); }
    } catch (e) {
        if (out) out.textContent = `Echec · ${e.message || 'JSON invalide'}`;
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function stageRestore(name, btn) {
    const confirm = prompt('Tapez RESTAURER pour preparer la restauration hors ligne');
    if (confirm !== 'RESTAURER') return;
    if (btn) btn.disabled = true;
    try {
        const result = await api(`/admin/data/backups/${encodeURIComponent(name)}/restore`, {
            method: 'POST',
            body: JSON.stringify({ confirm }),
        });
        toast(`Restauration preparee : ${result.path}`, 'success');
    } catch (e) {
        toast(e.message || 'Erreur restauration', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function reindexCorpus(btn) {
    if (!confirm('Reindexer le corpus ?')) return;
    if (btn) btn.disabled = true;
    try {
        await api('/admin/api/corpus/reindex', { method: 'POST' });
        toast('Reindexation lancee', 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function dedupCorpus(btn) {
    if (!confirm('Supprimer les doublons exacts du corpus ?')) return;
    if (btn) btn.disabled = true;
    try {
        await api('/admin/api/corpus/dedup/apply', { method: 'POST' });
        toast('Deduplication effectuee', 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

// ── Zone danger : confirmation par saisie ───────────────────────────────
function dangerConfirm(label) {
    return window.prompt(`Tapez SUPPRIMER pour ${label}`) === 'SUPPRIMER';
}

async function dangerPost(path, payload = {}) {
    toast('Action dans 3 s — rechargez la page pour annuler', 'warning');
    await new Promise((resolve) => setTimeout(resolve, 3000));
    return api(path, { method: 'POST', body: JSON.stringify({ confirm: 'SUPPRIMER', ...payload }) });
}

async function vacuumDanger(btn) {
    const confirm = prompt('Tapez VACUUM pour compacter la base SQLite');
    if (confirm !== 'VACUUM') return;
    if (btn) btn.disabled = true;
    try {
        const result = await api('/admin/danger/vacuum', {
            method: 'POST',
            body: JSON.stringify({ confirm }),
        });
        toast(`Vacuum : ${Math.round((result.saved_bytes || 0) / 1024)} Ko liberes`, 'success');
        loadDangerAudit();
    } catch (e) { toast(e.message || 'Erreur vacuum', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function loadDangerAudit(btn) {
    const host = document.getElementById('danger-audit');
    if (!host) return;
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/danger/audit?limit=50');
        const events = data.events || [];
        host.innerHTML = events.length
            ? events.map((e) => `<div class="code-plugin-row">
                <div>
                    <div class="code-plugin-name">${escapeHtml(e.event)}</div>
                    <div class="input-hint">${e.ts ? new Date(e.ts * 1000).toLocaleString() : ''} · ${escapeHtml(e.client_id || '')}</div>
                </div>
                <div class="input-hint" style="max-width:50%;word-break:break-all">${escapeHtml((e.detail || '').slice(0, 160))}</div>
            </div>`).join('')
            : 'Aucune action enregistree.';
    } catch (e) {
        host.textContent = 'Journal indisponible.';
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function purgeLogs(btn) {
    if (!dangerConfirm('purger les journaux')) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/purge-logs');
        toast(`Journaux purges (${result.client_logs || 0} lignes)`, 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function resetUsage(btn) {
    if (!dangerConfirm("reinitialiser l'usage")) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/reset-usage');
        toast(`Usage reinitialise (${result.api_calls || 0} appels)`, 'success');
        loadDataOverview();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function deleteAllClients(btn) {
    if (!dangerConfirm('supprimer toutes les apps')) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/delete-clients');
        toast(`${result.clients || 0} app(s) supprimee(s)`, 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function rotateKeys(btn) {
    if (!dangerConfirm('regenerer toutes les cles API')) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/rotate-keys');
        const lines = (result.rotated || []).map((x) => `${x.name} : ${x.api_key}`).join('\n');
        window.alert('Nouvelles cles API (copiez-les maintenant) :\n\n' + (lines || 'aucune'));
        toast(`${result.rotated?.length || 0} cle(s) regeneree(s)`, 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function reset2FA(btn) {
    if (!dangerConfirm('desactiver la 2FA')) return;
    const code = prompt('Code de recuperation 2FA (ADMIN_RECOVERY_CODE)');
    if (!code) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/reset-2fa', { recovery_code: code });
        toast(result.warning || '2FA desactivee', 'warning');
        loadSecurity();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function wipeCorpusOverlay(btn) {
    if (!dangerConfirm("vider l'overlay corpus")) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/wipe-corpus-overlay');
        toast(`Overlay vide (${result.removed || 0} elements)`, 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function factoryReset(btn) {
    if (!dangerConfirm('reinitialiser toutes les donnees applicatives')) return;
    if (btn) btn.disabled = true;
    try {
        const result = await dangerPost('/admin/danger/factory-reset');
        toast(result.message || 'Reinitialisation usine effectuee', 'success');
        loadSettings();
        loadDataOverview();
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
    finally { if (btn) btn.disabled = false; }
}

async function exportData() {
    try {
        const data = await api('/admin/data/export');
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `websearch-export-${new Date().toISOString().slice(0,10)}.json`;
        a.click();
        URL.revokeObjectURL(url);
        toast('Export telecharge', 'success');
    } catch (e) { toast('Erreur', 'error'); }
}

async function deleteHistory() {
    if (!confirm('Supprimer tout l\'historique? Cette action est irreversible.')) return;
    try {
        await api('/admin/data/history', { method: 'DELETE' });
        toast('Historique supprime', 'success');
    } catch (e) { toast('Erreur', 'error'); }
}

async function disconnectAll() {
    if (!confirm('Deconnecter toutes les sessions?')) return;
    try {
        const data = await api('/admin/danger/disconnect-all', { method: 'POST' });
        toast(`${data.disconnected} session(s) deconnectee(s)`, 'success');
    } catch (e) { toast('Erreur', 'error'); }
}

async function resetSettings() {
    if (!confirm('Reinitialiser tous les parametres?')) return;
    try {
        await api('/admin/danger/reset', { method: 'POST' });
        toast('Parametres reinitialises', 'success');
        loadSettings();
    } catch (e) { toast('Erreur', 'error'); }
}


async function anonymizeExistingIps(btn) {
    if (!confirm("Masquer les IP de toutes les lignes existantes ? Cette action est irreversible.")) return;
    const label = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.textContent = 'Anonymisation...'; }
    try {
        const result = await api('/admin/api/activity/anonymize-ips', { method: 'POST' });
        toast(`${result.updated || 0} ligne(s) anonymisee(s)`, 'success');
    } catch (e) {
        toast('Anonymisation impossible : ' + (e.message || e), 'error');
        console.error('[settings.js]', e);
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = label; if (typeof initIcons === 'function') initIcons(); }
    }
}
