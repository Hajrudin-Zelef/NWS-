/**
 * Apparence partagee (theme clair/sombre, taille, largeur, animations).
 *
 * Source unique pour le dashboard, la page chat integree et chat.html.
 * Le theme clair doit couvrir AUSSI les variables `--chat-*` : sans elles,
 * les bulles et la zone de saisie restent sombres alors que le texte passe en
 * fonce (illisible).
 */

const APPEARANCE_FONT_SIZES = { small: '14px', medium: '16px', large: '18px' };

const APPEARANCE_LIGHT_VARS = {
    '--bg': '#ffffff',
    '--bg-surface': '#f4f4f5',
    '--bg-elevated': '#e4e4e7',
    '--bg-hover': '#d4d4d8',
    '--bg-active': '#a1a1aa',
    '--bg-input': '#f4f4f5',
    '--bg-sidebar': '#fafafa',
    '--border': 'rgba(0,0,0,0.08)',
    '--border-hover': 'rgba(0,0,0,0.14)',
    '--text': '#18181b',
    '--text-secondary': '#52525b',
    '--text-muted': '#71717a',
    '--text-faint': '#a1a1aa',
    '--chat-bg': '#f6f6f8',
    '--chat-surface': '#ffffff',
    '--chat-surface-hover': '#f0f0f3',
    '--chat-msg-user': '#e8edff',
    '--chat-msg-assistant': '#ffffff',
    '--chat-input-bg': '#ffffff',
    '--chat-input-focus': '#eef2ff',
    '--chat-border': 'rgba(0,0,0,0.10)',
    '--chat-border-focus': 'rgba(59,130,246,0.5)',
    '--chat-glow': 'rgba(59,130,246,0.10)',
    '--chat-glow-strong': 'rgba(59,130,246,0.20)',
};

function normalizeAppearanceFontSize(value) {
    if (value === 'small' || value === 'medium' || value === 'large') return value;
    if (value === 14 || value === '14px') return 'small';
    if (value === 18 || value === '18px') return 'large';
    return 'medium';
}

function applyAppearancePrefs(appearance) {
    const root = document.documentElement;
    const theme = appearance?.theme || 'dark';
    if (theme === 'light') {
        for (const [name, value] of Object.entries(APPEARANCE_LIGHT_VARS)) {
            root.style.setProperty(name, value);
        }
        root.dataset.theme = 'light';
    } else {
        for (const name of Object.keys(APPEARANCE_LIGHT_VARS)) {
            root.style.removeProperty(name);
        }
        root.dataset.theme = 'dark';
    }
    const size = normalizeAppearanceFontSize(appearance?.font_size);
    root.style.fontSize = APPEARANCE_FONT_SIZES[size];
    root.classList.toggle('wide-messages', appearance?.wide_messages === true);
    root.classList.toggle('no-animations', appearance?.animations === false);
}

async function initAppearancePrefs() {
    try {
        const data = await api('/admin/settings');
        applyAppearancePrefs(data.appearance || {});
    } catch (e) {
        console.debug('[appearance] reglages indisponibles', e);
    }
}

/** Affiche le modele de chat reellement configure dans l'entete du chat. */
async function initModelLabel() {
    const label = document.querySelector('.chat-header-model');
    if (!label) return;
    try {
        const data = await api('/admin/models');
        if (data.current) label.textContent = data.current;
    } catch (e) {
        console.debug('[appearance] modele indisponible', e);
    }
}
