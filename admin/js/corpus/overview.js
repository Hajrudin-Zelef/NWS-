// ─── Corpus : vue d'ensemble ───

const CV_VERIFY_KEY = 'websearch.corpus.verify';
const CV_CALIB_KEY = 'websearch.corpus.calib.last';

function cvReadJSON(key) {
    try {
        const raw = localStorage.getItem(key);
        return raw ? JSON.parse(raw) : null;
    } catch (e) {
        return null;
    }
}

function cvRenderStatus(stats) {
    const health = cvReadJSON(CV_VERIFY_KEY);
    const healthNode = document.getElementById('cv-health');
    if (healthNode) {
        if (!health) {
            healthNode.textContent = 'non vérifié';
            healthNode.className = 'cv-status-value muted';
        } else if (health.ok) {
            healthNode.textContent = 'OK';
            healthNode.className = 'cv-status-value ok';
        } else {
            const errors = (health.counts && health.counts.error) || 0;
            healthNode.textContent = `${formatNumber(errors)} erreur${errors > 1 ? 's' : ''}`;
            healthNode.className = 'cv-status-value bad';
        }
    }

    const calib = cvReadJSON(CV_CALIB_KEY);
    const calibNode = document.getElementById('cv-calib');
    if (calibNode) {
        if (!calib || !calib.total) {
            calibNode.textContent = 'jamais exécutée';
            calibNode.className = 'cv-status-value muted';
        } else {
            const ok = calib.conform === calib.total;
            calibNode.textContent =
                `${formatNumber(calib.conform)}/${formatNumber(calib.total)} conformes` +
                (calib.at ? ` · ${timeAgo(calib.at)}` : '');
            calibNode.className = 'cv-status-value ' + (ok ? 'ok' : 'warn');
        }
    }

    const buildNode = document.getElementById('cv-lastbuild-banner');
    if (buildNode) {
        buildNode.textContent = stats.lastBuild
            ? `${timeAgo(stats.lastBuild)}${stats.buildSeconds != null ? ` · ${stats.buildSeconds} s` : ''}`
            : '—';
        buildNode.className = 'cv-status-value';
    }
}

function cvRenderLayers(layers) {
    const base = layers.base || 0;
    const add = layers.add || 0;
    const override = layers.override || 0;
    const tomb = layers.tombstones || 0;
    const segments = [
        ['cv-seg-base', base, `Base immuable : ${formatNumber(base)} chunks`],
        ['cv-seg-add', add, `Ajouts overlay : ${formatNumber(add)} chunks`],
        ['cv-seg-override', override, `Surcharges : ${formatNumber(override)} chunks`],
        ['cv-seg-tomb', tomb, `Tombstones : ${formatNumber(tomb)} chunks retirés (doublons), réversibles`],
    ];
    for (const [id, value, title] of segments) {
        const node = document.getElementById(id);
        if (!node) continue;
        node.style.display = value ? 'block' : 'none';
        node.style.flexGrow = String(value || 0);
        node.title = title;
    }
    const bar = document.getElementById('cv-layers-bar');
    if (bar) {
        bar.title = `Base ${formatNumber(base)} · Ajouts ${formatNumber(add)} · ` +
            `Surcharges ${formatNumber(override)} · Tombstones ${formatNumber(tomb)}`;
    }
    const tombNode = document.getElementById('cv-tombstones');
    if (tombNode) tombNode.textContent = formatNumber(tomb);
}

async function corpusLoadOverview() {
    try {
        const stats = await corpusApi('/admin/api/corpus/stats');
        window.CorpusState.status = stats;
        const layers = stats.layers || {};

        document.getElementById('cv-chunks').textContent = formatNumber(stats.chunks);
        document.getElementById('cv-collections').textContent = formatNumber(stats.collections || stats.corpora);
        document.getElementById('cv-version').textContent = stats.corpusVersion || '—';
        document.getElementById('cv-schema').textContent = stats.schemaVersion ? 'v' + stats.schemaVersion : '—';
        document.getElementById('cv-size').textContent = formatBytes(stats.indexSizeBytes || 0);
        document.getElementById('cv-overlay').textContent = stats.overlayDir ? 'overlay ' + stats.overlayDir : 'overlay —';
        document.getElementById('cv-lastbuild').textContent = stats.lastBuild ? timeAgo(stats.lastBuild * 1000) : '—';
        document.getElementById('cv-buildsec').textContent = stats.buildSeconds != null ? stats.buildSeconds : '—';

        document.getElementById('cv-layer-base').textContent = formatNumber(layers.base || 0);
        document.getElementById('cv-layer-add').textContent = formatNumber(layers.add || 0);
        document.getElementById('cv-layer-override').textContent = formatNumber(layers.override || 0);
        document.getElementById('cv-layer-tomb').textContent = formatNumber(layers.tombstones || 0);

        cvRenderStatus(stats);
        cvRenderLayers(layers);

        const data = await corpusApi('/admin/api/corpus/collections');
        window.CorpusState.collections = data.collections || [];
        corpusFillSelects(window.CorpusState.collections);
        corpusRenderOverviewCollections(window.CorpusState.collections);
    } catch (error) {
        corpusToast('Vue d\'ensemble : ' + error.message, 'error');
    }
}

function corpusRenderOverviewCollections(collections) {
    const container = document.getElementById('cv-collections-list');
    if (!container) return;
    if (!collections.length) {
        container.innerHTML = corpusEmpty('Aucune collection indexée.');
        return;
    }
    const total = collections.reduce((sum, c) => sum + (c.chunks || 0), 0) || 1;
    const sorted = [...collections].sort((a, b) => (b.chunks || 0) - (a.chunks || 0)).slice(0, 8);
    const max = sorted[0].chunks || 1;
    const pct = (n) => ((n / total) * 100).toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + ' %';
    container.innerHTML = `
        <table class="corpus-table vm-table">
            <thead><tr><th>Collection</th><th>Chunks</th><th>Part du corpus</th><th>Relation</th><th>Couche</th></tr></thead>
            <tbody>
            ${sorted.map((c) => `
                <tr data-collection="${corpusAttr(c.corpus)}" onclick="corpusOpenCollection(this.dataset.collection)">
                    <td data-l="Collection"><strong>${escapeHtml(c.corpus)}</strong><div class="corpus-hint">${escapeHtml(c.title || '')}</div></td>
                    <td data-l="Chunks" class="mono">${formatNumber(c.chunks)}</td>
                    <td data-l="Part">
                        <div class="cv-share">
                            <div class="cv-share-bar"><div class="cv-share-fill" style="width:${Math.max(2, Math.round(((c.chunks || 0) / max) * 100))}%"></div></div>
                            <span class="cv-share-pct">${pct(c.chunks || 0)}</span>
                        </div>
                    </td>
                    <td data-l="Relation">${escapeHtml(c.relationship || '—')}</td>
                    <td data-l="Couche">${corpusBadge(c.layer || 'base', c.layer === 'mixed' ? 'badge-warning' : 'badge-neutral')}</td>
                </tr>`).join('')}
            </tbody>
        </table>
        <div class="corpus-hint" style="margin-top:var(--sp-3)">Top ${sorted.length} sur ${collections.length} collections · ${formatNumber(total)} chunks au total</div>`;
}
