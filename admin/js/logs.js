/* logs.js — Logs premium : tableau + panneau de detail lateral */
let logInterval = null;
let logsPaused = false;
let logsData = [];
let logsFiltered = [];
let logsCurrentLevel = 'all';
let logsCurrentCategory = 'all';
let logsCurrent = null;
let logsSig = '';
let logsTimer = null;
let logsKeyBound = false;
let logsMode = 'system';
let logsWin = null;
let logsChartSig = '';
let lgBuckets = [];
let lgBucketSec = 0;

(function injectLogsCss() {
    if (document.getElementById('lg-css')) return;
    const s = document.createElement('style');
    s.id = 'lg-css';
    s.textContent = `
#log-output.lg-host{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:0;overflow:auto;max-height:calc(100vh - 330px);min-height:240px}
.lg-table{width:100%;border-collapse:collapse;font-size:12.5px}
.lg-table th{position:sticky;top:0;z-index:1;background:#fafafa;color:#6b7280;font-weight:500;font-size:11.5px;text-align:left;padding:10px 12px;border-bottom:1px solid #e5e7eb;white-space:nowrap}
.lg-row{cursor:pointer;border-bottom:1px solid #f1f5f9;transition:background .12s}
.lg-row:hover{background:#f8fafc}
.lg-row.sel{background:#eff6ff}
.lg-row td{padding:8px 12px;vertical-align:middle}
.lg-t,.lg-rid,.lg-num,.lg-ev{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px;white-space:nowrap;color:#475569}
.lg-num{text-align:right}
.lg-lvl{display:inline-flex;align-items:center;gap:6px;font-size:11px;font-weight:500;padding:2px 8px;border-radius:999px}
.lg-lvl::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.lg-info{color:#2563eb;background:#eff6ff}
.lg-warning{color:#b45309;background:#fffbeb}
.lg-error{color:#dc2626;background:#fef2f2}
.lg-debug{color:#6b7280;background:#f3f4f6}
.lg-cat{font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;color:#64748b}
.lg-msg{color:#0f172a;max-width:480px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lg-st{font-family:ui-monospace,Menlo,monospace;font-size:11.5px}
.lg-s2{color:#16a34a}.lg-s3{color:#2563eb}.lg-s4{color:#b45309}.lg-s5{color:#dc2626}
.lg-slow{color:#b45309!important}.lg-vslow{color:#dc2626!important;font-weight:600}
.lg-tabs{display:flex;gap:4px;margin:0 0 12px}
.lg-tab{border:1px solid #e5e7eb;background:#fff;border-radius:999px;padding:6px 16px;font-size:13px;cursor:pointer;color:#475569}
.lg-tab:hover{background:#f8fafc}
.lg-tab.active{background:#0f172a;color:#fff;border-color:#0f172a}
.lg-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;padding:14px}
.lg-card{border:1px solid #eef2f7;border-radius:12px;padding:12px 14px;background:#fafbfc}
.lg-card b{display:block;font-size:20px;color:#0f172a;font-weight:600}
.lg-card span{font-size:11.5px;color:#94a3b8}
.lg-sub{padding:2px 14px 6px;font-size:12px;font-weight:600;color:#0f172a}
.lg-ok{color:#16a34a;background:#f0fdf4}
.lg-chart{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:12px 14px;margin:0 0 12px}
.lg-ch-h{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#64748b;margin-bottom:8px}
.lg-bars{display:flex;align-items:flex-end;gap:2px;height:64px}
.lg-bar{flex:1;display:flex;flex-direction:column;justify-content:flex-end;cursor:pointer;min-width:2px;border-radius:2px;overflow:hidden;background:#f8fafc}
.lg-bar:hover{opacity:.65}
.lg-bar.on{outline:2px solid #0f172a;outline-offset:1px}
.lg-bar i{display:block;width:100%}
.lg-ax{display:flex;justify-content:space-between;font-size:10.5px;color:#94a3b8;margin-top:4px}
.lg-empty{padding:56px 20px;text-align:center;color:#94a3b8;font-size:13px}
#lg-overlay{position:fixed;inset:0;background:rgba(15,23,42,.28);opacity:0;pointer-events:none;transition:opacity .2s;z-index:900}
#lg-overlay.open{opacity:1;pointer-events:auto}
#lg-drawer{position:fixed;top:0;right:0;bottom:0;width:min(520px,100vw);background:#fff;box-shadow:-12px 0 40px rgba(15,23,42,.14);transform:translateX(100%);transition:transform .25s cubic-bezier(.2,.8,.2,1);z-index:901;display:flex;flex-direction:column}
#lg-drawer.open{transform:none}
.lg-dh{display:flex;align-items:center;justify-content:space-between;padding:10px 14px;border-bottom:1px solid #eef2f7}
.lg-dh-r{display:flex;gap:2px}
.lg-ibtn{border:0;background:transparent;cursor:pointer;padding:5px 9px;border-radius:8px;color:#64748b;font-size:16px;line-height:1}
.lg-ibtn:hover{background:#f1f5f9;color:#0f172a}
.lg-db{overflow:auto;padding:0 20px 32px}
.lg-title{padding:18px 0 14px;border-bottom:1px solid #f1f5f9}
.lg-title h3{margin:0 0 4px;font-size:15px;font-weight:600;color:#0f172a;word-break:break-word}
.lg-title p{margin:0;font-size:12px;color:#94a3b8}
.lg-sec{padding:16px 0;border-bottom:1px solid #f1f5f9}
.lg-sec h4{margin:0 0 10px;font-size:12.5px;font-weight:600;color:#0f172a}
.lg-kv{display:grid;grid-template-columns:130px 1fr;gap:8px 12px;font-size:12.5px;padding:3px 0}
.lg-kv span:first-child{color:#94a3b8}
.lg-kv span:last-child{color:#0f172a;word-break:break-all}
.lg-mono{font-family:ui-monospace,Menlo,monospace}
.lg-pre{background:#f8fafc;border:1px solid #eef2f7;border-radius:10px;padding:12px;font-size:11.5px;overflow:auto;max-height:300px;white-space:pre-wrap;word-break:break-all;font-family:ui-monospace,Menlo,monospace;margin:0}
.lg-acts{display:flex;gap:8px;flex-wrap:wrap;padding-top:12px}
.lg-btn{border:1px solid #e5e7eb;background:#fff;border-radius:8px;padding:5px 10px;font-size:12px;cursor:pointer;color:#334155}
.lg-btn:hover{background:#f8fafc}
.lg-rel{display:flex;gap:10px;align-items:center;padding:7px 8px;border-radius:8px;cursor:pointer;font-size:12px}
.lg-rel:hover{background:#f8fafc}
.lg-rel .lg-msg{max-width:none;flex:1}
/* ── Responsive ───────────────────────────────────────────────────────── */
@media (max-width: 900px){
  #log-output.lg-host{max-height:none;min-height:300px}
}
@media (max-width: 700px){
  #log-output.lg-host{border-radius:10px}
  .lg-table{table-layout:fixed;width:100%;font-size:12px}
  .lg-table th,.lg-row td{padding:7px 8px}
  .lg-table th:nth-child(1){width:76px}
  .lg-table th:nth-child(2){width:66px}
  .lg-table th:nth-child(4){width:88px}
  .lg-table th:nth-child(7){width:66px}
  .lg-table th:nth-child(3),.lg-table th:nth-child(6),.lg-table th:nth-child(8),
  .lg-row td:nth-child(3),.lg-row td:nth-child(6),.lg-row td:nth-child(8){display:none}
  .lg-msg{max-width:0;width:auto}
  .lg-kv{grid-template-columns:1fr;gap:2px 0}
  .lg-kv span:first-child{font-size:11px}
  .lg-tabs{overflow-x:auto}
  .lg-cards{gap:8px;padding:10px}
  .lg-pre{max-height:220px}
}
`;
    document.head.appendChild(s);
})();

function lgTime(ts) {
    const d = new Date(ts);
    if (isNaN(d)) return ts || '';
    return d.toLocaleTimeString('fr-FR', { hour12: false }) + '.' + String(d.getMilliseconds()).padStart(3, '0');
}
function lgFull(ts) {
    const d = new Date(ts);
    return isNaN(d) ? (ts || '') : d.toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'medium' });
}
function lgDur(ms) {
    if (ms === null || ms === undefined || ms === '') return '—';
    ms = Number(ms);
    if (isNaN(ms)) return '—';
    return ms >= 1000 ? (ms / 1000).toFixed(2) + ' s' : Math.round(ms) + ' ms';
}
function lgDurCls(ms, llm) { ms = Number(ms); const a = llm ? 10000 : 1000, r = llm ? 20000 : 3000; return ms > r ? 'lg-vslow' : ms > a ? 'lg-slow' : ''; }
function lgSummary(l) {
    if (l.stream === 'access') return ((l.method || '') + ' ' + (l.route || '')).trim();
    return l.msg || '';
}
function lgStatusCls(s) { return s ? 'lg-s' + String(s)[0] : ''; }

function setLogLevel(level, btn) {
    logsCurrentLevel = level;
    btn.closest('.logs-filter-group').querySelectorAll('.logs-filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    fetchLogs(true);
}

function setLogCategory(category, btn) {
    logsCurrentCategory = category;
    btn.closest('.logs-filter-group').querySelectorAll('.logs-filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    fetchLogs(true);
}

function filterLogs() {
    clearTimeout(logsTimer);
    logsTimer = setTimeout(() => fetchLogs(true), 300);
}

function startLogs() {
    logsPaused = false;
    $('#btn-logs-start').classList.add('hidden');
    $('#btn-logs-stop').classList.remove('hidden');
    $('#logs-live-badge').classList.add('connected');
    fetchLogs(true);
    if (logInterval) clearInterval(logInterval);
    logInterval = setInterval(fetchLogs, 3000);
}

async function fetchLogs(force) {
    if (logsPaused && force !== true) return;
    lgEnsureTabs();
    const inf = logsMode === 'inference';
    const p = new URLSearchParams({ limit: inf ? '1000' : '300' });
    if (inf) p.set('event_prefix', 'llm.');
    else {
        if (logsCurrentLevel !== 'all') p.set('level', logsCurrentLevel);
        if (logsCurrentCategory !== 'all') p.set('category', logsCurrentCategory);
    }
    const q = ($('#logs-search')?.value || '').trim();
    if (q) p.set('q', q);
    if ($('#logs-noise')?.checked) p.set('noise', '1');
    if (logsWin) { p.set('ts_from', logsWin.from); p.set('ts_to', logsWin.to); }
    const r = $('#logs-range')?.value;
    if (r && r !== '0') p.set('minutes', r);
    try {
        const data = await api('/admin/logs/v2?' + p.toString());
        logsData = data.logs || [];
        logsFiltered = logsData;
        renderChart(data.buckets || [], data.bucket_s || 0);
        const st = data.stats || {};
        $('#logs-count-total').textContent = st.total || 0;
        $('#logs-count-error').textContent = st.error || 0;
        $('#logs-count-warn').textContent = st.warning || 0;
        $('#logs-count-info').textContent = st.info || 0;
        $('#logs-last-update').textContent = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        renderLogs();
    } catch (e) { console.error('[logs.js]', e); }
}

function stopLogs() {
    logsPaused = true;
    if (logInterval) { clearInterval(logInterval); logInterval = null; }
    $('#btn-logs-start').classList.remove('hidden');
    $('#btn-logs-stop').classList.add('hidden');
    $('#logs-live-badge').classList.remove('connected');
}

function clearLogs() {
    stopLogs();
    logsData = [];
    logsFiltered = [];
    logsSig = '';
    ['total', 'error', 'warn', 'info'].forEach(k => { $('#logs-count-' + k).textContent = '0'; });
    $('#logs-last-update').textContent = '—';
    renderLogs();
}

function downloadLogs() {
    if (!logsData.length) return;
    const blob = new Blob([logsData.map(l => JSON.stringify(l.data)).join('\n')], { type: 'application/x-ndjson' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `logs-${new Date().toISOString().slice(0, 10)}.jsonl`;
    a.click();
    URL.revokeObjectURL(url);
    toast('Logs telecharges', 'success');
}

function renderLogs() {
    const box = $('#log-output');
    if (!box) return;
    box.classList.add('lg-host');
    const sig = logsMode + '|' + logsData.length + '|' + (logsData[0]?.id || '') + '|' + (logsData[logsData.length - 1]?.id || '') + '|' + (logsCurrent?.id || '');
    if (sig === logsSig) return;
    logsSig = sig;
    if (logsMode === 'inference') { renderInference(box); return; }

    if (!logsData.length) {
        box.innerHTML = '<div class="lg-empty">Aucun evenement pour ces filtres.</div>';
        return;
    }
    const rows = logsData.map(l => {
        const sel = logsCurrent && logsCurrent.id === l.id ? ' sel' : '';
        const rid = l.request_id ? escapeHtml(String(l.request_id).slice(0, 8)) : '—';
        const ev = l.event && l.event !== '-' ? escapeHtml(l.event) : '—';
        return `<tr class="lg-row${sel}" onclick="openLogDetail('${l.id}')">
            <td data-l="Heure" class="lg-t">${lgTime(l.ts)}</td>
            <td data-l="Niveau"><span class="lg-lvl lg-${l.level}">${l.level}</span></td>
            <td data-l="Source" class="lg-cat">${escapeHtml(l.category)}</td>
            <td data-l="Événement" class="lg-ev">${ev}</td>
            <td data-l="Message" class="lg-msg" title="${escapeHtml(lgSummary(l))}">${escapeHtml(lgSummary(l))}</td>
            <td data-l="Statut" class="lg-st ${lgStatusCls(l.status)}">${l.status || ''}</td>
            <td data-l="Durée" class="lg-num ${lgDurCls(l.duration_ms)}">${lgDur(l.duration_ms)}</td>
            <td data-l="Request" class="lg-rid">${rid}</td>
        </tr>`;
    }).join('');
    box.innerHTML = `<table class="lg-table vm-table"><thead><tr>
        <th>Heure</th><th>Niveau</th><th>Source</th><th>Evenement</th><th>Message</th><th>Statut</th><th style="text-align:right">Duree</th><th>Request</th>
    </tr></thead><tbody>${rows}</tbody></table>`;
}

/* ───────── Drawer detail ───────── */
function lgEnsureDrawer() {
    if (document.getElementById('lg-drawer')) return;
    const ov = document.createElement('div');
    ov.id = 'lg-overlay';
    ov.onclick = closeLogDetail;
    const dr = document.createElement('aside');
    dr.id = 'lg-drawer';
    document.body.appendChild(ov);
    document.body.appendChild(dr);
    if (!logsKeyBound) {
        logsKeyBound = true;
        document.addEventListener('keydown', e => {
            if (!document.getElementById('lg-drawer')?.classList.contains('open')) return;
            if (e.key === 'Escape') closeLogDetail();
            else if (e.key === 'ArrowDown') { e.preventDefault(); lgNav(1); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); lgNav(-1); }
        });
    }
}

function lgKv(k, v, mono) {
    if (v === null || v === undefined || v === '') return '';
    const val = typeof v === 'object' ? JSON.stringify(v) : String(v);
    return `<div class="lg-kv"><span>${k}</span><span class="${mono ? 'lg-mono' : ''}">${escapeHtml(val)}</span></div>`;
}
function lgSec(title, body) {
    return body ? `<div class="lg-sec"><h4>${title}</h4>${body}</div>` : '';
}

function openLogDetail(id) {
    const l = logsData.find(x => x.id === id);
    if (!l) return;
    lgEnsureDrawer();
    logsCurrent = l;
    logsSig = '';
    renderLogs();
    renderLogDetail();
    document.getElementById('lg-overlay').classList.add('open');
    document.getElementById('lg-drawer').classList.add('open');
}

function closeLogDetail() {
    document.getElementById('lg-overlay')?.classList.remove('open');
    document.getElementById('lg-drawer')?.classList.remove('open');
    logsCurrent = null;
    logsSig = '';
    renderLogs();
}

function lgNav(step) {
    if (!logsCurrent) return;
    const i = logsData.findIndex(x => x.id === logsCurrent.id);
    const n = logsData[i + step];
    if (n) openLogDetail(n.id);
}

function renderLogDetail() {
    const l = logsCurrent;
    const dr = document.getElementById('lg-drawer');
    if (!l || !dr) return;
    const d = l.data || {};
    const used = new Set(['ts', 'level', 'logger', 'event', 'msg', 'request_id']);
    const take = (keys) => keys.map(k => { used.add(k); return lgKv(k, d[k], true); }).join('');

    const reqBody = take(['method', 'route', 'path', 'status']) + lgKv('duree', l.duration_ms != null ? lgDur(l.duration_ms) : '', true) + take(['duration_ms', 'client', 'ip', 'user']);
    const llmBody = take(['model', 'provider', 'prompt_tokens', 'completion_tokens', 'cost_usd', 'fallback', 'kind', 'origin']);
    const errBody = take(['exc_type', 'exc_msg', 'error_type', 'reason']) +
        (d.stack ? `<pre class="lg-pre" style="margin-top:8px">${escapeHtml(String(d.stack))}</pre>` : '');
    used.add('stack');
    const ctxBody = Object.keys(d).filter(k => !used.has(k)).map(k => lgKv(k, d[k], true)).join('');

    const related = l.request_id ? logsData.filter(x => x.request_id === l.request_id && x.id !== l.id).slice(0, 30) : [];
    const relBody = related.map(x => `<div class="lg-rel" onclick="openLogDetail('${x.id}')">
        <span class="lg-t">${lgTime(x.ts)}</span><span class="lg-lvl lg-${x.level}">${x.level}</span>
        <span class="lg-msg">${escapeHtml(lgSummary(x))}</span></div>`).join('');

    const title = l.event && l.event !== '-' ? l.event : (l.msg || '').slice(0, 90);
    const i = logsData.findIndex(x => x.id === l.id);

    dr.innerHTML = `
    <div class="lg-dh">
        <span class="lg-lvl lg-${l.level}">${l.level}</span>
        <div class="lg-dh-r">
            <button class="lg-ibtn" title="Precedent (↑)" onclick="lgNav(-1)" ${i <= 0 ? 'disabled' : ''}>‹</button>
            <button class="lg-ibtn" title="Suivant (↓)" onclick="lgNav(1)" ${i >= logsData.length - 1 ? 'disabled' : ''}>›</button>
            <button class="lg-ibtn" title="Fermer (Echap)" onclick="closeLogDetail()">×</button>
        </div>
    </div>
    <div class="lg-db">
        <div class="lg-title"><h3>${escapeHtml(title)}</h3><p>${escapeHtml(lgFull(l.ts))}${l.duration_ms != null ? ' · ' + lgDur(l.duration_ms) : ''}</p></div>
        ${lgSec('Resume', lgKv('niveau', l.level) + lgKv('flux', l.stream) + lgKv('source', l.category) + lgKv('evenement', l.event !== '-' ? l.event : '', true) + lgKv('logger', d.logger, true) + lgKv('message', l.msg) + lgKv('request_id', l.request_id, true) +
            `<div class="lg-acts">
                ${l.request_id ? '<button class="lg-btn" onclick="lgCopy(logsCurrent.request_id)">Copier l\'ID</button><button class="lg-btn" onclick="lgFilterRid()">Filtrer sur cet ID</button>' : ''}
                <button class="lg-btn" onclick="lgCopy(JSON.stringify(logsCurrent.data, null, 2))">Copier JSON</button>
            </div>`)}
        ${lgSec('Requete', reqBody)}
        ${lgSec('LLM', llmBody)}
        ${lgSec('Erreur', errBody)}
        ${lgSec('Contexte', ctxBody)}
        ${lgSec('Payload', `<pre class="lg-pre">${escapeHtml(JSON.stringify(d, null, 2))}</pre>`)}
        ${lgSec('Logs lies (' + related.length + ')', relBody)}
    </div>`;
}

function lgCopy(text) {
    const done = () => toast('Copie', 'success');
    if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done, () => {});
        return;
    }
    const t = document.createElement('textarea');
    t.value = text; t.style.cssText = 'position:fixed;opacity:0';
    document.body.appendChild(t); t.select();
    try { document.execCommand('copy'); done(); } catch (e) { console.error(e); }
    t.remove();
}

function lgFilterRid() {
    if (!logsCurrent?.request_id) return;
    const inp = $('#logs-search');
    if (inp) inp.value = logsCurrent.request_id;
    closeLogDetail();
    fetchLogs(true);
}


/* ───────── Onglets + vue Inference ───────── */
function lgEnsureTabs() {
    if (document.getElementById('lg-tabs')) return;
    const box = $('#log-output');
    if (!box || !box.parentNode) return;
    const t = document.createElement('div');
    t.id = 'lg-tabs';
    t.className = 'lg-tabs';
    t.innerHTML = '<button class="lg-tab active" data-m="system" onclick="setLogsMode(\'system\')">Systeme</button>' +
                  '<button class="lg-tab" data-m="inference" onclick="setLogsMode(\'inference\')">Inference</button>';
    box.parentNode.insertBefore(t, box);
}

function setLogsMode(m) {
    logsMode = m;
    logsSig = '';
    const _st = $('#logs-stats'); if (_st) _st.style.display = m === 'inference' ? 'none' : '';
    const _ch = $('#lg-chart'); if (_ch) _ch.style.display = m === 'inference' ? 'none' : '';
    document.querySelectorAll('#lg-tabs .lg-tab').forEach(b => b.classList.toggle('active', b.dataset.m === m));
    document.querySelectorAll('#page-premium-logs .logs-filter-group').forEach(g => { g.style.display = m === 'inference' ? 'none' : ''; });
    if (logsCurrent) closeLogDetail();
    fetchLogs(true);
}

function lgMoney(v) {
    v = Number(v);
    if (!v) return '—';
    return v < 0.0001 ? '<$0.0001' : '$' + v.toFixed(v < 1 ? 4 : 2);
}
function lgNum(v) {
    if (v === null || v === undefined || v === '') return '—';
    return Number(v).toLocaleString('fr-FR');
}

function renderInference(box) {
    const rows = logsData;
    if (!rows.length) {
        box.innerHTML = '<div class="lg-empty">Aucun appel IA pour ces filtres.</div>';
        return;
    }
    let ok = 0, err = 0, cost = 0, tin = 0, tout = 0, dsum = 0, dn = 0;
    const byM = {};
    rows.forEach(l => {
        const d = l.data || {};
        const isErr = l.event === 'llm.call.error';
        if (isErr) err++; else ok++;
        cost += Number(d.cost_usd) || 0;
        tin += Number(d.prompt_tokens) || 0;
        tout += Number(d.completion_tokens) || 0;
        if (!isErr && l.duration_ms != null) { dsum += Number(l.duration_ms) || 0; dn++; }
        const m = d.model || 'inconnu';
        const o = byM[m] || (byM[m] = { calls: 0, err: 0, cost: 0, tok: 0 });
        o.calls++; if (isErr) o.err++;
        o.cost += Number(d.cost_usd) || 0;
        o.tok += (Number(d.prompt_tokens) || 0) + (Number(d.completion_tokens) || 0);
    });
    const avg = dn ? lgDur(dsum / dn) : '—';
    const cards = `<div class="lg-cards">
        <div class="lg-card"><b>${rows.length}</b><span>Appels</span></div>
        <div class="lg-card"><b style="color:${err ? '#dc2626' : '#0f172a'}">${err}</b><span>Erreurs</span></div>
        <div class="lg-card"><b>${lgMoney(cost)}</b><span>Cout total</span></div>
        <div class="lg-card"><b>${lgNum(tin)}</b><span>Tokens entree</span></div>
        <div class="lg-card"><b>${lgNum(tout)}</b><span>Tokens sortie</span></div>
        <div class="lg-card"><b>${avg}</b><span>Duree moyenne</span></div>
    </div>`;

    const models = Object.entries(byM).sort((a, b) => b[1].cost - a[1].cost || b[1].calls - a[1].calls);
    const mrows = models.map(([m, o]) => `<tr class="lg-row" style="cursor:default">
        <td class="lg-ev">${escapeHtml(m)}</td><td class="lg-num">${o.calls}</td>
        <td class="lg-num" style="color:${o.err ? '#dc2626' : ''}">${o.err}</td>
        <td class="lg-num">${lgNum(o.tok)}</td><td class="lg-num">${lgMoney(o.cost)}</td></tr>`).join('');
    const byModel = `<div class="lg-sub">Par modele</div>
    <table class="lg-table"><thead><tr><th>Modele</th><th style="text-align:right">Appels</th><th style="text-align:right">Erreurs</th><th style="text-align:right">Tokens</th><th style="text-align:right">Cout</th></tr></thead><tbody>${mrows}</tbody></table>`;

    const trs = rows.map(l => {
        const d = l.data || {};
        const isErr = l.event === 'llm.call.error';
        const sel = logsCurrent && logsCurrent.id === l.id ? ' sel' : '';
        const rid = l.request_id ? escapeHtml(String(l.request_id).slice(0, 8)) : '—';
        return `<tr class="lg-row${sel}" onclick="openLogDetail('${l.id}')">
            <td class="lg-t">${lgTime(l.ts)}</td>
            <td><span class="lg-lvl ${isErr ? 'lg-error' : 'lg-ok'}">${isErr ? 'erreur' : 'ok'}</span></td>
            <td class="lg-ev">${escapeHtml(d.model || '—')}</td>
            <td class="lg-cat">${escapeHtml(d.provider || '')}</td>
            <td class="lg-num">${lgNum(d.prompt_tokens)}</td>
            <td class="lg-num">${lgNum(d.completion_tokens)}</td>
            <td class="lg-num">${lgMoney(d.cost_usd)}</td>
            <td class="lg-num ${lgDurCls(l.duration_ms, true)}">${lgDur(l.duration_ms)}</td>
            <td class="lg-rid">${rid}</td>
        </tr>`;
    }).join('');
    const main = `<div class="lg-sub" style="padding-top:14px">Appels recents</div>
    <table class="lg-table"><thead><tr><th>Heure</th><th>Statut</th><th>Modele</th><th>Provider</th><th style="text-align:right">Entree</th><th style="text-align:right">Sortie</th><th style="text-align:right">Cout</th><th style="text-align:right">Duree</th><th>Request</th></tr></thead><tbody>${trs}</tbody></table>`;

    box.innerHTML = cards + byModel + main;
}


/* ───────── Graphe d'activite ───────── */
function renderChart(b, sec) {
    let c = document.getElementById('lg-chart');
    if (!c) {
        const t = document.getElementById('lg-tabs');
        if (!t) return;
        c = document.createElement('div');
        c.id = 'lg-chart';
        c.className = 'lg-chart';
        t.parentNode.insertBefore(c, t.nextSibling);
    }
    if (logsMode === 'inference') { c.style.display = 'none'; return; }
    c.style.display = '';
    const sig = JSON.stringify([sec, b.map(x => x.e + ',' + x.w + ',' + x.i).join(';'), logsWin && logsWin.from]);
    if (sig === logsChartSig) return;
    logsChartSig = sig;
    lgBuckets = b; lgBucketSec = sec;
    if (!b.length) { c.innerHTML = ''; return; }
    const max = Math.max(...b.map(x => x.e + x.w + x.i), 1);
    const seg = (n, col) => n ? `<i style="height:${Math.max(2, Math.round(n / max * 64))}px;background:${col}"></i>` : '';
    const bars = b.map((x, i) => {
        const on = logsWin && logsWin.from === x.t ? ' on' : '';
        const tip = `${lgTime(x.t)} — ${x.e} erreur(s), ${x.w} warning(s), ${x.i} info`;
        return `<div class="lg-bar${on}" title="${tip}" onclick="lgPickBar(${i})">${seg(x.e, '#ef4444')}${seg(x.w, '#f59e0b')}${seg(x.i, '#93c5fd')}</div>`;
    }).join('');
    const reset = logsWin ? '<button class="lg-btn" onclick="lgResetWin()">Toute la periode ×</button>' : '';
    const step = sec >= 3600 ? Math.round(sec / 3600) + ' h' : sec >= 60 ? Math.round(sec / 60) + ' min' : sec + ' s';
    c.innerHTML = `<div class="lg-ch-h"><span>Activite · 1 barre = ${step}${logsWin ? ' · periode filtree' : ' · clic pour filtrer'}</span>${reset}</div>
        <div class="lg-bars">${bars}</div>
        <div class="lg-ax"><span>${lgFull(b[0].t)}</span><span>${lgFull(b[b.length - 1].t)}</span></div>`;
}

function lgPickBar(i) {
    const x = lgBuckets[i];
    if (!x) return;
    if (logsWin && logsWin.from === x.t) return lgResetWin();
    logsWin = { from: x.t, to: new Date(new Date(x.t).getTime() + lgBucketSec * 1000).toISOString().replace('Z', '+00:00') };
    logsSig = ''; logsChartSig = '';
    fetchLogs(true);
}

function lgResetWin() {
    logsWin = null;
    logsSig = ''; logsChartSig = '';
    fetchLogs(true);
}


/* ───────── Theme sombre ───────── */
(function () {
    const st = document.createElement('style');
    st.textContent = `
.lg-dark #log-output.lg-host,.lg-dark .lg-chart,.lg-dark #lg-drawer{background:#111827;border-color:#1f2937;color:#e5e7eb}
.lg-dark .lg-table th{background:#0f172a;color:#94a3b8;border-color:#1f2937}
.lg-dark .lg-row{border-color:#1a2233}
.lg-dark .lg-row:hover{background:#172033}
.lg-dark .lg-row.sel{background:#1e3a5f}
.lg-dark .lg-row td,.lg-dark .lg-msg,.lg-dark .lg-title h3,.lg-dark .lg-sec h4,.lg-dark .lg-kv span:last-child,.lg-dark .lg-sub,.lg-dark .lg-card b{color:#e5e7eb}
.lg-dark .lg-t,.lg-dark .lg-rid,.lg-dark .lg-num,.lg-dark .lg-ev,.lg-dark .lg-cat,.lg-dark .lg-ch-h,.lg-dark .lg-card span,.lg-dark .lg-kv span:first-child,.lg-dark .lg-title p,.lg-dark .lg-ax{color:#94a3b8}
.lg-dark .lg-card{background:#0f172a;border-color:#1f2937}
.lg-dark .lg-bar{background:#1a2233}
.lg-dark .lg-bar.on{outline-color:#e5e7eb}
.lg-dark .lg-tab,.lg-dark .lg-btn{background:#111827;border-color:#1f2937;color:#cbd5e1}
.lg-dark .lg-tab:hover,.lg-dark .lg-btn:hover,.lg-dark .lg-ibtn:hover,.lg-dark .lg-rel:hover{background:#1a2233;color:#fff}
.lg-dark .lg-tab.active{background:#e5e7eb;color:#0f172a;border-color:#e5e7eb}
.lg-dark .lg-dh,.lg-dark .lg-title,.lg-dark .lg-sec{border-color:#1f2937}
.lg-dark .lg-ibtn{color:#94a3b8}
.lg-dark .lg-pre{background:#0b1220;border-color:#1f2937;color:#e5e7eb}
.lg-dark .lg-info{background:#172554;color:#93c5fd}
.lg-dark .lg-warning{background:#422006;color:#fbbf24}
.lg-dark .lg-error{background:#450a0a;color:#f87171}
.lg-dark .lg-ok{background:#052e16;color:#4ade80}
.lg-dark .lg-debug{background:#1f2937;color:#9ca3af}
.lg-dark #lg-drawer{box-shadow:-12px 0 40px rgba(0,0,0,.5)}
.lg-dark .lg-empty{color:#64748b}`;
    document.head.appendChild(st);
})();

function lgApplyTheme() {
    const rgb = el => {
        const m = getComputedStyle(el).backgroundColor.match(/[\d.]+/g);
        return m && (m.length < 4 || parseFloat(m[3]) > 0.1) ? m.map(Number) : null;
    };
    const c = rgb(document.body) || rgb(document.documentElement) || [255, 255, 255];
    const lum = (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255;
    document.documentElement.classList.toggle('lg-dark', lum < 0.5);
}
lgApplyTheme();
new MutationObserver(lgApplyTheme).observe(document.documentElement, { attributes: true });
new MutationObserver(lgApplyTheme).observe(document.body, { attributes: true });
