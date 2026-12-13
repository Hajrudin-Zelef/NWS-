const API_KEY_GROUPS = [
    { id: 'llm', label: 'LLM Provider', icon: 'brain', color: 'primary', openByDefault: true },
    { id: 'web', label: 'Recherche Web', icon: 'search', color: 'secondary' },
    { id: 'gateway', label: 'Passerelle & endpoint custom', icon: 'route', color: 'warning' },
    { id: 'code', label: 'Code, Git & SearXNG', icon: 'git-branch', color: 'danger' },
    { id: 'agent-reach', label: 'Agent Reach', icon: 'globe', color: 'muted' },
];

const API_KEY_FIELDS = [
    // LLM — gratuits
    { id: 'NIM_API_KEY', group: 'llm', tier: 'free', label: 'Nim (NVIDIA)', icon: 'cpu', color: 'success', sub: 'NVIDIA NIM', placeholder: 'nvapi-...' },
    { id: 'OPENROUTER_API_KEY', group: 'llm', tier: 'free', label: 'OpenRouter', icon: 'sparkles', color: 'primary', sub: 'Provider principal', placeholder: 'sk-or-v1-...' },
    { id: 'DEEPSEEK_API_KEY', group: 'llm', tier: 'free', label: 'DeepSeek', icon: 'brain', color: 'primary', sub: 'API DeepSeek', placeholder: 'sk-...' },
    { id: 'GROQ_API_KEY', group: 'llm', tier: 'free', label: 'Groq', icon: 'zap', color: 'warning', sub: 'Inférence rapide', placeholder: 'gsk_...' },
    // LLM — Premium
    { id: 'FREELLM_API_KEY', group: 'llm', tier: 'premium', label: 'FreeLLMAPI / Cetas', icon: 'sparkles', color: 'secondary', sub: 'Gateway Cetas (URL via CETAS_URL)', placeholder: '...' },
    { id: 'MISTRAL_API_KEY', group: 'llm', tier: 'premium', label: 'Mistral', icon: 'wind', color: 'warning', sub: 'API Mistral', placeholder: '...' },
    { id: 'OPENCODE_API_KEY', group: 'llm', tier: 'premium', label: 'OpenCode Go / Zen', icon: 'terminal', color: 'primary', sub: 'Go via LiteLLM (en-tête)', placeholder: 'sk-opencode-...' },
    { id: 'ANTHROPIC_API_KEY', group: 'llm', tier: 'premium', label: 'Anthropic', icon: 'brain', color: 'warning', sub: 'Claude', placeholder: 'sk-ant-...' },
    { id: 'OPENAI_API_KEY', group: 'llm', tier: 'premium', label: 'OpenAI', icon: 'sparkles', color: 'success', sub: 'GPT', placeholder: 'sk-...' },
    { id: 'XAI_API_KEY', group: 'llm', tier: 'premium', label: 'Grok (xAI)', icon: 'zap', color: 'neutral', sub: 'API xAI', placeholder: 'xai-...' },
    { id: 'QWEN_API_KEY', group: 'llm', tier: 'premium', label: 'Qwen (DashScope)', icon: 'cloud', color: 'primary', sub: 'API Qwen', placeholder: 'sk-...' },
    { id: 'MIMO_API_KEY', group: 'llm', tier: 'premium', label: 'Xiaomi Mimo', icon: 'smartphone', color: 'warning', sub: 'API Mimo', placeholder: '...' },
    // Recherche — gratuits
    { id: 'TAVILY_API_KEY', pool: 'TAVILY_API_KEY', group: 'web', tier: 'free', label: 'Tavily', icon: 'zap', color: 'warning', sub: 'Recherche avancee IA', placeholder: 'tvly-...' },
    { id: 'BRAVE_API_KEY', group: 'web', tier: 'free', label: 'Brave Search', icon: 'shield', color: 'primary', sub: 'Moteur recherche prive', placeholder: 'BSA...' },
    { id: 'EXA_API_KEY', group: 'web', tier: 'free', label: 'Exa', icon: 'search', color: 'success', sub: 'Recherche semantique', placeholder: 'exa_xxx' },
    { id: 'YOUCOM_API_KEY', pool: 'YOUCOM_API_KEY', group: 'web', tier: 'free', label: 'You.com', icon: 'search', color: 'warning', sub: 'Recherche web (pool)', placeholder: '...' },
    { id: 'PARALLEL_API_KEY', group: 'web', tier: 'free', label: 'Parallel', icon: 'search', color: 'warning', sub: 'Recherche par objectif', placeholder: '...' },
    { id: 'OXYLABS_API_KEY', group: 'web', tier: 'free', label: 'Oxylabs', icon: 'search', color: 'warning', sub: 'Recherche structuree', placeholder: '...' },
    { id: 'FIRECRAWL_API_KEY', group: 'web', tier: 'free', label: 'Firecrawl', icon: 'flame', color: 'warning', sub: 'Recherche + extraction', placeholder: 'fc-...' },
    // Passerelle / custom — Premium
    { id: 'CETAS_URL', group: 'gateway', tier: 'premium', label: 'Cetas URL', icon: 'route', color: 'secondary', sub: 'Gateway Cetas OpenAI-compatible', placeholder: 'https://votre-gateway/v1', type: 'text' },
    { id: 'LITELLM_URL', group: 'gateway', tier: 'premium', label: 'LiteLLM URL', icon: 'route', color: 'warning', sub: 'Passerelle OpenAI-compatible', placeholder: 'http://127.0.0.1:4000/v1', type: 'text' },
    { id: 'LITELLM_API_KEY', group: 'gateway', tier: 'premium', label: 'LiteLLM API Key', icon: 'key', color: 'warning', sub: 'Clé de la passerelle', placeholder: 'sk-litellm-...' },
    { id: 'LITELLM_MODEL', group: 'gateway', tier: 'premium', label: 'LiteLLM modele', icon: 'cpu', color: 'warning', sub: 'ex. mistral/mistral-large-latest', placeholder: 'mistral/mistral-large-latest', type: 'text' },
    { id: 'CUSTOM_LLM_URL', group: 'gateway', tier: 'premium', label: 'Custom endpoint URL', icon: 'link', color: 'secondary', sub: 'OpenAI-compatible', placeholder: 'https://.../v1', type: 'text' },
    { id: 'CUSTOM_LLM_MODEL', group: 'gateway', tier: 'premium', label: 'Custom modele', icon: 'cpu', color: 'secondary', sub: 'Nom du modele', placeholder: 'mon-modele', type: 'text' },
    { id: 'CUSTOM_LLM_API_KEY', group: 'gateway', tier: 'premium', label: 'Custom API Key', icon: 'key', color: 'secondary', sub: 'Clé de l’endpoint', placeholder: 'sk-...' },
    // Code / SearXNG
    { id: 'SEARXNG_URL', group: 'code', tier: 'free', label: 'SearXNG', icon: 'search', color: 'success', sub: 'Recherche self-hosted', placeholder: 'https://search.inetol.net', type: 'text' },
    { id: 'SEARXNG_API_KEY', group: 'code', tier: 'free', label: 'SearXNG Key', icon: 'key', color: 'success', sub: 'Instance privee', placeholder: 'Instance privee' },
    { id: 'GITHUB_TOKEN', group: 'code', tier: 'premium', label: 'GitHub', icon: 'github', color: 'neutral', sub: 'Token repositories', placeholder: 'ghp_...' },
    // Agent Reach — Premium
    { id: 'JINA_API_KEY', group: 'agent-reach', tier: 'premium', label: 'Jina', icon: 'search', color: 'success', sub: 'Lecture de page (r.jina.ai)', placeholder: 'jina_xxx' },
    { id: 'YT_DLP_COOKIES_FILE', group: 'agent-reach', tier: 'premium', label: 'YouTube', icon: 'video', color: 'success', sub: 'Cookies navigateur pour yt-dlp', placeholder: '~/.agent-reach/youtube_cookies.txt' },
    { id: 'TWITTER_COOKIES_FILE', group: 'agent-reach', tier: 'premium', label: 'Twitter/X', icon: 'twitter', color: 'success', sub: 'Cookies navigateur pour xreach', placeholder: '~/.agent-reach/twitter_cookies.txt' },
    { id: 'XIAOHONGSHU_COOKIES_FILE', group: 'agent-reach', tier: 'premium', label: 'XiaoHongShu', icon: 'share-2', color: 'success', sub: 'Cookies navigateur', placeholder: '~/.agent-reach/xiaohongshu_cookies.txt' },
    { id: 'LINKEDIN_EMAIL', group: 'agent-reach', tier: 'premium', label: 'LinkedIn', icon: 'linkedin', color: 'success', sub: 'Login et mot de passe', placeholder: 'email@linkedin.com' },
    { id: 'LINKEDIN_PASSWORD', group: 'agent-reach', tier: 'premium', label: 'LinkedIn Password', icon: 'lock', color: 'success', sub: 'Mot de passe LinkedIn', placeholder: 'mot de passe' },
    { id: 'BOSSZHIPIN_COOKIES_FILE', group: 'agent-reach', tier: 'premium', label: 'Bosszhipin', icon: 'briefcase', color: 'success', sub: 'Cookies navigateur', placeholder: '~/.agent-reach/bosszhipin_cookies.txt' },
];

const PROVIDER_LOGOS = {
    NIM_API_KEY: '/admin/img/providers/llm/nim.svg',
    OPENROUTER_API_KEY: '/admin/img/providers/llm/openrouter.svg',
    DEEPSEEK_API_KEY: '/admin/img/providers/llm/deepseek.svg',
    GROQ_API_KEY: '/admin/img/providers/llm/groq.png',
    FREELLM_API_KEY: '/admin/img/providers/llm/freellmapi.svg',
    MISTRAL_API_KEY: '/admin/img/providers/llm/mistral.svg',
    OPENCODE_API_KEY: '/admin/img/providers/llm/opencode-go.png',
    ANTHROPIC_API_KEY: '/admin/img/providers/llm/anthropic.svg',
    OPENAI_API_KEY: '/admin/img/providers/llm/openai.png',
    XAI_API_KEY: '/admin/img/providers/llm/grok.png',
    QWEN_API_KEY: '/admin/img/providers/llm/qwen.svg',
    MIMO_API_KEY: '/admin/img/providers/llm/xiaomi-mimo.svg',
    CETAS_URL: '/admin/img/providers/llm/freellmapi.svg',
    LITELLM_URL: '/admin/img/providers/a-part/litellm.svg',
    LITELLM_API_KEY: '/admin/img/providers/a-part/litellm.svg',
    LITELLM_MODEL: '/admin/img/providers/a-part/litellm.svg',
    CUSTOM_LLM_URL: '/admin/img/providers/llm/endpoint-custom.svg',
    CUSTOM_LLM_MODEL: '/admin/img/providers/llm/endpoint-custom.svg',
    CUSTOM_LLM_API_KEY: '/admin/img/providers/llm/endpoint-custom.svg',
    TAVILY_API_KEY: '/admin/img/providers/web-search/tavily.png',
    BRAVE_API_KEY: '/admin/img/providers/web-search/brave.svg',
    EXA_API_KEY: '/admin/img/providers/web-search/exa.png',
    YOUCOM_API_KEY: '/admin/img/providers/web-search/you-com.png',
    PARALLEL_API_KEY: '/admin/img/providers/web-search/parallel.png',
    OXYLABS_API_KEY: '/admin/img/providers/web-search/oxylabs.png',
    FIRECRAWL_API_KEY: '/admin/img/providers/web-search/firecrawl.png',
    SEARXNG_URL: '/admin/img/providers/a-part/searxng.svg',
    SEARXNG_API_KEY: '/admin/img/providers/a-part/searxng.svg',
    JINA_API_KEY: '/admin/img/providers/connecteurs/jina.png',
    YT_DLP_COOKIES_FILE: '/admin/img/providers/connecteurs/youtube.svg',
    TWITTER_COOKIES_FILE: '/admin/img/providers/connecteurs/twitter-x.svg',
    XIAOHONGSHU_COOKIES_FILE: '/admin/img/providers/connecteurs/xiaohongshu.svg',
    LINKEDIN_EMAIL: '/admin/img/providers/connecteurs/linkedin.png',
    LINKEDIN_PASSWORD: '/admin/img/providers/connecteurs/linkedin-password.png',
    BOSSZHIPIN_COOKIES_FILE: '/admin/img/providers/connecteurs/bosszhipin.png',
};

function buildProviderFields(field) {
    const isPassword = field.type !== 'text';
    const eyeBtn = isPassword
        ? '<button type="button" class="apikeys-toggle-vis" onclick="toggleKeyReveal(\'key-' + field.id + '\', this)"><i data-lucide="eye"></i></button>'
        : '';
    const inputType = isPassword ? 'password' : 'text';
    const iconName = isPassword ? 'lock' : 'link';
    const copyBtn = '<button type="button" class="btn btn-sm btn-ghost apikeys-copy-btn" onclick="copyApiKey(\'key-' + field.id + '\')" title="Copier"><i data-lucide="copy" style="width:13px;height:13px"></i></button>';
    var poolBox = '';
    if (field.pool) {
        poolBox = '<div class="apikeys-pool" id="pool-' + field.pool + '"></div>';
    }
    return '<div class="apikeys-field">' +
        '<label class="apikeys-label">' + field.id + '</label>' +
        '<div class="apikeys-input-row-inline">' +
            '<div class="apikeys-input-wrap">' +
                '<i data-lucide="' + iconName + '"></i>' +
                '<input type="' + inputType + '" class="input" id="key-' + field.id + '" placeholder="' + (field.placeholder || '') + '" autocomplete="off" data-full="">' +
                eyeBtn +
            '</div>' +
            copyBtn +
        '</div>' +
        poolBox +
    '</div>';
}

function buildProviderItem(field) {
    const fields = buildProviderFields(field);
    const logo = PROVIDER_LOGOS[field.id] || '';
    const iconClass = logo ? 'has-logo' : (field.color || 'success');
    const iconHtml = logo
        ? '<img class="apikeys-provider-logo" src="' + logo + '" alt="" loading="lazy">'
        : '<i data-lucide="' + (field.icon || 'key') + '"></i>';
    return '<details class="apikeys-provider">' +
        '<summary>' +
            '<div class="apikeys-field-icon ' + iconClass + '">' + iconHtml + '</div>' +
            '<div class="apikeys-field-meta">' +
                '<div class="apikeys-field-name">' + field.label + '</div>' +
                '<div class="apikeys-field-sub">' + (field.sub || '') + '</div>' +
            '</div>' +
            '<span class="nws-state" id="state-' + field.id + '">Clé manquante</span>' +
            '<div class="toggle on" id="toggle-' + field.id + '" onclick="event.stopPropagation(); toggleApiKeyEnabled(\'' + field.id + '\', this)" role="switch" aria-checked="true" tabindex="0"></div>' +
        '</summary>' +
        '<div class="apikeys-provider-body">' +
            fields +
        '</div>' +
    '</details>';
}

function buildAccordionGroup(group, fields) {
    const openAttr = group.openByDefault ? ' open' : '';
    const providers = fields.map(function(f) { return buildProviderItem(f); }).join('');
    var colorVar = group.color === 'muted' ? 'text-muted' : group.color;

    return '<details class="apikeys-group"' + openAttr + '>' +
        '<summary>' +
            '<i data-lucide="' + group.icon + '" style="width:16px;height:16px;color:var(--' + colorVar + ')"></i>' +
            '<span>' + group.label + '</span>' +
            '<span class="apikeys-group-count">' + fields.length + '</span>' +
        '</summary>' +
        '<div class="apikeys-group-body">' +
            providers +
        '</div>' +
    '</details>';
}

function renderAPIKeysForm() {
    var form = document.getElementById('apikeys-form');
    if (!form) return;

    var grouped = {};
    var g, f;
    for (g = 0; g < API_KEY_GROUPS.length; g++) {
        grouped[API_KEY_GROUPS[g].id] = [];
    }
    for (f = 0; f < API_KEY_FIELDS.length; f++) {
        var field = API_KEY_FIELDS[f];
        if (grouped[field.group]) {
            grouped[field.group].push(field);
        }
    }

    var groupsHtml = '';
    for (g = 0; g < API_KEY_GROUPS.length; g++) {
        var group = API_KEY_GROUPS[g];
        if (grouped[group.id] && grouped[group.id].length > 0) {
            groupsHtml += buildAccordionGroup(group, grouped[group.id]);
        }
    }

    var addKeyHtml = '<details class="apikeys-group">' +
        '<summary>' +
            '<i data-lucide="plus-circle" style="width:16px;height:16px;color:var(--text-muted)"></i>' +
            '<span>Ajouter une cle</span>' +
        '</summary>' +
        '<div class="apikeys-group-body">' +
            '<div class="apikeys-add-key-card">' +
                '<div class="apikeys-add-key-row">' +
                    '<div class="apikeys-field" style="flex:0 0 200px">' +
                        '<label class="apikeys-label">Nom de la variable</label>' +
                        '<input type="text" class="input" id="new-key-name" placeholder="MA_CLE_API" autocomplete="off">' +
                    '</div>' +
                    '<div class="apikeys-field" style="flex:1">' +
                        '<label class="apikeys-label">Valeur</label>' +
                        '<div class="apikeys-input-wrap">' +
                            '<i data-lucide="lock"></i>' +
                            '<input type="password" class="input" id="new-key-value" placeholder="votre-cle-api" autocomplete="off">' +
                            '<button type="button" class="apikeys-toggle-vis" onclick="toggleKeyReveal(\'new-key-value\', this)"><i data-lucide="eye"></i></button>' +
                        '</div>' +
                    '</div>' +
                    '<button type="button" class="btn btn-primary" onclick="addNewKey()" style="align-self:flex-end;height:40px;margin-top:auto">' +
                        '<i data-lucide="plus" style="width:14px;height:14px"></i> Ajouter' +
                    '</button>' +
                '</div>' +
            '</div>' +
        '</div>' +
    '</details>';

    var securityHtml = '<div class="apikeys-security-notice">' +
        '<i data-lucide="shield-check" style="width:16px;height:16px;color:var(--success)"></i>' +
        '<span>Cles stockees localement. Jamais partagees. Chiffrement actif.</span>' +
    '</div>';

    var saveHtml = '<div class="apikeys-save-bar">' +
        '<button type="submit" class="btn btn-primary btn-lg" id="apikeys-save-btn">' +
            '<i data-lucide="save"></i>' +
            '<span id="apikeys-save-text">Sauvegarder la configuration</span>' +
        '</button>' +
    '</div>';

    form.innerHTML = groupsHtml + addKeyHtml + securityHtml + saveHtml;
    if (typeof initIcons === 'function') initIcons();
}

function isMaskedApiValue(value) {
    if (!value) return false;
    var v = String(value).trim();
    if (v === '***') return true;
    if (v.indexOf('...') !== -1) return true;
    if (v.indexOf('***') !== -1) return true;
    return false;
}

function setStatusBadgeText(statusBadge, text) {
    var el = statusBadge ? statusBadge.querySelector('span:last-child') : null;
    if (el) el.textContent = text;
}

function isKeyConfigured(value) {
    if (!value) return false;
    var v = String(value).trim();
    if (!v) return false;
    if (v === '***') return true;
    if (v.indexOf('...') !== -1) return true;
    return v.length > 0;
}

function updateServiceStatus(key, value) {
    var toggle = document.getElementById('toggle-' + key);
    if (!toggle) return;
    var configured = isKeyConfigured(value);
    var enabled = toggle.classList.contains('on');
    toggle.setAttribute('aria-checked', enabled);
}

function updateApiKeysStats() {
    var total = API_KEY_FIELDS.length;
    var configured = 0;
    var llm = 0, web = 0;

    for (var i = 0; i < API_KEY_FIELDS.length; i++) {
        var f = API_KEY_FIELDS[i];
        var el = document.getElementById('key-' + f.id);
        var val = el ? el.value : '';
        var ok = isKeyConfigured(val);
        var state = document.getElementById('state-' + f.id);
        if (state) { state.textContent = ok ? 'Configuré' : 'Clé manquante'; state.className = 'nws-state' + (ok ? ' ok' : ''); }
        if (ok) {
            configured++;
            if (f.group === 'llm') llm++;
            if (f.group === 'web') web++;
        }
    }

    var statConnected = document.getElementById('apikeys-stat-connected');
    var statLlm = document.getElementById('apikeys-stat-llm');
    var statWeb = document.getElementById('apikeys-stat-web');
    var statConfigured = document.getElementById('apikeys-configured');
    if (statConnected) statConnected.textContent = configured;
    if (statLlm) statLlm.textContent = llm;
    if (statWeb) statWeb.textContent = web;
    if (statConfigured) statConfigured.textContent = configured + ' / ' + total;

    var statusBadge = document.getElementById('apikeys-status-badge');
    var statusText = document.getElementById('apikeys-stat-status');
    if (statusBadge) {
        if (configured === total) {
            statusBadge.className = 'apikeys-status-badge configured';
            setStatusBadgeText(statusBadge, 'Tout configuré');
            if (statusText) statusText.textContent = 'Complet';
        } else if (configured > 0) {
            statusBadge.className = 'apikeys-status-badge partial';
            setStatusBadgeText(statusBadge, 'Partiel');
            if (statusText) statusText.textContent = 'Partiel';
        } else {
            statusBadge.className = 'apikeys-status-badge missing';
            setStatusBadgeText(statusBadge, 'Aucune clé');
            if (statusText) statusText.textContent = 'Vide';
        }
    }
}

function poolSlotState(k) {
    if (k.state === 'dead') return '<span class="badge badge-danger">morte</span>';
    if (k.state === 'cooldown') return '<span class="badge badge-warning">pause</span>';
    return '<span class="badge badge-success">vivante</span>';
}

function renderPools(pools) {
    Object.keys(pools || {}).forEach(function (base) {
        var box = document.getElementById('pool-' + base);
        if (!box) return;
        var info = pools[base];
        var html = info.keys.map(function (k) {
            return '<div class="apikeys-pool-row">' +
                '<code>' + escapeHtml(k.slot) + '</code> ' +
                '<span>' + escapeHtml(k.masked) + '</span> ' +
                poolSlotState(k) +
                ' <button type="button" class="btn btn-sm btn-ghost" title="Supprimer" onclick="deletePoolKey(\'' + k.slot + '\')">✕</button>' +
                '</div>';
        }).join('');
        var used = info.keys.map(function (k) { return k.slot; });
        var free = null;
        for (var i = 2; i <= 9; i++) {
            if (used.indexOf(base + '_' + i) === -1) { free = base + '_' + i; break; }
        }
        if (free) {
            html += '<div class="apikeys-pool-row">' +
                '<input type="password" class="input" id="key-' + free + '" placeholder="Nouvelle clé (' + free + ')" autocomplete="off" data-full=""> ' +
                '<span class="toggle-desc">sera ajoutée à la sauvegarde</span></div>';
        }
        box.innerHTML = html;
    });
    if (typeof initIcons === 'function') initIcons();
}

async function deletePoolKey(slot) {
    if (!confirm('Supprimer ' + slot + ' ?')) return;
    try {
        var body = {};
        body[slot] = '';
        await api('/admin/env', { method: 'POST', body: JSON.stringify(body) });
        toast(slot + ' supprimee', 'success');
        if (typeof loadAPIKeys === 'function') loadAPIKeys();
    } catch (e) {
        toast('Erreur suppression', 'error');
    }
}

async function loadAPIKeys() {
    try {
        if (typeof renderAPIKeysForm === 'function' && !document.getElementById('key-' + API_KEY_FIELDS[0].id)) {
            renderAPIKeysForm();
        }

        var data = await api('/admin/env');
        var keys = Object.keys(data || {});
        for (var i = 0; i < keys.length; i++) {
            var key = keys[i];
            var value = data[key];
            var el = document.getElementById('key-' + key);
            if (el) {
                el.value = value || '';
                el.setAttribute('data-full', value || '');
            }

            var toggle = document.getElementById('toggle-' + key);
            if (toggle) {
                var enabledKey = key + '_ENABLED';
                var isEnabled = data[enabledKey] !== 'false';
                toggle.className = 'toggle ' + (isEnabled ? 'on' : '');
                toggle.setAttribute('aria-checked', isEnabled);
            }
        }
        try {
            var pools = await api('/admin/sources/pools');
            renderPools(pools);
        } catch (e2) { console.warn('Pools non charges', e2); }
        updateApiKeysStats();
    } catch (e) {
        console.error('Erreur chargement cles API:', e);
        if (typeof toast === 'function') toast('Impossible de charger les cles API', 'error');
    }
}

async function fetchRealKey(key) {
    try {
        var res = await api('/admin/env/' + key + '/reveal');
        return res.value || '';
    } catch (e) {
        console.warn('Reveal impossible pour ' + key, e);
        return '';
    }
}

async function toggleKeyReveal(inputId, btn) {
    var input = document.getElementById(inputId);
    if (!input) return;
    var isPassword = input.type === 'password';

    if (isPassword) {
        if (inputId.indexOf('key-') === 0) {
            var key = inputId.replace('key-', '');
            var val = await fetchRealKey(key);
            if (val) {
                input.value = val;
                input.setAttribute('data-full', val);
            }
        }
        input.type = 'text';
        if (btn) btn.innerHTML = '<i data-lucide="eye-off"></i>';
    } else {
        input.type = 'password';
        input.value = input.getAttribute('data-full') || input.value;
        if (btn) btn.innerHTML = '<i data-lucide="eye"></i>';
    }

    input.focus();
    if (typeof initIcons === 'function') initIcons();
}

async function copyApiKey(inputId) {
    var input = document.getElementById(inputId);
    if (!input) return;
    var key = inputId.replace('key-', '');
    var val = await fetchRealKey(key);
    if (!val) {
        toast('Aucune valeur a copier', 'warning');
        return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(
            function() { toast('Cle copiee', 'success'); },
            function() { fallbackCopy(val); }
        );
    } else {
        fallbackCopy(val);
    }
}

function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.cssText = 'position:fixed;left:-9999px;top:-9999px';
    document.body.appendChild(ta);
    ta.select();
    try {
        document.execCommand('copy');
        toast('Cle copiee', 'success');
    } catch (e) {
        toast('Erreur de copie', 'error');
    }
    ta.remove();
}

function toggleApiKeyEnabled(key, el) {
    var isOn = el.classList.contains('on');
    el.classList.toggle('on');
    el.setAttribute('aria-checked', !isOn);
    toast(key + ' ' + (isOn ? 'desactive' : 'active') + '. Sauvegarde requise.', 'success');
}

function addNewKey() {
    var nameEl = document.getElementById('new-key-name');
    var valueEl = document.getElementById('new-key-value');
    var name = nameEl.value.trim().toUpperCase().replace(/[^A-Z0-9_]/g, '_');
    var value = valueEl.value.trim();

    if (!name) { toast('Nom de variable requis', 'warning'); return; }
    if (!value) { toast('Valeur requise', 'warning'); return; }

    var existing = document.getElementById('key-' + name);
    if (existing) {
        existing.value = value;
        existing.setAttribute('data-full', value);
        toast(name + ' mise a jour', 'success');
    } else {
        var container = document.createElement('div');
        container.className = 'apikeys-field';
        var lbl = document.createElement('label');
        lbl.className = 'apikeys-label';
        lbl.textContent = name;
        var row = document.createElement('div');
        row.className = 'apikeys-input-row-inline';
        var wrap = document.createElement('div');
        wrap.className = 'apikeys-input-wrap';
        var icon = document.createElement('i');
        icon.setAttribute('data-lucide', 'lock');
        var inp = document.createElement('input');
        inp.type = 'password';
        inp.className = 'input';
        inp.id = 'key-' + name;
        inp.placeholder = 'votre-cle-api';
        inp.autocomplete = 'off';
        inp.value = value;
        inp.setAttribute('data-full', value);
        var eyeBtn = document.createElement('button');
        eyeBtn.type = 'button';
        eyeBtn.className = 'apikeys-toggle-vis';
        eyeBtn.onclick = function() { toggleKeyReveal('key-' + name, this); };
        var eyeIcon = document.createElement('i');
        eyeIcon.setAttribute('data-lucide', 'eye');
        eyeBtn.appendChild(eyeIcon);
        wrap.appendChild(icon);
        wrap.appendChild(inp);
        wrap.appendChild(eyeBtn);
        var cpBtn = document.createElement('button');
        cpBtn.type = 'button';
        cpBtn.className = 'btn btn-sm btn-ghost apikeys-copy-btn';
        cpBtn.title = 'Copier';
        cpBtn.onclick = function() { copyApiKey('key-' + name); };
        var cpIcon = document.createElement('i');
        cpIcon.setAttribute('data-lucide', 'copy');
        cpIcon.style.cssText = 'width:13px;height:13px';
        cpBtn.appendChild(cpIcon);
        row.appendChild(wrap);
        row.appendChild(cpBtn);
        container.appendChild(lbl);
        container.appendChild(row);
        var addCard = document.querySelector('.apikeys-add-key-card');
        if (addCard) addCard.parentNode.insertBefore(container, addCard);
        if (typeof initIcons === 'function') initIcons();
        toast(name + ' ajoutee', 'success');
    }

    nameEl.value = '';
    valueEl.value = '';
    valueEl.type = 'password';
    updateApiKeysStats();
}

var apiKeysForm = document.getElementById('apikeys-form');
if (apiKeysForm) {
    apiKeysForm.addEventListener('submit', async function(e) {
        e.preventDefault();
        var saveBtn = document.getElementById('apikeys-save-btn');
        var saveText = document.getElementById('apikeys-save-text');
        if (saveBtn) saveBtn.disabled = true;
        if (saveText) saveText.textContent = 'Enregistrement...';

        var keys = {};
        var inputs = document.querySelectorAll('#apikeys-form input[type="text"], #apikeys-form input[type="password"], #apikeys-form select');
        for (var i = 0; i < inputs.length; i++) {
            var el = inputs[i];
            var key = el.id.replace('key-', '');
            var val = el.value;
            if (val && key !== 'new-key-name' && key !== 'new-key-value') {
                // Ignore masked values to prevent overwriting real secrets
                if (typeof isMaskedApiValue === 'function' && isMaskedApiValue(val)) {
                    continue;
                }
                keys[key] = val;
            }
        }

        for (var j = 0; j < API_KEY_FIELDS.length; j++) {
            var f = API_KEY_FIELDS[j];
            var toggle = document.getElementById('toggle-' + f.id);
            if (toggle) {
                keys[f.id + '_ENABLED'] = toggle.classList.contains('on') ? 'true' : 'false';
            }
        }

        try {
            await api('/admin/env', { method: 'POST', body: JSON.stringify(keys) });
            if (saveText) saveText.textContent = 'Configuration enregistree';
            toast('Configuration sauvegardee', 'success');

            var now = new Date();
            var lastSave = document.getElementById('apikeys-last-save');
            if (lastSave) lastSave.textContent = now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

            setTimeout(function() {
                if (saveText) saveText.textContent = 'Sauvegarder la configuration';
                if (saveBtn) saveBtn.disabled = false;
            }, 2000);
        } catch (err) {
            if (saveText) saveText.textContent = 'Erreur de sauvegarde';
            toast('Erreur de sauvegarde', 'error');

            setTimeout(function() {
                if (saveText) saveText.textContent = 'Sauvegarder la configuration';
                if (saveBtn) saveBtn.disabled = false;
            }, 2000);
        }
    });
}

