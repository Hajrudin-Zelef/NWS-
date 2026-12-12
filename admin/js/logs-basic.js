// Logs gratuit — diagnostic opérationnel (100 logs / 24 h, sans live).
const LOGS_BASIC = { level: 'all', timer: null, data: [] };

function logsBasicFilter() {
    clearTimeout(LOGS_BASIC.timer);
    LOGS_BASIC.timer = setTimeout(() => loadLogsBasic(), 250);
}

function logsBasicLevel(level, btn) {
    LOGS_BASIC.level = level;
    const group = document.getElementById('logs-basic-levels');
    if (group) {
        group.querySelectorAll('.logs-filter-btn').forEach((b) => b.classList.remove('active'));
    }
    if (btn) btn.classList.add('active');
    loadLogsBasic();
}

function logsBasicTime(ts) {
    if (!ts) return '—';
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return String(ts).slice(11, 19);
    return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

async function loadLogsBasic() {
    const out = document.getElementById('logs-basic-output');
    if (!out) return;
    const params = new URLSearchParams({ limit: '100', minutes: '1440' });
    if (LOGS_BASIC.level !== 'all') params.set('level', LOGS_BASIC.level);
    const q = (document.getElementById('logs-basic-search')?.value || '').trim();
    if (q) params.set('q', q);
    try {
        const data = await api('/admin/logs/v2?' + params.toString());
        LOGS_BASIC.data = data.logs || [];
        const st = data.stats || {};
        const set = (id, value) => {
            const el = document.getElementById(id);
            if (el) el.textContent = value;
        };
        set('logs-basic-total', st.total || 0);
        set('logs-basic-error', st.error || 0);
        set('logs-basic-warn', st.warning || 0);
        set('logs-basic-info', st.info || 0);
        set('logs-basic-updated', new Date().toLocaleTimeString('fr-FR', {
            hour: '2-digit', minute: '2-digit', second: '2-digit',
        }));
        logsBasicRender();
    } catch (e) {
        out.innerHTML = `<div class="logs-empty"><div class="logs-empty-title">Erreur</div><div class="logs-empty-desc">${escapeHtml(e.message)}</div></div>`;
    }
}

function logsBasicRender() {
    const out = document.getElementById('logs-basic-output');
    if (!out) return;
    const rows = LOGS_BASIC.data;
    if (!rows.length) {
        out.innerHTML = '<div class="logs-empty"><div class="logs-empty-title">Aucun événement</div><div class="logs-empty-desc">Aucun log sur cette période.</div></div>';
        return;
    }
    out.innerHTML = `<table class="lg-table vm-table"><thead><tr>
        <th>Heure</th><th>Niveau</th><th>Source</th><th>Message</th>
    </tr></thead><tbody>${rows.map((l) => {
        const time = typeof lgTime === 'function' ? lgTime(l.ts) : logsBasicTime(l.ts);
        return `<tr class="lg-row">
            <td data-l="Heure" class="lg-t">${time}</td>
            <td data-l="Niveau"><span class="lg-lvl lg-${escapeHtml(l.level || 'info')}">${escapeHtml(l.level || '')}</span></td>
            <td data-l="Source" class="lg-cat">${escapeHtml(l.category || '')}</td>
            <td data-l="Message" class="lg-msg">${escapeHtml(l.msg || l.event || '')}</td>
        </tr>`;
    }).join('')}</tbody></table>`;
    if (typeof initIcons === 'function') initIcons();
}

function clearLogsBasic() {
    LOGS_BASIC.data = [];
    ['logs-basic-total', 'logs-basic-error', 'logs-basic-warn', 'logs-basic-info'].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.textContent = '0';
    });
    const updated = document.getElementById('logs-basic-updated');
    if (updated) updated.textContent = '—';
    logsBasicRender();
}
