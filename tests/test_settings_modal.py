"""Contrats du modal Paramètres (plein écran, sidebar, X)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _html() -> str:
    return (ROOT / "admin" / "index.html").read_text(encoding="utf-8")


def _init() -> str:
    return (ROOT / "admin" / "js" / "init.js").read_text(encoding="utf-8")


def _css() -> str:
    return (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")


def test_settings_is_a_fullscreen_dialog():
    html = _html()
    assert '<dialog class="settings-modal" id="settings-modal"' in html
    assert 'aria-modal="true"' in html
    assert 'id="settings-modal-x"' in html
    assert 'id="page-settings"' not in html, "la page ne doit plus exister"


def test_settings_content_moved_inside_the_dialog():
    html = _html()
    start = html.index('id="settings-modal"')
    end = html.index("</dialog>", start)
    block = html[start:end]
    for needle in ("settings-layout", "settings-sidebar", "settings-content", "settings-save-bar"):
        assert needle in block, needle


def test_nav_opens_the_modal_with_x_and_backdrop():
    init = _init()
    assert "function openSettingsModal" in init
    assert "function closeSettingsModal" in init
    assert "page === 'settings'" in init
    assert "openSettingsModal();" in init
    assert "modal.showModal()" in init
    assert "event.target === modal" in init


def test_modal_is_fullscreen_and_uses_a_mobile_menu():
    css = _css()
    assert re.search(r"\.settings-modal\s*\{[^}]*height:\s*100dvh", css)
    assert re.search(r"\.settings-modal-x\s*\{[^}]*width:\s*44px", css)
    assert ".settings-mobile-menu" in css and ".settings-menu-row" in css
    blocks = re.findall(r"@media\s*\(max-width:\s*768px\)\s*\{(.*?)\n\}", css, re.S)
    joined = "\n".join(blocks)
    assert ".settings-modal.mobile-detail .settings-layout{display:block}" in joined
    assert ".settings-modal.mobile-detail .settings-mobile-menu{display:none}" in joined, \
        "le menu doit s'effacer en détail"


def test_mobile_menu_has_groups_and_back_button():
    html = _html()
    assert 'id="settings-mobile-menu"' in html
    assert 'id="settings-back"' in html
    assert html.count('data-group="Compte"') == 4
    assert html.count('data-group="Application"') == 6
    assert html.count('data-group="Danger"') == 1
    js = (ROOT / "admin" / "js" / "settings.js").read_text(encoding="utf-8")
    for name in ("renderSettingsMenu", "settingsSelect", "settingsBackToMenu"):
        assert f"function {name}" in js
    assert "mobile-detail" in js


def test_settings_free_premium_split():
    html = _html()
    general = html.split('id="settings-general"')[1].split('id="settings-appearance"')[0]
    ai = html.split('id="settings-ai"')[1].split('id="settings-integrations"')[0]
    assert 'id="set-ai-name"' in general
    assert 'id="set-ai-name"' not in ai
    assert 'id="settings-premium-upsell"' in html
    for section in ("ai", "integrations", "modules", "developer", "data"):
        assert f'data-settings="{section}" data-premium-only' in html
        assert f'data-premium-only id="settings-{section}"' in html
    # Le catalogue de plug-ins reste visible en gratuit (lecture seule).
    assert 'data-settings="plugins" data-group="Application"' in html
    assert 'data-premium-only id="settings-plugins"' not in html
    assert 'id="new-app-name"' not in html
    assert 'id="api-clients-list"' not in html
    assert 'id="set-webhook-url"' in html
    assert 'onclick="openSettingsModal()"' in html
    css = _css()
    assert "body:not(.premium-mode) .settings-section[data-premium-only]" in css
    assert "body.premium-mode #settings-premium-upsell" in css
