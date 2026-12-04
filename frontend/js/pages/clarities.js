/* 宝石切磨鉴证台 · clarities */
(function () {
  GF.bindPage({
    active: 'clarities',
    apiBase: '/api/clarities',
    preferredKeys: ['id', 'clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note'],
    formMap: {
      grade: (v) => Number(v),
    },
  });

  // gf_f09_rj · 净度页「退琢角」：读 clarity_svc 自有齐套灯契约 /api/stone/<no>/clarity-lamp，
  // 与证书封存页证书条拒因读同一份最新净度裁断档，退琢不会被涂成可封绿灯。
  GF.mountStoneWidget({
    inputId: 'corner-stone',
    btnId: 'btn-corner',
    hostId: 'clarity-corner-box',
    defaultStone: 'CL-RUB-04',
    url: (s) => `/api/stone/${encodeURIComponent(s)}/clarity-lamp`,
    render: (k) => {
      const tone = GF.toneOf(k.tone);
      const cornerTone = k.reject ? 'bad' : tone;
      const barText = k.reason
        || (k.sealable ? '净度格亮绿：本格不构成封证阻断（仍需全链联读）' : '该石净度态不满足齐套灯亮绿条件');
      return `
        <div class="gf-lamp-card tone-${tone}">
          <div class="gf-lamp-top">
            ${GF.lampPill(tone, k.label || '—')}
            <span class="gf-lamp-stone">${GF.esc(k.stone_no)}</span>
            <span class="gf-corner-tag gf-corner-${cornerTone}">${GF.esc(k.corner || '—')}</span>
          </div>
          <div id="clarity-reject-bar" class="cert-seal-bar bar-${tone}" role="status">${GF.esc(barText)}</div>
          <div class="gf-evidence-grid">
            <div class="gf-ev-cell"><span>鉴级号</span><strong>${GF.esc(k.clarity_no || '—')}</strong></div>
            <div class="gf-ev-cell"><span>净度状态</span><strong class="${k.reject ? 'st-bad' : 'st-ok'}">${GF.esc(k.status || '—')}</strong></div>
            <div class="gf-ev-cell"><span>净度档</span><strong class="${k.reject ? 'st-bad' : 'st-ok'}">${GF.esc(k.rank || '—')}</strong></div>
            <div class="gf-ev-cell"><span>封证联读席</span><strong class="${k.sealable ? 'st-ok' : 'st-bad'}">${k.sealable ? '净度格放行' : '只挡退琢封存'}</strong></div>
          </div>
          <p class="gf-track-policy muted">退琢裁断档只进「退琢角」；证书封存页齐套灯与证书条拒因必须读本档。<a class="gf-link" href="/certificates">去证书封存页核对卡在证书条的拒因 →</a></p>
        </div>`;
    },
  });
})();
