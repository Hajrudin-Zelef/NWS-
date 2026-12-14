/**
 * Coque NWS : thème clair/sombre (data-theme sur <html>), filtre du menu, statut serveur
 * recopié dans la barre du haut. Aucune dépendance ; chargé sur toutes les pages.
 */
(function () {
    'use strict';
    var KEY = 'nws-theme';

    function setTheme(theme) {
        var t = theme === 'light' ? 'light' : 'dark';
        document.documentElement.dataset.theme = t;
        try { localStorage.setItem(KEY, t); } catch (e) { /* stockage indisponible : thème non mémorisé */ }
        var meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.setAttribute('content', t === 'light' ? '#3a3a3a' : '#121212');
        return t;
    }

    function toggleTheme() {
        var next = setTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
        var sel = document.querySelector('#theme-selector .radio-card[data-theme="' + next + '"]');
        if (sel) {
            document.querySelectorAll('#theme-selector .radio-card').forEach(function (c) {
                c.classList.toggle('selected', c === sel);
                var i = c.querySelector('input'); if (i) i.checked = c === sel;
            });
        }
        // Fusion section par section côté serveur : n'écrase pas les autres réglages.
        if (typeof api === 'function') {
            api('/admin/settings', { method: 'POST', body: JSON.stringify({ appearance: { theme: next } }) })
                .catch(function () { /* thème gardé localement */ });
        }
    }

    function filterNav(q) {
        var needle = (q || '').trim().toLowerCase();
        document.querySelectorAll('.nav-item, .premium-nav-item').forEach(function (el) {
            el.classList.toggle('nws-hidden', !!needle && el.textContent.toLowerCase().indexOf(needle) === -1);
        });
    }

    function mirrorStatus() {
        var src = document.getElementById('server-status-text');
        var dot = document.getElementById('server-dot');
        var dst = document.getElementById('nws-top-status');
        var dstDot = document.getElementById('nws-top-dot');
        if (!src || !dst) return;
        var sync = function () {
            dst.textContent = src.textContent;
            if (dot && dstDot) dstDot.className = dot.className;
        };
        sync();
        new MutationObserver(sync).observe(src, { childList: true, characterData: true, subtree: true });
        if (dot) new MutationObserver(sync).observe(dot, { attributes: true, attributeFilter: ['class'] });
    }

    window.nwsSetTheme = setTheme;
    window.nwsToggleTheme = toggleTheme;
    window.nwsFilterNav = filterNav;

    document.addEventListener('DOMContentLoaded', function () {
        var input = document.getElementById('nws-nav-filter');
        if (input) {
            input.addEventListener('input', function () { filterNav(input.value); });
            input.addEventListener('keydown', function (e) {
                if (e.key === 'Escape') { input.value = ''; filterNav(''); input.blur(); }
                if (e.key === 'Enter') {
                    var first = document.querySelector(
                        (document.body.classList.contains('premium-mode') ? '.premium-nav-item' : '.sidebar .nav-item') + ':not(.nws-hidden)');
                    if (first) { first.click(); input.value = ''; filterNav(''); }
                }
            });
        }
        mirrorStatus();
    });
})();
