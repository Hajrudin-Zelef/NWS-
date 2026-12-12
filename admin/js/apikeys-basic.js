// Clés API gratuites — LLM (Nim, OpenRouter, DeepSeek, Groq) et recherche
// (Tavily, Brave, Exa, You.com, Parallel, Oxylabs, Firecrawl, SearXNG).
// Le reste (providers Premium, pools, révélation, tests, cookies) est dans apikeys.js.

const API_BASIC_GROUPS = [
    { id: 'llm', label: 'LLM Provider' },
    { id: 'web', label: 'Recherche Web' },
    { id: 'code', label: 'SearXNG' },
];

function apikeysBasicFields() {
    return (typeof API_KEY_FIELDS !== 'undefined' ? API_KEY_FIELDS : [])
        .filter((field) => field.tier === 'free');
}

function apikeysBasicFieldHtml(field) {
    const isPassword = field.type !== 'text';
    const logo = (typeof PROVIDER_LOGOS !== 'undefined' && PROVIDER_LOGOS[field.id]) || '';
    const logoHtml = logo
        ? `<img class="apikeys-basic-logo" src="${logo}" alt="" loading="lazy">`
        : '';
    return `
        <div class="apikeys-field">
            <label class="apikeys-label apikeys-label-logo" for="basic-key-${field.id}">${logoHtml}<span>${field.id}</span></label>
            <div class="apikeys-input-row-inline">
                <div class="apikeys-input-wrap">
                    <i data-lucide="${isPassword ? 'lock' : 'link'}"></i>
                    <input type="${isPassword ? 'password' : 'text'}" class="input" id="basic-key-${field.id}"
                        placeholder="${field.placeholder || ''}" autocomplete="off" data-full="">
                </div>
            </div>
            <div class="apikeys-field-sub">${field.sub || ''}</div>
        </div>`;
}

function apikeysBasicRender() {
    const form = document.getElementById('apikeys-basic-form');
    if (!form || form.dataset.ready === '1') return;
    form.dataset.ready = '1';

    const fields = apikeysBasicFields();
    const groups = API_BASIC_GROUPS.map((group) => {
        const items = fields.filter((field) => field.group === group.id);
        if (!items.length) return '';
        return `
            <details class="apikeys-group" open>
                <summary><span>${group.label}</span></summary>
                <div class="apikeys-group-body">${items.map(apikeysBasicFieldHtml).join('')}</div>
            </details>`;
    }).join('');

    form.innerHTML = groups
        + '<div class="apikeys-security-notice"><i data-lucide="shield-check" style="width:16px;height:16px;color:var(--success)"></i><span>Clés stockées localement. Jamais partagées.</span></div>'
        + '<div class="apikeys-save-bar"><button type="submit" class="btn btn-primary btn-lg" id="apikeys-basic-save"><i data-lucide="save"></i> Sauvegarder</button></div>';

    form.addEventListener('submit', apikeysBasicSave);
    if (typeof initIcons === 'function') initIcons();
}

async function apikeysBasicLoad() {
    try {
        const data = await api('/admin/env');
        const fields = apikeysBasicFields();
        let configured = 0;
        fields.forEach((field) => {
            const input = document.getElementById('basic-key-' + field.id);
            const value = data[field.id] || '';
            if (input) {
                input.value = value;
                input.dataset.full = value;
            }
            if (value && value !== '') configured++;
        });

        const status = document.getElementById('apikeys-basic-status');
        if (status) {
            const complete = configured === fields.length;
            const partial = configured > 0 && !complete;
            status.className = 'apikeys-status-badge ' + (complete ? 'configured' : partial ? 'partial' : 'missing');
            const label = status.querySelector('span:last-child');
            if (label) label.textContent = `${configured} / ${fields.length} configurés`;
        }
    } catch (e) {
        const status = document.getElementById('apikeys-basic-status');
        if (status) {
            status.className = 'apikeys-status-badge missing';
            const label = status.querySelector('span:last-child');
            if (label) label.textContent = 'Indisponible';
        }
        if (typeof toast === 'function') toast('Impossible de charger les clés API', 'error');
    }
}

async function apikeysBasicSave(event) {
    event.preventDefault();
    const keys = {};
    apikeysBasicFields().forEach((field) => {
        const input = document.getElementById('basic-key-' + field.id);
        if (!input) return;
        const value = input.value.trim();
        if (!value) return;
        if (typeof isMaskedApiValue === 'function' && isMaskedApiValue(value)) return;
        keys[field.id] = value;
    });

    const button = document.getElementById('apikeys-basic-save');
    if (button) button.disabled = true;
    try {
        await api('/admin/env', { method: 'POST', body: JSON.stringify(keys) });
        if (typeof toast === 'function') toast('Configuration sauvegardée', 'success');
        await apikeysBasicLoad();
    } catch (e) {
        if (typeof toast === 'function') toast('Erreur de sauvegarde : ' + e.message, 'error');
    } finally {
        if (button) button.disabled = false;
    }
}

function apikeysBasicInit() {
    apikeysBasicRender();
    apikeysBasicLoad();
    const open = document.getElementById('apikeys-basic-open');
    if (open && !open.dataset.bound) {
        open.dataset.bound = '1';
        open.addEventListener('click', () => {
            const licensed = typeof premiumIsLicensed === 'function' && premiumIsLicensed();
            if (typeof openPremium === 'function') openPremium(licensed ? 'apikeys' : 'license');
        });
    }
}
