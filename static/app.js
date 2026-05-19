/* Day 16. Document. front-end for the IFRS 16 calculator. */

(() => {
  'use strict';

  const CSRF_COOKIE = 'csrf_token';
  function getCookie(name) {
    return document.cookie.split(';').map(s => s.trim()).find(s => s.startsWith(name + '='))?.slice(name.length + 1);
  }
  function csrfHeaders(extra = {}) {
    return { 'X-CSRF-Token': getCookie(CSRF_COOKIE) || '', 'Content-Type': 'application/json', ...extra };
  }
  const $ = (id) => document.getElementById(id);
  let lastRunId = null;

  // ---- Sample chips ------------------------------------------------
  document.querySelectorAll('[data-sample]').forEach(b => {
    b.addEventListener('click', async () => {
      try {
        const res = await fetch(`/api/samples/${encodeURIComponent(b.dataset.sample)}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        applySample(data);
        document.querySelectorAll('[data-sample]').forEach(x => x.classList.toggle('active', x === b));
        $('run-status').textContent = `Loaded sample: ${b.dataset.sample}. Press Compute schedule.`;
      } catch (err) {
        $('run-status').textContent = `Error: ${err.message}`;
      }
    });
  });

  function applySample(s) {
    $('f-name').value = s.name || 'Untitled lease';
    $('f-lease-id').value = s.lease_id || 'LEASE-0001';
    $('f-currency').value = s.currency || 'GBP';
    $('f-commencement').value = s.commencement_date || '2026-01-01';
    $('f-term-months').value = s.lease_term_months || 12;
    $('f-payment').value = s.payment_amount || 0;
    $('f-frequency').value = s.payment_frequency || 'monthly';
    $('f-timing').value = s.payment_timing || 'end';
    $('f-ibr').value = ((s.incremental_borrowing_rate || 0) * 100).toFixed(3).replace(/\.?0+$/, '');
    $('f-useful-life').value = s.asset_useful_life_months || '';
    $('f-idc').value = s.initial_direct_costs || 0;
    $('f-prepay').value = s.prepayments || 0;
    $('f-incentives').value = s.lease_incentives_received || 0;
    $('f-notes').value = s.notes || '';
  }

  $('clear-btn').addEventListener('click', () => {
    $('f-name').value = 'Untitled lease';
    $('f-lease-id').value = 'LEASE-0001';
    $('f-currency').value = 'GBP';
    $('f-commencement').value = '2026-04-01';
    $('f-term-months').value = '120';
    $('f-payment').value = '25000';
    $('f-frequency').value = 'quarterly';
    $('f-timing').value = 'end';
    $('f-ibr').value = '5.0';
    $('f-useful-life').value = '';
    $('f-idc').value = '0';
    $('f-prepay').value = '0';
    $('f-incentives').value = '0';
    $('f-notes').value = '';
    document.querySelectorAll('[data-sample]').forEach(x => x.classList.remove('active'));
    $('run-status').textContent = 'Reset to defaults.';
  });

  // ---- Submit ------------------------------------------------------
  $('run-btn').addEventListener('click', async () => {
    const lease = {
      lease_id: $('f-lease-id').value.trim() || 'LEASE-0001',
      name: $('f-name').value.trim() || 'Untitled lease',
      currency: $('f-currency').value,
      commencement_date: $('f-commencement').value,
      lease_term_months: parseInt($('f-term-months').value, 10) || 0,
      payment_amount: parseFloat($('f-payment').value) || 0,
      payment_frequency: $('f-frequency').value,
      payment_timing: $('f-timing').value,
      incremental_borrowing_rate: (parseFloat($('f-ibr').value) || 0) / 100,
      initial_direct_costs: parseFloat($('f-idc').value) || 0,
      prepayments: parseFloat($('f-prepay').value) || 0,
      lease_incentives_received: parseFloat($('f-incentives').value) || 0,
      asset_useful_life_months: parseInt($('f-useful-life').value, 10) || null,
      notes: $('f-notes').value.trim(),
    };
    const skipAi = $('f-skip-ai').checked;
    const btn = $('run-btn'); btn.disabled = true;
    $('run-status').textContent = 'Computing schedule...';
    try {
      const res = await fetch('/api/analyse', {
        method: 'POST',
        headers: csrfHeaders(),
        body: JSON.stringify({ lease, skip_ai: skipAi }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      lastRunId = data.run_id;
      $('run-id-pill').hidden = false;
      $('run-id-val').textContent = data.run_id.slice(0, 8);
      render(data);
      const cs = data.explainer || {};
      $('run-status').textContent =
        `Schedule computed in ${data.elapsed_ms} ms. AI source: ${cs.source || 'fallback'}` +
        (cs.cost_usd ? `, $${cs.cost_usd.toFixed(6)}` : '');
    } catch (err) {
      $('run-status').textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });

  // ---- Tab switching ----------------------------------------------
  document.querySelectorAll('.tab').forEach(t => {
    t.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
      const target = t.dataset.tab;
      document.querySelectorAll('.tab-panel').forEach(p => {
        p.hidden = p.dataset.tabPanel !== target;
      });
    });
  });

  // ---- Render ------------------------------------------------------
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }
  function fmtMoney(v, ccy) {
    if (v == null || !Number.isFinite(v)) return '--';
    const sign = v < 0 ? '-' : '';
    return sign + (ccy ? ccy + ' ' : '') + Math.abs(v).toLocaleString('en-GB', {
      minimumFractionDigits: 2, maximumFractionDigits: 2,
    });
  }
  function fmtInt(v) {
    if (v == null || !Number.isFinite(v)) return '--';
    return v.toLocaleString('en-GB', { maximumFractionDigits: 0 });
  }
  function fmtPct(v) {
    if (v == null || !Number.isFinite(v)) return '--';
    return (v * 100).toFixed(2) + '%';
  }
  function negCls(v) { return (v < 0) ? ' class="neg"' : ''; }

  function render(d) {
    $('empty-state').hidden = true;
    $('result').hidden = false;

    const ccy = d.lease.currency;
    const h = d.headline;
    $('hl-liab').textContent = fmtMoney(h.liability_at_commencement, ccy);
    $('hl-liab-sub').textContent = `PV of payments at ${fmtPct(h.incremental_borrowing_rate)} IBR`;
    $('hl-rou').textContent = fmtMoney(h.rou_asset_at_commencement, ccy);
    $('hl-rou-sub').textContent = `Liability + IDCs - incentives`;
    $('hl-pl').textContent = fmtMoney(h.total_pl_impact, ccy);
    $('hl-pl-sub').textContent = `Over ${h.term_months}m. Interest ${fmtMoney(h.total_interest, ccy)}`;
    $('hl-y1').textContent = fmtMoney(h.year_1_pl_impact, ccy);
    $('hl-y1-sub').textContent = `Front-loaded vs IAS 17 straight-line`;

    // Schedule
    const sched = d.schedule || [];
    $('sched-tbody').innerHTML = sched.map(r => `
      <tr>
        <td class="num">${r.period}</td>
        <td>${escapeHtml(r.period_end_date)}</td>
        <td class="num">${fmtMoney(r.opening_liability, ccy)}</td>
        <td class="num">${fmtMoney(r.payment, ccy)}</td>
        <td class="num">${fmtMoney(r.interest, ccy)}</td>
        <td class="num">${fmtMoney(r.principal, ccy)}</td>
        <td class="num">${fmtMoney(r.closing_liability, ccy)}</td>
        <td class="num">${fmtMoney(r.depreciation, ccy)}</td>
        <td class="num">${fmtMoney(r.pl_impact, ccy)}</td>
        <td class="num">${fmtMoney(r.rou_net, ccy)}</td>
      </tr>
    `).join('');

    // P&L
    const years = d.years || [];
    const totalI = years.reduce((a, y) => a + (y.interest || 0), 0);
    const totalD = years.reduce((a, y) => a + (y.depreciation || 0), 0);
    const totalP = years.reduce((a, y) => a + (y.pl_impact || 0), 0);
    $('pl-tbody').innerHTML = years.map(y => `
      <tr>
        <td>${y.fiscal_year}</td>
        <td class="num">${fmtMoney(y.interest, ccy)}</td>
        <td class="num">${fmtMoney(y.depreciation, ccy)}</td>
        <td class="num">${fmtMoney(y.pl_impact, ccy)}</td>
      </tr>
    `).join('') + `
      <tr class="total">
        <td>Total</td>
        <td class="num">${fmtMoney(totalI, ccy)}</td>
        <td class="num">${fmtMoney(totalD, ccy)}</td>
        <td class="num">${fmtMoney(totalP, ccy)}</td>
      </tr>
    `;

    // Balance sheet
    $('bs-tbody').innerHTML = years.map(y => `
      <tr>
        <td>${y.fiscal_year}</td>
        <td class="num">${fmtMoney(y.rou_net_year_end, ccy)}</td>
        <td class="num">${fmtMoney(y.closing_liability, ccy)}</td>
        <td class="num">${fmtMoney(y.current_liability, ccy)}</td>
        <td class="num">${fmtMoney(y.non_current_liability, ccy)}</td>
      </tr>
    `).join('');

    // Cash flow
    let totCash = 0, totOp = 0, totFin = 0;
    $('cf-tbody').innerHTML = years.map(y => {
      const cash = (y.interest || 0) + (y.principal || 0);
      totCash += cash; totOp += (y.interest || 0); totFin += (y.principal || 0);
      return `
        <tr>
          <td>${y.fiscal_year}</td>
          <td class="num">${fmtMoney(cash, ccy)}</td>
          <td class="num">${fmtMoney(y.interest, ccy)}</td>
          <td class="num">${fmtMoney(y.principal, ccy)}</td>
        </tr>
      `;
    }).join('') + `
      <tr class="total">
        <td>Total</td>
        <td class="num">${fmtMoney(totCash, ccy)}</td>
        <td class="num">${fmtMoney(totOp, ccy)}</td>
        <td class="num">${fmtMoney(totFin, ccy)}</td>
      </tr>
    `;

    // Maturity
    const bands = d.maturity_bands || [];
    const maxAmt = Math.max(...bands.map(b => b.amount || 0), 1);
    $('maturity-grid').innerHTML = bands.map(b => {
      const w = ((b.amount || 0) / maxAmt) * 100;
      const yrs = b.max_year != null ? `${b.min_year}-${b.max_year}y` : `>${b.min_year}y`;
      return `
        <div class="maturity-row">
          <div class="lab">${escapeHtml(b.label.replace(/_/g, ' '))}  ${yrs}</div>
          <div class="bar"><span style="width:${w}%"></span></div>
          <div class="amt">${fmtMoney(b.amount, ccy)}</div>
        </div>
      `;
    }).join('');

    // AI commentary
    const com = d.explainer || {};
    $('note-headline').textContent = com.headline || '--';
    $('note-frontloading').textContent = com.front_loading_note || '';

    const lines = com.line_explanations || [];
    $('note-lines').innerHTML = lines.map(l => `
      <div class="line">
        <span class="lab">${escapeHtml(l.line)}</span>
        <p style="margin:0">${escapeHtml(l.plain_english)}</p>
      </div>
    `).join('');

    $('note-watchfor').innerHTML = (com.watch_for || []).map(x => `<li>${escapeHtml(x)}</li>`).join('');
    $('note-disclosure').innerHTML = (com.disclosure_checklist || []).map(x => `<li>${escapeHtml(x)}</li>`).join('');
    $('note-meta').textContent = [
      com.source ? `source ${com.source}` : '',
      com.model ? `model ${com.model}` : '',
      com.latency_ms ? `${com.latency_ms} ms` : '',
      com.cost_usd != null ? `$${com.cost_usd.toFixed(6)}` : '',
    ].filter(Boolean).join(' / ');

    if (com.source === 'deepseek') {
      $('ai-stamp').textContent = 'Reviewed by AI (DeepSeek)';
    } else {
      $('ai-stamp').textContent = 'Reviewed by deterministic';
    }

    // Charts
    if (d.charts) {
      if (d.charts.balances)   $('fig-balances').src   = d.charts.balances + '?t=' + Date.now();
      if (d.charts.impact)     $('fig-impact').src     = d.charts.impact + '?t=' + Date.now();
      if (d.charts.cumulative) $('fig-cumulative').src = d.charts.cumulative + '?t=' + Date.now();
      if (d.charts.maturity)   $('fig-maturity').src   = d.charts.maturity + '?t=' + Date.now();
    }

    ['dl-xlsx', 'dl-schedule', 'dl-year', 'dl-maturity'].forEach(id => {
      const a = $(id); a.hidden = true; a.removeAttribute('href');
    });
  }

  // ---- Export ------------------------------------------------------
  $('export-btn').addEventListener('click', async () => {
    if (!lastRunId) { $('run-status').textContent = 'Compute a schedule first.'; return; }
    const btn = $('export-btn'); btn.disabled = true;
    try {
      const fd = new FormData(); fd.append('run_id', lastRunId);
      const res = await fetch('/api/export', {
        method: 'POST',
        headers: { 'X-CSRF-Token': getCookie(CSRF_COOKIE) || '' },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      setDl($('dl-xlsx'), data.xlsx, 'Workbook');
      setDl($('dl-schedule'), data.schedule_csv, 'Schedule CSV');
      setDl($('dl-year'), data.year_csv, 'Year impact CSV');
      setDl($('dl-maturity'), data.maturity_csv, 'Maturity CSV');
    } catch (err) {
      $('run-status').textContent = `Export error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });

  function setDl(a, fname, label) {
    if (!fname) { a.hidden = true; return; }
    a.hidden = false;
    a.href = `/api/download/${encodeURIComponent(fname)}`;
    a.textContent = label;
    a.download = fname;
  }
})();
