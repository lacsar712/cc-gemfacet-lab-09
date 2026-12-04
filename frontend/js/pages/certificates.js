/* 宝石切磨鉴证台 · certificates */
(function () {
  GF.bindPage({
    active: 'certificates',
    apiBase: '/api/certificates',
    preferredKeys: ['id', 'cert_no', 'stone_no', 'mount_no', 'status', 'note'],
    formMap: {

    },
  });

  // gf_f09_rj · 封证齐套灯 + 证书条拒因。
  // 读口只挂 cert_svc.seal_lamp_bundle（聚合 clarity_svc 退琢灯 / mount_svc 旁证占用 /
  // gem_gate 全链联读）；CL-RUB-04 默认选中，红 lamp + 卡在证书条的拒因。
  let lampCtrl = null;
  lampCtrl = GF.mountStoneWidget({
    inputId: 'lamp-stone',
    btnId: 'btn-lamp',
    hostId: 'seal-lamp-box',
    defaultStone: 'CL-RUB-04',
    url: (s) => `/api/stone/${encodeURIComponent(s)}/seal-lamp`,
    render: (b) => {
      const corner = b.reject_corner || {};
      const kit = b.clarity_lamp || {};
      const ev = b.mount_evidence || {};
      const cert = b.cert || {};
      const occ = b.occupancy || ev.occupancy || null;
      const tone = GF.toneOf(b.tone);
      const cornerTone = corner.reject
        ? 'bad'
        : (corner.lamp === 'green' ? 'ok' : (corner.lamp === 'warn' ? 'warn' : 'muted'));
      const certLine = cert && cert.cert_no
        ? `${GF.esc(cert.cert_no)} · <span class="${GF.STATUS_CLASS[cert.status] || ''}">${GF.esc(cert.status)}</span>（#${cert.id}）`
        : '<span class="muted">无证书行</span>';
      const occLine = occ
        ? `${GF.esc(occ.cert_no)}（${GF.esc(occ.track || '对外证书档')}）`
        : '<span class="gf-occ-empty">空 · 退琢石不占单轨、不写快照</span>';
      const blockers = (b.blockers || []).length
        ? `<ul class="gf-blockers">${b.blockers.map((x) => `<li>${GF.esc(x)}</li>`).join('')}</ul>`
        : '<p class="muted">八段联读无阻断项。</p>';
      return `
        <div class="gf-lamp-card tone-${tone}">
          <div class="gf-lamp-top">
            ${GF.lampPill(tone, kit.label || (b.sealable ? '可封' : '不可封'))}
            <span class="gf-lamp-stone">${GF.esc(b.stone_no)}</span>
            <span class="gf-corner-tag gf-corner-${cornerTone}">${GF.esc(corner.corner || '—')}</span>
          </div>
          <div id="cert-seal-bar" class="cert-seal-bar bar-${tone}" role="alert">${GF.esc(b.bar || '')}</div>
          <div class="gf-evidence-grid">
            <div class="gf-ev-cell"><span>净度裁断档</span><strong class="${corner.reject ? 'st-bad' : 'st-ok'}">${GF.esc(corner.status || '—')} / ${GF.esc(corner.rank || '—')} · ${GF.esc(corner.clarity_no || '')}</strong></div>
            <div class="gf-ev-cell"><span>镶托旁证（mount_svc）</span><strong class="${ev.issued ? 'st-ok' : 'st-warn'}">${ev.issued ? `${GF.esc(ev.mount_no || '')} · 已出证` : '未出证'}</strong></div>
            <div class="gf-ev-cell"><span>同石封存单轨占用</span><strong>${occLine}</strong></div>
            <div class="gf-ev-cell"><span>最新证书行（只读引用）</span><strong>${certLine}</strong></div>
          </div>
          <div class="gf-block-wrap"><span class="gf-block-title">同事务跨表联剔 · 阻断清单</span>${blockers}</div>
          <p class="gf-track-policy muted">${GF.esc(b.track_policy || '')}</p>
        </div>`;
    },
    afterRender: (b) => {
      const btn = document.getElementById('btn-try-seal');
      const hint = document.getElementById('try-seal-hint');
      if (!btn) return;
      const cert = b.cert || {};
      const canWrite = GF.session ? !!GF.session.can_write : true;
      if (cert && cert.id && cert.status === '草稿证书') {
        btn.style.display = '';
        btn.dataset.certId = String(cert.id);
        btn.disabled = !canWrite;
        if (hint) {
          hint.textContent = `将对 ${cert.cert_no}（#${cert.id}）走封存写口；若该石已退琢，写口事务联剔返回 400 且拒因卡在此条。`;
        }
      } else {
        btn.style.display = 'none';
        btn.dataset.certId = '';
        if (hint) hint.textContent = '当前灯态没有可流转的草稿证书。';
      }
    },
  });

  // 灯卡上的「尝试封存」按钮：直接打证书状态写口，成功/被拒都刷新灯态与在台表。
  document.getElementById('btn-try-seal')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const id = Number(btn.dataset.certId);
    if (!id) { GF.flash('当前灯态没有可封存的草稿证书', true); return; }
    btn.disabled = true;
    try {
      const r = await GF.api('POST', `/api/certificates/${id}/status`, { status: '已封存' });
      GF.flash(`封存成功：${r.item?.cert_no || id}（已写鉴证快照并占同石单轨）`, false);
      document.getElementById('btn-refresh')?.click();
      lampCtrl?.reload();
    } catch (ex) {
      GF.flash(String(ex.message || ex), true);
      lampCtrl?.reload();
    } finally {
      btn.disabled = false;
    }
  });
})();
