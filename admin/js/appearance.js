/**
 * Apparence partagee (theme clair/sombre, taille, largeur, animations).
 *
 * Source unique pour le dashboard, la page chat integree et chat.html.
 * Le theme clair doit couvrir AUSSI les variables `--chat-*` : sans elles,
 * les bulles et la zone de saisie restent sombres alors que le texte passe en
 * fonce (illisible).
 */

const APPEARANCE_FONT_SIZES = { small: '14px', medium: '16px', large: '18px' };

// Les couleurs des thèmes sont dans nws-theme.css ; ici on ne pose que data-theme.

function normalizeAppearanceFontSize(value) {
    if (value === 'small' || value === 'medium' || value === 'large') return value;
    if (value === 14 || value === '14px') return 'small';
    if (value === 18 || value === '18px') return 'large';
    return 'medium';
}

function applyAppearancePrefs(appearance) {
    const root = document.documentElement;
    const theme = appearance?.theme || 'dark';
    if (typeof nwsSetTheme === 'function') nwsSetTheme(theme);
    else root.dataset.theme = theme === 'light' ? 'light' : 'dark';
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
