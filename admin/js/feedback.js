/* Feedback qualité — pouces sous les réponses + file de correction (Activité). */
const FB = { range: '7d', rating: 'down', items: [], cur: null, sources: [] };
const FB_REASONS = [
    ['off_topic', 'Hors sujet'],
    ['missing_source', 'Source manquante'],
    ['wrong', 'Réponse fausse'],
    ['refused', 'Refus'],
    ['slow', 'Trop lent'],
    ['other', 'Autre'],
];
const fbEsc = value => escapeHtml(String(value ?? ''));
const fbLabel = code => (FB_REASONS.find(([key]) => key === code) || ['', 'Sans motif'])[1];
const fbWhen = ts => new Date((Number(ts) || 0) * 1000).toLocaleString('fr-FR', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
});

/* ── Pouces partagés (Chat + Deepsearch) ── */
function feedbackThumbsHtml(requestId, messageId = '') {
    if (!requestId) return '';
    return `<div class="msg-thumbs" data-request-id="${fbEsc(requestId)}" data-message-id="${fbEsc(messageId)}">
        <button type="button" class="fb-thumb" data-rating="up" title="Réponse utile" aria-label="Réponse utile"><i data-lucide="thumbs-up"></i></button>
        <button type="button" class="fb-thumb" data-rating="down" title="Signaler une erreur" aria-label="Signaler une erreur"><i data-lucide="thumbs-down"></i></button>
        <span class="fb-sent" hidden>Merci</span>
    </div>`;
}

function feedbackPanelHtml(requestId, messageId) {
    const choices = FB_REASONS.map(([code, label]) =>
        `<button type="button" class="fb-reason" data-reason="${code}">${fbEsc(label)}</button>`).join('');
    return `<div class="fb-panel" data-request-id="${fbEsc(requestId)}" data-message-id="${fbEsc(messageId)}">
        <div class="fb-reasons">${choices}</div>
        <input type="text" class="fb-input" maxlength="280" placeholder="Précise (optionnel)">
        <div class="fb-actions">
            <button type="button" class="btn btn-sm btn-ghost" data-fb-cancel>Annuler</button>
            <button type="button" class="btn btn-sm btn-primary" data-fb-send disabled>Envoyer</button>
        </div>
    </div>`;
}

async function sendFeedback(requestId, messageId, rating, reason, comment) {
    try {
        return await api('/feedback', {
            method: 'POST',
            body: JSON.stringify({
                request_id: requestId,
                message_id: messageId || undefined,
                rating,
                reason: reason || undefined,
                comment: comment || undefined,
            }),
        });
    } catch (e) {
        toast(e.message || 'Feedback indisponible', 'error');
        return null;
    }
}

function fbMarkDone(box) {
    if (!box) return;
    box.dataset.done = '1';
    box.querySelectorAll('.fb-thumb').forEach(btn => { btn.disabled = true; });
    const sent = box.querySelector('.fb-sent');
    if (sent) sent.hidden = false;
    const panel = box.nextElementSibling;
    if (panel && panel.classList.contains('fb-panel')) panel.remove();
}

async function fbThumbClick(thumb) {
    const box = thumb.closest('.msg-thumbs');
    if (!box || box.dataset.done) return;
    const requestId = box.dataset.requestId;
    const messageId = box.dataset.messageId || '';
    if (thumb.dataset.rating === 'up') {
        const out = await sendFeedback(requestId, messageId, 'up');
        if (out) fbMarkDone(box);
        return;
    }
    if (box.nextElementSibling && box.nextElementSibling.classList.contains('fb-panel')) return;
    box.insertAdjacentHTML('afterend', feedbackPanelHtml(requestId, messageId));
    if (window.initIcons) initIcons();
}

async function fbSendPanel(button) {
    const panel = button.closest('.fb-panel');
    if (!panel) return;
    const reason = panel.dataset.reason;
    if (!reason) return;
    const input = panel.querySelector('.fb-input');
    button.disabled = true;
    const out = await sendFeedback(
        panel.dataset.requestId, panel.dataset.messageId, 'down', reason,
        input ? input.value.trim() : '',
    );
    if (out) {
        const box = panel.previousElementSibling;
        fbMarkDone(box);
    } else {
        button.disabled = false;
    }
}

function fbPickReason(button) {
    const panel = button.closest('.fb-panel');
    if (!panel) return;
    panel.dataset.reason = button.dataset.reason;
    panel.querySelectorAll('.fb-reason').forEach(item => {
        item.classList.toggle('active', item === button);
    });
    const send = panel.querySelector('[data-fb-send]');
    if (send) send.disabled = false;
}

document.addEventListener('click', (event) => {
    const thumb = event.target.closest && event.target.closest('.fb-thumb');
    if (thumb) { fbThumbClick(thumb); return; }
    const reason = event.target.closest && event.target.closest('.fb-reason');
    if (reason) { fbPickReason(reason); return; }
    const send = event.target.closest && event.target.closest('[data-fb-send]');
    if (send) { fbSendPanel(send); return; }
    const cancel = event.target.closest && event.target.closest('[data-fb-cancel]');
    if (cancel) {
        const panel = cancel.closest('.fb-panel');
        if (panel) panel.remove();
    }
});

/* ── File de correction (Activité > Feedback) ── */
function fbPageHtml(summary) {
    const satisfaction = summary.satisfaction == null ? '—' : `${summary.satisfaction} %`;
    const reasons = Object.entries(summary.reasons || {});
    const topReason = reasons.length ? fbLabel(reasons[0][0]) : '—';
    const apps = Object.entries(summary.apps || {});
    return `
        <div class="act-kpis">
            <div class="act-kpi"><div><div class="act-kpi-l">Votes</div><div class="act-kpi-v">${actN(summary.votes || 0)}</div></div></div>
            <div class="act-kpi"><div><div class="act-kpi-l">Satisfaction</div><div class="act-kpi-v">${fbEsc(satisfaction)}</div></div></div>
            <div class="act-kpi"><div><div class="act-kpi-l">À traiter</div><div class="act-kpi-v">${actN(summary.open || 0)}</div></div></div>
            <div class="act-kpi"><div><div class="act-kpi-l">Motif principal</div><div class="act-kpi-v" style="font-size:16px">${fbEsc(topReason)}</div></div></div>
        </div>
        <div class="fb-toolbar">
            <select class="act-select" onchange="FB.range=this.value;loadFeedback()">
                ${['24h', '7d', '30d', 'all'].map(r => `<option value="${r}"${FB.range === r ? ' selected' : ''}>${r === 'all' ? 'Tout' : r}</option>`).join('')}
            </select>
            <select class="act-select" onchange="FB.rating=this.value;loadFeedback()">
                ${[['down', 'À corriger'], ['up', 'Utiles'], ['', 'Tous']].map(([v, l]) => `<option value="${v}"${FB.rating === v ? ' selected' : ''}>${l}</option>`).join('')}
            </select>
            <span class="act-mut">${apps.length ? 'Apps : ' + apps.map(([app, n]) => `${fbEsc(app)} (${n})`).join(' · ') : 'Aucune app identifiée'}</span>
        </div>
        <div class="fb-list">
            ${FB.items.length ? FB.items.map((item, i) => fbRow(item, i)).join('') : '<div class="act-empty">Aucun vote sur la période.</div>'}
        </div>`;
}

function fbRow(item, index) {
    const badge = item.status === 'fixed' ? 'corrigé' : item.status === 'ignored' ? 'ignoré' : 'à traiter';
    const cls = item.status === 'fixed' ? 'ok' : item.status === 'ignored' ? 'muted' : '';
    return `<button type="button" class="fb-row" onclick="fbOpen(${index})">
        <span class="fb-row-dot ${item.rating === 'down' ? 'down' : 'up'}" aria-hidden="true"></span>
        <span class="fb-row-main">
            <span class="fb-row-title">${item.rating === 'down' ? fbEsc(fbLabel(item.reason)) : 'Réponse utile'}</span>
            <span class="fb-row-sub">${fbEsc(item.client_id || 'admin')} · ${fbEsc(item.route || '—')} · ${fbEsc(item.model || '—')}</span>
        </span>
        <span class="fb-row-date">${fbWhen(item.ts)}</span>
        <span class="fb-row-state ${cls}">${badge}</span>
        <span class="fb-row-chev" aria-hidden="true">›</span>
    </button>`;
}

async function loadFeedback() {
    const pane = $('#act-pane-feedback');
    if (!pane) return;
    try {
        const data = await api(`/admin/api/feedback?range=${FB.range}&rating=${FB.rating}`);
        FB.items = data.items || [];
        pane.innerHTML = fbPageHtml(data.summary || {});
    } catch (e) {
        pane.innerHTML = `<div class="act-empty">Erreur de chargement : ${fbEsc(e.message || e)}</div>`;
    }
    if (window.initIcons) initIcons();
}

function fbOpen(index) {
    const item = FB.items[index];
    if (!item) return;
    FB.cur = item;
    FB.sources = item.sources || [];
    actEnsureDrawer();
    const dr = $('#act-drawer');
    if (!dr) return;
    const row = (name, value) => `<div class="act-kv"><span>${name}</span><b>${value}</b></div>`;
    const sources = FB.sources.length
        ? FB.sources.map((source, i) => {
            const label = source.title || source.path || source.url || 'source';
            const link = source.url
                ? `<a href="${fbEsc(source.url)}" target="_blank" rel="noopener noreferrer">${fbEsc(label)}</a>`
                : fbEsc(label);
            const fix = source.path
                ? `<button type="button" class="btn btn-sm btn-ghost" onclick="fbOpenCorpusIdx(${i})"><i data-lucide="pencil"></i> Corriger</button>`
                : '';
            return `<div class="fb-source"><div class="fb-source-main">${link}${source.path ? `<span class="fb-source-path">${fbEsc(source.path)}</span>` : ''}</div>${fix}</div>`;
        }).join('')
        : '<div class="act-mut">Aucune source enregistrée pour cet appel.</div>';
    dr.style.background = 'var(--bg-surface)';
    dr.innerHTML = `<div class="act-dh">
        <div class="act-dh-t">${item.rating === 'down' ? fbEsc(fbLabel(item.reason)) : 'Réponse utile'}</div>
        <div class="act-dh-b"><button class="act-x" onclick="actCloseDrawer()" aria-label="Fermer">×</button></div>
    </div>
    <div class="act-sec">
        <h4>Appel</h4>
        ${row('Date', fbEsc(fbWhen(item.ts)))}
        ${row('App', fbEsc(item.client_id || 'admin'))}
        ${row('Route', fbEsc(item.route || '—'))}
        ${row('Modèle', fbEsc(item.model || '—'))}
        ${row('État', fbEsc(item.status === 'fixed' ? 'corrigé' : item.status === 'ignored' ? 'ignoré' : 'à traiter'))}
        ${item.comment ? row('Note', fbEsc(item.comment)) : ''}
    </div>
    <div class="act-sec">
        <h4>Sources utilisées</h4>
        ${sources}
    </div>
    <div class="act-sec">
        <h4>Suite</h4>
        <input type="text" class="fb-input" id="fb-resolve-note" maxlength="280" placeholder="Note de résolution (optionnel)">
        <div class="fb-actions">
            <button type="button" class="btn btn-sm btn-primary" onclick="fbResolve('fixed')">Marquer corrigé</button>
            <button type="button" class="btn btn-sm btn-ghost" onclick="fbResolve('ignored')">Ignorer</button>
        </div>
    </div>`;
    $('#act-overlay').classList.add('open');
    dr.classList.add('open');
    if (window.initIcons) initIcons();
}

async function fbResolve(status) {
    if (!FB.cur) return;
    const note = $('#fb-resolve-note');
    try {
        await api(`/admin/api/feedback/${FB.cur.id}/resolve`, {
            method: 'POST',
            body: JSON.stringify({ status, note: note ? note.value.trim() : '' }),
        });
        actCloseDrawer();
        await loadFeedback();
    } catch (e) {
        toast(e.message || 'Résolution impossible', 'error');
    }
}

function fbOpenCorpusIdx(index) {
    const source = FB.sources[index];
    if (source && source.path) fbOpenCorpus(source.path);
}

function fbOpenCorpus(path) {
    if (!path) return;
    actCloseDrawer();
    if (typeof navigate === 'function') navigate('corpus');
    setTimeout(() => {
        if (typeof corpusSwitchTab === 'function') corpusSwitchTab('explorer');
        if (typeof corpusOpenChunk === 'function') corpusOpenChunk(path);
    }, 250);
}
