"""Garde-fou UI premium — structure HTML/JS/CSS du module."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_admin_index_has_premium_entry_and_pages():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    assert 'onclick="openPremium()"' in html
    assert 'id="premium-sidebar"' in html
    for page in ("dashboard", "logs", "activity", "deepsearch", "corpus", "sources", "models", "apps", "metrics", "service", "apikeys", "license"):
        assert f'data-premium-page="{page}"' in html
    assert 'data-premium-page="rag"' not in html
    assert 'id="page-rag"' not in html
    assert 'id="page-premium-sources"' in html
    assert 'id="page-premium-license"' in html
    assert 'id="page-premium-dashboard"' in html
    assert 'id="page-premium-logs"' in html
    assert 'class="page premium-page" id="page-premium-logs"' in html
    assert 'id="page-premium-activity"' in html
    assert 'class="page premium-page" id="page-premium-activity"' in html
    assert 'id="dash-basic-root"' in html
    assert "dashboard-basic.js" in html
    assert "logs-basic.js" in html
    assert "activity-basic.js" in html
    assert "search-basic.js" in html
    assert 'class="page" id="page-deepsearch"' in html
    assert 'class="page premium-page" id="page-premium-deepsearch"' in html
    assert 'class="page" id="page-corpus"' in html
    assert 'class="page premium-page" id="page-premium-corpus"' in html
    assert "corpus-basic.js" in html
    assert 'class="page" id="page-models"' in html
    assert 'class="page premium-page" id="page-premium-models"' in html
    assert "models-basic.js" in html
    assert 'class="page premium-page" id="page-clients"' in html
    assert "clients-premium.js" in html
    assert 'id="client-premium-drawer"' in html
    assert 'class="page" id="page-apikeys"' in html
    assert 'class="page premium-page" id="page-premium-apikeys"' in html
    assert "apikeys-basic.js" in html
    assert 'class="premium-return"' in html
    assert 'class="premium-back-top"' in html
    assert "premium-ui.css" in html
    assert "js/premium.js" in html
    assert 'id="premium-settings-notice"' in html
    assert "Ouvrir le Chat" not in html


def test_premium_js_exposes_contract():
    js = (ROOT / "admin" / "js" / "premium.js").read_text(encoding="utf-8")
    for name in (
        "openPremium",
        "exitPremiumMode",
        "premiumNavigate",
        "premiumActivate",
        "premiumRevoke",
        "premiumRefreshState",
        "premiumIsLicensed",
        "premiumSourcesLoad",
        "premiumSourcesHistory",
        "premiumGoFree",
    ):
        assert f"function {name}" in js
    assert "/premium/license/status" in js
    assert "/premium/license/activate" in js
    assert "sourcesAnalyticsLoad('premium-sources'" in js
    assert "actions: true" in js
    assert "pools: true" in js
    assert "routing: true" in js
    assert "models: 'page-premium-models'" in js


def test_models_basic_contract():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "admin" / "js" / "models-basic.js").read_text(encoding="utf-8")
    free_page = html.split('id="page-models"')[1].split('id="page-premium-models"')[0]
    premium_page = html.split('id="page-premium-models"')[1].split('id="page-clients"')[0]
    for element in ("models-basic-current", "models-basic-hint", "models-basic-last"):
        assert f'id="{element}"' in free_page, element
    assert "set-max-tokens-tool" not in free_page
    assert "openPremium('models')" in free_page
    assert "function loadModelsBasic" in js
    assert "function saveModelsBasic" in js
    assert "/admin/models" in js
    assert ".free" in js
    assert 'id="models-current"' in premium_page
    assert 'id="set-max-tokens-tool"' in premium_page


def test_clients_premium_contract():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "admin" / "js" / "clients-premium.js").read_text(encoding="utf-8")
    base = (ROOT / "admin" / "js" / "clients.js").read_text(encoding="utf-8")
    premium = (ROOT / "admin" / "js" / "premium.js").read_text(encoding="utf-8")
    assert 'id="clients-premium-upsell"' in html
    assert 'id="client-premium-drawer"' in html
    for tab in ("analytics", "security", "audit"):
        assert f'data-cp-tab="{tab}"' in html
    for name in (
        "openClientPremium",
        "loadClientAnalytics",
        "loadClientSecurity",
        "loadClientAudit",
        "saveClientScopes",
        "saveClientRestrictions",
        "saveClientQuota",
        "exportClientLogs",
    ):
        assert f"function {name}" in js
    for endpoint in ("/analytics", "/restrictions", "/quota", "/audit", "/export"):
        assert endpoint in js
    assert "client-premium-btn" in base
    assert "openClientPremium" in base
    assert "apps: 'page-clients'" in premium


def test_metrics_and_services_are_premium():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    premium = (ROOT / "admin" / "js" / "premium.js").read_text(encoding="utf-8")
    init = (ROOT / "admin" / "js" / "init.js").read_text(encoding="utf-8")
    assert 'class="page premium-page" id="page-metrics"' in html
    assert 'class="page premium-page" id="page-service"' in html
    assert 'data-page="metrics"' not in html
    assert 'data-page="service"' not in html
    assert 'data-premium-page="metrics"' in html
    assert 'data-premium-page="service"' in html
    assert "metrics: 'page-metrics'" in premium
    assert "service: 'page-service'" in premium
    assert "premiumNavigate('metrics')" in premium
    assert "stopMetricsPolling" in premium
    assert "page === 'metrics'" not in init


def test_sources_analytics_shared_contract():
    js = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    for token in (
        "/admin/sources",
        "/admin/router",
        "/admin/sources/pools",
        "sourcesAnalyticsLoad",
        "sourcesActionCell",
        "setPaidCap",
        "async function testSource",
        "async function toggleSource",
        "async function setSourceGroup",
        "openSourceDrawer",
        "closeSourceDrawer",
        "source-grid",
        "source-card",
        "source-drawer",
    ):
        assert token in js, token
    assert "actions: false" in js
    assert "actions: true" not in js


def test_source_drawer_contract():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    for element in ("source-drawer", "source-drawer-title", "source-drawer-subtitle",
                    "source-drawer-body", "source-drawer-logo"):
        assert f'id="{element}"' in html, element
    assert "showModal" in js
    assert "closeSourceDrawer" in js
    assert "sourcesView" in js
    assert "data-actions" in js
    assert "source-drawer-actions" in js


def test_free_sources_is_read_only_analytics():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    free_page = html.split('id="page-sources"')[1].split('id="page-deepsearch"')[0]
    assert "Sources Analytics" in free_page
    for element in ("sources-kpis", "sources-list", "sources-banner"):
        assert f'id="{element}"' in free_page, element
    assert 'id="sources-pools"' not in free_page
    assert 'id="sources-routing"' not in free_page
    assert "Pools &amp; rotation" not in free_page
    assert "sourcesHistory" in free_page
    assert 'data-view-key="sources"' not in free_page
    assert 'id="source-drawer"' in html
    assert "sourcesAnalyticsLoad('sources', { actions: false" in js


def test_premium_sources_has_actions_and_diagnostics():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    for element in ("premium-sources-kpis", "premium-sources-list",
                    "premium-sources-pools", "premium-sources-routing"):
        assert f'id="{element}"' in html, element
    assert "Pools &amp; rotation" in html
    assert "sourcesActionCell" in js
    assert "onclick=\"testSource" in js
    assert "onclick=\"toggleSource" in js
    assert "onchange=\"setSourceGroup" in js
    assert "onchange=\"setPaidCap" in js
    assert "source-drawer-actions" in js
    assert "data-actions" in js


def test_premium_css_full_screen():
    css = (ROOT / "admin" / "premium-ui.css").read_text(encoding="utf-8")
    assert "body.premium-mode .premium-sidebar" in css
    assert "body.premium-mode .page:not(.premium-page)" in css
    assert "body.premium-mode .sidebar" in css
    assert ".premium-return" in css
    assert "#page-premium-dashboard .act-spark" in css


def test_dashboard_basic_contract():
    js = (ROOT / "admin" / "js" / "dashboard-basic.js").read_text(encoding="utf-8")
    assert "function loadDashboardBasic" in js
    assert "dash-basic-root" in js
    assert "/admin/api/activity/overview?range=24h" in js


def test_premium_dashboard_uses_activity_tokens():
    css = (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")
    assert "#page-premium-dashboard" in css


def test_premium_activity_uses_activity_tokens():
    css = (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")
    tokens = next(line for line in css.splitlines() if "--act-bd:" in line)
    assert "#page-premium-activity" in tokens


def test_premium_mode_persists_across_refresh():
    js = (ROOT / "admin" / "js" / "premium.js").read_text(encoding="utf-8")
    assert "nws.premiumMode" in js
    assert "nws.premiumPage" in js
    assert "sessionStorage" in js
    assert "premiumClearStored" in js


def test_premium_dashboard_free_links_exit_premium():
    js = (ROOT / "admin" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "function dashGo" in js
    assert "premiumGoFree(page)" in js
    assert "premiumNavigate('activity')" in js


def test_activity_basic_contract():
    js = (ROOT / "admin" / "js" / "activity-basic.js").read_text(encoding="utf-8")
    assert "function loadActivityBasic" in js
    assert "actb-body" in js
    assert "/admin/api/activity/overview?range=24h" in js
    assert "/admin/api/activity/logs" in js
    assert "/admin/api/activity/export" not in js
    assert "activityBasicPage" in js
    assert "limit: 10" in js


def test_activity_journal_paginates_by_10():
    js = (ROOT / "admin" / "js" / "activity.js").read_text(encoding="utf-8")
    assert "limit: 10" in js


def test_view_mode_assets_and_switches():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    assert "view-mode.css" in html
    assert "view-mode.js" in html
    for key in ("activity-calls", "logs-basic", "logs-premium",
                "clients", "corpus-overview"):
        assert f'data-view-key="{key}"' in html, key
    assert 'data-view-key="sources"' not in html
    assert 'data-view-key="premium-sources"' not in html
    assert 'data-view-key="activity-calls"' in html
    assert 'data-view-default="mini"' in html
    js = (ROOT / "admin" / "js" / "view-mode.js").read_text(encoding="utf-8")
    for mode in ("mini", "detail", "list"):
        assert f"id: '{mode}'" in js
    assert 'data-view-key="activity-journal"' in (ROOT / "admin" / "js" / "activity.js").read_text(encoding="utf-8")
    assert 'data-view-key="dash-journal"' in (ROOT / "admin" / "js" / "dashboard.js").read_text(encoding="utf-8")


def test_view_mode_tables_contract():
    for name in ("activity-basic.js", "activity.js", "logs-basic.js", "logs.js", "dashboard.js"):
        js = (ROOT / "admin" / "js" / name).read_text(encoding="utf-8")
        assert "vm-table" in js, name
    corpus = (ROOT / "admin" / "js" / "corpus" / "overview.js").read_text(encoding="utf-8")
    assert "corpus-table vm-table" in corpus


def test_logs_basic_contract():
    js = (ROOT / "admin" / "js" / "logs-basic.js").read_text(encoding="utf-8")
    assert "function loadLogsBasic" in js
    assert "logs-basic-output" in js
    assert "/admin/logs/v2" in js


def test_search_basic_contract():
    js = (ROOT / "admin" / "js" / "search-basic.js").read_text(encoding="utf-8")
    assert "function searchBasicRun" in js
    assert "srch-results" in js
    assert "/search?" in js
    assert "/deepsearch" not in js


def test_corpus_basic_contract():
    js = (ROOT / "admin" / "js" / "corpus-basic.js").read_text(encoding="utf-8")
    assert "function corpusBasicInit" in js
    assert "/admin/api/corpus/stats" in js
    assert "corpusb-state" in js
    assert "openPremium('corpus')" in js
    assert "openPremium('license')" in js


def test_apikeys_basic_contract():
    basic = (ROOT / "admin" / "js" / "apikeys-basic.js").read_text(encoding="utf-8")
    assert "function apikeysBasicInit" in basic
    assert "tier === 'free'" in basic
    assert "/admin/env" in basic
    full = (ROOT / "admin" / "js" / "apikeys.js").read_text(encoding="utf-8")
    for key in ("FIRECRAWL_API_KEY", "NIM_API_KEY", "GROQ_API_KEY",
                "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "LITELLM_URL",
                "CUSTOM_LLM_URL"):
        assert key in full, key
