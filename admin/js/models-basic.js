// Modèles — version gratuite : choisir un modèle parmi Groq / NIM / Cetas.
// Le catalogue complet et les budgets/timeouts restent Premium.

async function loadModelsBasic() {
    const select = document.getElementById('models-basic-current');
    const hint = document.getElementById('models-basic-hint');
    const last = document.getElementById('models-basic-last');
    if (!select) return;
    try {
        const data = await api('/admin/models');
        const free = (data.catalog || []).filter((model) => model.free);
        select.innerHTML = free.length
            ? free.map((model) => {
                const tier = model.tier ? ` · ${model.tier}` : '';
                return `<option value="${escapeHtml(model.id)}">${escapeHtml(model.name)}${tier}</option>`;
            }).join('')
            : '<option value="">Aucun modèle gratuit disponible</option>';
        if (data.current && !free.some((model) => model.id === data.current)) {
            select.insertAdjacentHTML(
                'afterbegin',
                `<option value="${escapeHtml(data.current)}">${escapeHtml(data.current)} (hors offre gratuite)</option>`
            );
        }
        if (data.current) select.value = data.current;
        if (hint) {
            hint.textContent = free.length
                ? `${free.length} modèles gratuits (Groq, NIM, Cetas).`
                : 'Aucun modèle gratuit dans le catalogue.';
        }
        if (last) {
            last.textContent = data.last_served && data.last_served.model
                ? `Dernier modèle servi : ${data.last_served.model}${data.last_served.ts ? ' — ' + timeAgo(Date.parse(data.last_served.ts)) : ''}`
                : 'Aucun appel modèle enregistré pour le moment.';
        }
    } catch (e) {
        if (hint) hint.textContent = 'Catalogue indisponible.';
        console.error('[models-basic.js]', e);
    }
}

async function saveModelsBasic() {
    const select = document.getElementById('models-basic-current');
    if (!select || !select.value) return;
    try {
        await api('/admin/models', {
            method: 'POST',
            body: JSON.stringify({ model: select.value }),
        });
        toast('Modèle enregistré', 'success');
        loadModelsBasic();
    } catch (e) {
        toast(e.message || 'Erreur', 'error');
    }
}
