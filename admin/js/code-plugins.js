// Plug-ins code v2 : etat, kill switch, liste (installation via API).

async function loadCodePlugins(btn) {
    const card = document.getElementById('code-plugins-card');
    const list = document.getElementById('code-plugins-list');
    const toggle = document.getElementById('set-code-plugins');
    if (!card || !list) return;
    if (typeof pluginCatalogPremium !== 'undefined' && !pluginCatalogPremium) {
        card.style.display = 'none';
        return;
    }
    card.style.display = '';
    if (btn) btn.disabled = true;
    try {
        const data = await api('/admin/code-plugins');
        if (toggle) toggle.checked = !!data.enabled;
        const plugins = data.plugins || [];
        const isolation = data.isolation || {};
        const state = data.public_key_configured
            ? '<span class="status-badge success">Cle publique configuree</span>'
            : '<span class="status-badge warning">Cle publique absente</span>';
        const net = isolation.network_namespace
            ? '<span class="status-badge success">Isolation reseau disponible</span>'
            : '<span class="status-badge warning">Isolation reseau indisponible</span>';
        const rows = plugins.length
            ? plugins.map((p) => `<div class="code-plugin-row">
                <div>
                    <div class="code-plugin-name">${escapeHtml(p.name || p.id)} <span class="input-hint">v${escapeHtml(p.version || '?')}</span></div>
                    <div class="input-hint">${escapeHtml(p.id)} · ${(p.permissions || []).join(', ') || 'aucune permission'}</div>
                </div>
                <div>${p.verified ? '<span class="status-badge success">Verifie</span>' : '<span class="status-badge error">Non verifie</span>'}</div>
            </div>`).join('')
            : '<div class="settings-form-hint">Aucun plug-in code installe.</div>';
        list.innerHTML = `<div class="code-plugins-meta">${state} ${net}</div>${rows}`;
    } catch (e) {
        list.innerHTML = '<div class="settings-form-hint">Plug-ins code indisponibles.</div>';
        console.error('[code-plugins.js]', e);
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function toggleCodePlugins(enabled) {
    try {
        await api('/admin/code-plugins/toggle', {
            method: 'POST',
            body: JSON.stringify({ enabled: !!enabled }),
        });
        toast(enabled ? 'Plug-ins code actives' : 'Plug-ins code desactives', 'success');
        loadCodePlugins();
    } catch (e) {
        toast(e.message || 'Erreur', 'error');
        loadCodePlugins();
    }
}
