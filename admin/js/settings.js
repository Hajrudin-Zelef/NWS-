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

        const searchSpeed = data.ai?.search_speed || 'normal';
        $$(`#search-speed-selector .radio-card`).forEach(c => {
            c.classList.toggle('selected', c.dataset.speed === searchSpeed);
            c.querySelector('input').checked = c.dataset.speed === searchSpeed;
        });

        initIcons();
    } catch (e) {
        toast('Erreur de chargement des parametres', 'error');
    }

    loadSessions();
    loadSecurity();
    loadModules();
    loadCatalog();
    loadDeveloper();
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
let pluginFilter = 'all';
let pluginEditingId = null;

async function loadCatalog() {
    try {
        const data = await api('/admin/plugins/catalog');
        pluginCatalog = data.plugins || [];
        renderCatalog();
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
    if (p.status === 'coming_soon') {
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
        if ($('#set-webhook-url')) $('#set-webhook-url').value = data.webhook_url || '';
    } catch (e) { console.error('[settings.js]', e); }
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
    try {
        await api('/admin/developer', {
            method: 'POST',
            body: JSON.stringify({
                log_level: $('#set-log-level')?.value || 'INFO',
                webhooks_enabled: $('#set-webhooks')?.checked ?? false,
                webhook_url: $('#set-webhook-url')?.value || '',
            }),
        });
        toast('Parametres developpeur sauvegardes', 'success');
    } catch (e) { toast(e.message || 'Erreur', 'error'); }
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
