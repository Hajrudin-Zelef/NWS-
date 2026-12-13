// Modeles Premium P1 : test reel, etat des providers, budget mensuel.

async function loadModelsP1() {
    loadModelProviders();
    loadModelBudget();
}

async function loadModelProviders() {
    const host = document.getElementById('models-providers');
    if (!host) return;
    try {
        const data = await api('/admin/models/providers');
        const providers = data.providers || [];
        if (!providers.length) {
            host.innerHTML = '<div class="settings-form-hint">Aucun provider connu.</div>';
            return;
        }
        host.innerHTML = providers.map((p) => {
            const badge = p.blocked_s > 0
                ? `<span class="status-badge error">Bloqué ${Math.ceil(p.blocked_s)} s</span>`
                : p.configured
                    ? '<span class="status-badge success">Configuré</span>'
                    : '<span class="status-badge warning">Clé absente</span>';
            const endpoint = p.endpoint ? escapeHtml(p.endpoint) : '—';
            return `<div class="models-provider-row">
                <div class="models-provider-name">${escapeHtml(p.label)}</div>
                <div class="models-provider-meta">${endpoint} · ${p.models || 0} modèle(s) · ${escapeHtml(p.key_env)}</div>
                <div>${badge}</div>
            </div>`;
        }).join('');
    } catch (e) {
        host.innerHTML = '<div class="settings-form-hint">Providers indisponibles.</div>';
        console.error('[models-premium.js] providers', e);
    }
}

async function loadModelBudget() {
    const host = document.getElementById('models-budget');
    if (!host) return;
    try {
        const data = await api('/admin/models');
        const budget = data.budget || {};
        const spent = Number(budget.spent_usd || 0);
        const cap = Number(budget.cap_usd || 0);
        const remaining = Number(budget.remaining_usd || 0);
        const pct = cap > 0 ? Math.min(100, Math.round((spent / cap) * 100)) : 0;
        const state = budget.alert
            ? '<span class="status-badge warning">Alerte ≥ 80 %</span>'
            : '<span class="status-badge success">Sous contrôle</span>';
        const barColor = pct >= 100 ? 'var(--danger)' : pct >= 80 ? 'var(--warning)' : 'var(--success)';
        host.innerHTML = `
            <div class="models-budget-line">
                <strong>${spent.toFixed(4)} $</strong> dépensés sur <strong>${cap.toFixed(2)} $</strong>
                <span class="settings-form-hint">reste ${remaining.toFixed(4)} $ · ${budget.month || '—'}</span>
                ${state}
            </div>
            <div class="models-budget-track"><div class="models-budget-fill" style="width:${pct}%;background:${barColor}"></div></div>
            <div class="settings-form-hint">Le plafond se règle dans DeepSearch. L'alerte est aussi émise par le système d'alertes.</div>`;
    } catch (e) {
        host.innerHTML = '<div class="settings-form-hint">Budget indisponible.</div>';
        console.error('[models-premium.js] budget', e);
    }
}

async function testSelectedModel(btn) {
    const select = document.getElementById('models-current');
    const result = document.getElementById('models-test-result');
    if (!select || !select.value) return;
    if (btn) btn.disabled = true;
    if (result) result.textContent = 'Test en cours...';
    try {
        const data = await api('/admin/models/test', {
            method: 'POST',
            body: JSON.stringify({ model: select.value }),
        });
        if (!result) return;
        if (data.ok) {
            const cost = typeof data.cost_usd === 'number' ? `${data.cost_usd.toFixed(6)} $` : 'coût inconnu';
            result.textContent = `OK · ${data.latency_ms} ms · ${data.provider || '?'} · ${cost}`;
            result.className = 'settings-form-hint';
        } else {
            result.textContent = `Échec · ${data.latency_ms || 0} ms · ${data.message || 'erreur'}`;
            result.className = 'settings-form-hint';
        }
    } catch (e) {
        if (result) result.textContent = `Échec · ${e.message || 'erreur'}`;
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function loadAIModelSummary() {
    const host = document.getElementById('set-ai-model-current');
    if (!host) return;
    try {
        const data = await api('/admin/models');
        const budget = data.budget || {};
        host.textContent = `Modèle : ${data.current || '—'} · budget ${Number(budget.spent_usd || 0).toFixed(4)} $ / ${Number(budget.cap_usd || 0).toFixed(2)} $`;
    } catch (e) {
        host.textContent = 'Modèle indisponible.';
    }
}
