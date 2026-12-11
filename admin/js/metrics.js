// ─── Métriques : santé du serveur (cgroup + /proc) ───
const SYSTEM_POLL_MS = 10000;
let systemInterval = null;
let systemActive = false;

function setMetricsLive(ok, label) {
    const dot = $('#metrics-live-badge');
    const text = $('#metrics-live-text');
    if (dot) dot.classList.toggle('connected', !!ok);
    if (text) text.textContent = label || (ok ? 'Live' : 'Hors ligne');
}

function sysBytes(value) {
    const n = Number(value) || 0;
    if (n <= 0) return '—';
    const units = ['o', 'Ko', 'Mo', 'Go', 'To'];
    const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
    return `${(n / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function sysUptime(seconds) {
    const s = Math.max(0, Math.round(Number(seconds) || 0));
    if (s < 60) return `${s} s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m} min`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h} h ${m % 60} min`;
    return `${Math.floor(h / 24)} j ${h % 24} h`;
}

function sysStatus(pct, warn, crit) {
    if (pct == null) return '<span class="act-delta">—</span>';
    if (pct >= crit) return '<span class="act-delta bad">critique</span>';
    if (pct >= warn) return '<span class="act-delta" style="color:var(--warning)">attention</span>';
    return '<span class="act-delta good">ok</span>';
}

function sysTone(pct, warn, crit) {
    if (pct == null) return null;
    if (pct >= crit) return 'var(--act-err)';
    if (pct >= warn) return 'var(--warning)';
    return null;
}

function sysSeries(history, key) {
    return (history || []).map((point) => point[key] || 0);
}

function renderSystemDeps(deps) {
    const box = $('#system-deps');
    if (!box) return;
    const row = (label, dep) => {
        if (!dep || dep.ok === null) {
            return `<div class="metric-row"><span>${label}</span><span class="text-muted">non configuré</span></div>`;
        }
        const color = dep.ok ? 'var(--success)' : 'var(--danger)';
        const ms = dep.ms == null ? '—' : `${dep.ms} ms`;
        return `<div class="metric-row"><span><span class="system-dot" style="background:${color}"></span>${label}</span><span>${dep.ok ? ms : 'hors ligne'}</span></div>`;
    };
    box.innerHTML = row('Base de données', deps.db) + row('SearXNG', deps.searxng);
}

function renderSystemSaturation(current) {
    const box = $('#system-saturation');
    if (!box) return;
    const cpu = current.cpu || {};
    const mem = current.memory || {};
    const pids = current.pids || {};
    const rows = [
        ['Threads', current.threads ?? '—'],
        ['Descripteurs', current.fds ?? '—'],
        ['PIDs', `${pids.current ?? '—'} / ${pids.max ?? '—'}`],
        ['Périodes throttlées', cpu.throttled ?? '—'],
        ['CPU throttlé', `${Math.round(cpu.throttled_ms || 0)} ms`],
        ['OOM kills', mem.oom_kill ?? 0],
    ];
    box.innerHTML = rows.map(([label, value]) => `<div class="metric-row"><span>${label}</span><span>${value}</span></div>`).join('');
}

function renderSystemHealth(data) {
    const current = data.current || {};
    const history = data.history || [];
    const cpu = current.cpu || {};
    const mem = current.memory || {};
    const disk = current.disk || {};
    const temp = current.temperature || null;
    const cpuPct = cpu.pct ?? null;
    const memPct = mem.pct ?? null;
    const diskPct = disk.pct ?? null;
    const tempC = temp ? temp.c : null;

    const cards = [
        actKpi('CPU', cpuPct == null ? '—' : `${Math.round(cpuPct)} %`,
            `${cpu.limit ? cpu.limit + ' cœur alloué' : 'hôte'} · ${sysStatus(cpuPct, 80, 95)}`,
            sysSeries(history, 'cpu'), sysTone(cpuPct, 80, 95)),
        actKpi('Mémoire', memPct == null ? '—' : `${Math.round(memPct)} %`,
            `${sysBytes(mem.used)} / ${sysBytes(mem.total)} · ${sysStatus(memPct, 85, 95)}`,
            sysSeries(history, 'memory'), sysTone(memPct, 85, 95)),
        actKpi('Disque', diskPct == null ? '—' : `${Math.round(diskPct)} %`,
            `${sysBytes(disk.free)} libres · ${sysStatus(diskPct, 85, 95)}`,
            sysSeries(history, 'disk'), sysTone(diskPct, 85, 95)),
        actKpi('Température', tempC == null ? '—' : `${Math.round(tempC)} °C`,
            `${temp ? temp.source : 'non exposée'} · ${sysStatus(tempC, 75, 85)}`,
            sysSeries(history, 'temp'), sysTone(tempC, 75, 85)),
        actKpi('Uptime', sysUptime(current.uptime_s), '<span class="act-delta">processus</span>', [], null),
        actKpi('Concurrence', `${(current.concurrency || {}).active ?? 0} / ${(current.concurrency || {}).limit ?? '—'}`,
            '<span class="act-delta">requêtes en cours</span>', [], null),
    ];
    const box = $('#system-kpis');
    if (box) box.innerHTML = cards.join('');
    renderSystemDeps(current.deps || {});
    renderSystemSaturation(current);
    if (typeof initIcons === 'function') initIcons();
}

function renderSystemResources(data, current) {
    const cache = (data && data.cache) || {};
    const rate = (data && data.rate_limit) || {};
    const row = (label, value) => `<div class="metric-row"><span>${label}</span><span>${value}</span></div>`;
    const cacheBox = $('#system-cache');
    if (cacheBox) {
        const ratePct = cache.hit_rate != null ? `${(cache.hit_rate * 100).toFixed(1)} %` : '—';
        cacheBox.innerHTML = [
            row('Hits', cache.hits ?? '—'),
            row('Misses', cache.misses ?? '—'),
            row('Hit rate', ratePct),
            row('Taille', `${cache.size ?? 0} / ${cache.max_size ?? '—'}`),
        ].join('');
    }
    const rateBox = $('#system-rate');
    if (rateBox) {
        const clients = (rate.top_clients || []).slice(0, 4);
        const clientsHtml = clients.length
            ? clients.map((c) => `<div class="metric-row"><span>${escapeHtml(c.key)}</span><span>${c.count}</span></div>`).join('')
            : '<div class="metric-row"><span>Top clients</span><span class="text-muted">aucun</span></div>';
        rateBox.innerHTML = row('Déclenchements', rate.hits ?? '—')
            + row('Port applicatif', (current && current.port) || '—')
            + clientsHtml;
    }
}

function renderSystemError(error) {
    const notice = $('#metrics-notice');
    if (!notice) return;
    notice.hidden = false;
    const desc = $('#metrics-notice-desc');
    if (desc) {
        desc.textContent = "Impossible de lire la santé du serveur. "
            + (error && error.message ? error.message : 'Réessayez dans quelques secondes.');
    }
}

async function loadSystemHealth() {
    try {
        const [health, resources] = await Promise.allSettled([
            api('/admin/api/system/health'),
            api('/metrics'),
        ]);
        if (health.status !== 'fulfilled') throw health.reason;
        const data = health.value;
        setMetricsLive(true, 'Live');
        const notice = $('#metrics-notice');
        if (notice) notice.hidden = true;
        renderSystemHealth(data);
        renderSystemResources(resources.status === 'fulfilled' ? resources.value : null, data.current || {});
    } catch (error) {
        setMetricsLive(false, 'Hors ligne');
        renderSystemError(error);
        console.error('[metrics.js]', error);
    }
}

function startMetricsPolling() {
    if (systemActive) return;
    systemActive = true;
    setMetricsLive(false, 'En attente');
    loadSystemHealth();
    systemInterval = setInterval(loadSystemHealth, SYSTEM_POLL_MS);
}

function stopMetricsPolling() {
    systemActive = false;
    if (systemInterval) { clearInterval(systemInterval); systemInterval = null; }
    setMetricsLive(false, 'En attente');
}
