/* Data layer: polls /api/state, fills the panels, drives the world. */
(function () {
  const $ = id => document.getElementById(id);
  let state = null, lastOk = 0, curve = [], openTask = null;
  const REPLAY = new URLSearchParams(location.search).get('replay');
  function dayZero(s) {
    const start = (s.pnl && s.pnl.start_equity) || 100;
    return Object.assign({}, s, { equity: Object.assign({}, s.equity, { total: start, spot_usdt: start, earn_usdt: 0, holdings_value: 0 }),
      pnl: Object.assign({}, s.pnl, { today: 0, all_time: 0, all_time_pct: 0, drawdown_pct: 0, realized: 0, fees: 0, trades: 0, wins: 0, hwm: start }),
      positions: [], shadow_positions: [], trades: [], shadow_trades: [], tasks: [], log: [],
      activity: Object.assign({}, s.activity, { room: 'hall', name: 'boot', bubble: 'Day 0. 100 USDT. One rule: survive first, grow second.', mood: 'neutral' }),
      square: Object.assign({}, s.square, { activity: { name: 'drafting', room: 'deskwork', bubble: 'Day 0. Setting up the studio. First post: the trailer.', mood: 'neutral', since: Date.now() / 1000 } }) });
  }

  const fmt = (n, d = 2) => (n === null || n === undefined || isNaN(n)) ? '—' : Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
  const sign = (n, d = 2, suf = '') => { if (n === null || n === undefined || isNaN(n)) return '—'; const s = n > 0 ? '+' : ''; return s + fmt(n, d) + suf; };
  const cls = n => n > 0.0001 ? 'pos' : n < -0.0001 ? 'neg' : 'flat';
  const px = n => n === null || n === undefined ? '—' : n >= 1000 ? fmt(n, 0) : n >= 10 ? fmt(n, 2) : fmt(n, 4);
  const ago = ts => { const s = Math.max(0, (Date.now() - ts) / 1000); return s < 60 ? `${Math.floor(s)}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`; };
  const hhmm = ts => new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const dur = ms => { if (!(ms > 0)) return '…'; const s = Math.floor(ms / 1000); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h}h ${String(m).padStart(2, '0')}m` : `${m}m ${String(s % 60).padStart(2, '0')}s`; };

  const ACT = { sleep: 'Sleeping in the bedroom', wake: 'Waking up', roam: 'Roaming the hall', coffee: 'Coffee break in the kitchen', news: 'Reading the news', scan: 'Scanning the 4h charts', trade: 'Placing a trade', charts: 'Watching the charts', earn: 'Parking idle cash in Earn', halt: 'Halted', celebrate: 'Celebrating a win' };

  const SACT = { reading: 'reading replies', drafting: 'drafting a post', publishing: 'publishing', posted: 'posted', failed: 'post failed', night: 'off the clock', break: 'coffee break', filming: 'uploading a video', waiting: 'waiting for the bot', boot: 'starting up' };
  function captionText(s) {
    const a = s.activity || {}; const sa = (s.square && s.square.activity) || null;
    const t = 'trader: ' + (ACT[a.name] || a.name || '') + (a.since ? ` · ${ago(a.since * 1000)}` : '');
    return t + '   |   social: ' + (sa ? (SACT[sa.name] || sa.name || '') + (sa.since ? ` · ${ago(sa.since * 1000)}` : '') : 'not running');
  }
  // side bar (positions, account, activity): closed by default so the house gets the full width
  function setDrawer(open) { document.body.classList.toggle('drawer-open', open); $('drawer').classList.toggle('open', open); try { localStorage.setItem('drawer', open ? '1' : '0'); } catch (e) {} setTimeout(() => window.dispatchEvent(new Event('resize')), 300); }
  $('drawerTab').addEventListener('click', () => setDrawer(!$('drawer').classList.contains('open')));
  $('drawerClose').addEventListener('click', () => setDrawer(false));
  window.addEventListener('keydown', e => { if (e.key === 'p' && !/input|textarea/i.test(document.activeElement.tagName)) setDrawer(!$('drawer').classList.contains('open')); });
  try { if (localStorage.getItem('drawer') === '1') setDrawer(true); } catch (e) {}
  async function poll() {
    try {
      const r = await fetch('/api/state', { cache: 'no-store' });
      if (r.status === 401) { location.reload(); return; }
      let s = await r.json();
      if (REPLAY === 'start') s = dayZero(s);                     // ?replay=start: the account as it looked on day 0 (trailer / intro shots)
      if (s && !s.booting) { state = s; lastOk = Date.now(); render(); window.FableWorld && FableWorld.update(s); }
    } catch (e) { /* offline; keep last state */ }
    $('live').className = 'dot' + (Date.now() - lastOk > 15000 ? ' stale' : '');
  }

  function render() {
    const s = state; const eq = s.equity || {}, pnl = s.pnl || {}, risk = s.risk || {}, a = s.activity || {};
    $('equity').innerHTML = `${fmt(eq.total)}<small> USDT</small>`;
    $('pnlToday').textContent = sign(pnl.today); $('pnlToday').className = cls(pnl.today);
    $('pnlAll').textContent = `${sign(pnl.all_time)} (${sign(pnl.all_time_pct, 1, '%')})`; $('pnlAll').className = cls(pnl.all_time);
    $('dd').textContent = `${fmt(pnl.drawdown_pct, 1)}%`; $('dd').className = pnl.drawdown_pct > 10 ? 'neg' : 'flat';
    const modeEl = $('mode');
    if (risk.halted) { modeEl.textContent = 'HALTED'; modeEl.className = 'badge halt'; }
    else { modeEl.textContent = (s.mode || '').toUpperCase() + (risk.paused ? ' · PAUSED' : ''); modeEl.className = 'badge ' + (s.mode || ''); }
    const n = s.news || {}; $('regime').textContent = `${(n.label || 'neutral')} ${sign(n.score, 2)}` + (n.fng ? ` · F&G ${n.fng.value}` : '');
    $('caption').textContent = captionText(s);
    renderPositions(s); renderAccount(s); renderMarkets(s); renderLog(s); renderTrades(s); renderNews(s); renderPromos(s); renderAbout(s); renderUniverse(s); renderTasks(s); renderFoot(s);
  }

  function renderPositions(s) {
    const ps = s.positions || []; $('posCount').textContent = ps.length ? `${ps.length} / ${s.risk.max_open}` : '';
    $('drawerTab').textContent = ps.length ? `OPEN POSITIONS · ${ps.length}` : 'OPEN POSITIONS';
    if (!ps.length) { $('positions').innerHTML = `<div class="empty">No open positions. ${(s.equity.earn_usdt > 0) ? `${fmt(s.equity.earn_usdt)} USDT is parked in Earn${s.equity.earn_apr ? ` at ${(s.equity.earn_apr * 100).toFixed(1)}% APR` : ''}.` : 'Waiting for a clean 4h breakout.'}</div>`; return; }
    $('positions').innerHTML = ps.map(p => `
      <div class="pcard">
        <div class="h"><span>${esc(p.symbol.replace('USDT', '/USDT'))} <span class="side ${p.side}">${p.side.toUpperCase()}</span> <span style="font-size:10px;color:var(--muted)">${p.venue === 'fut' ? 'futures' : 'spot'}</span></span>
          <span class="${cls(p.upnl)} mono">${sign(p.upnl)} <small>(${sign(p.upnl_pct, 2, '%')} · ${sign(p.r, 2, 'R')})</small></span></div>
        <div class="g mono">
          <div><span class="k">Size</span>${p.qty} (${fmt(p.notional, 0)} USDT)</div>
          <div><span class="k">Entry</span>${px(p.entry)}</div>
          <div><span class="k">Now</span>${px(p.price)}</div>
          <div><span class="k">Stop</span>${px(p.stop)} <small class="${p.side === 'long' ? (p.stop >= p.entry ? 'pos' : 'neg') : (p.stop <= p.entry ? 'pos' : 'neg')}">${p.side === 'long' ? (p.stop >= p.entry ? 'locked' : 'at risk') : (p.stop <= p.entry ? 'locked' : 'at risk')}</small></div>
          <div><span class="k">Opened</span>${ago(p.opened_at)} ago</div>
          <div><span class="k">Stop order</span>${p.stop_order_id ? (String(p.stop_order_id).startsWith('bs:') ? 'engine-managed + disaster stop on exchange @ ' + esc(String(p.stop_order_id).split('@')[1] || '?') : 'on exchange') : '<span style="color:var(--yellow)">engine-managed</span>'}</div>
        </div>
        <div class="why">${esc((s.strategies && s.strategies[p.strategy] && s.strategies[p.strategy].label) || p.strategy)} · ${esc(p.reason)}</div>
      </div>`).join('');
  }

  function renderAccount(s) {
    const e = s.equity, p = s.pnl;
    const rows = [['Spot USDT', fmt(e.spot_usdt)], ['Simple Earn', fmt(e.earn_usdt) + (e.earn_apr ? ` <small class="flat">@ ${(e.earn_apr * 100).toFixed(1)}%</small>` : '')],
      ['Holdings', fmt(e.holdings_value) + (Object.keys(e.holdings || {}).length ? ` <small class="flat">${Object.entries(e.holdings).map(([k, v]) => `${k} ${v}`).join(', ')}</small>` : '')],
      ['Futures wallet', fmt(e.futures_usdt)], ['Start equity', fmt(p.start_equity)], ['High-water mark', fmt(p.hwm)],
      ['Realized PnL', `<span class="${cls(p.realized)}">${sign(p.realized)}</span> <small class="flat">${p.trades} trades · ${p.trades ? Math.round(p.wins / p.trades * 100) : 0}% win · fees ${fmt(p.fees)}</small>`],
      ['Risk / trade', `${s.risk.risk_per_trade_pct}% · daily cap ${s.risk.daily_loss_cap_pct}% · halt at ${s.risk.max_dd_halt_pct}% DD`]];
    const eo = s.earn_opt || {};
    if (eo.table && Object.keys(eo.table).length) rows.push(['Earn optimizer', `<small class="flat">${Object.entries(eo.table).map(([a, v]) => `${a} ${v.apr}%`).join(' · ')}<br>${esc(eo.decision || '')}</small>`]);
    $('account').innerHTML = rows.map(([k, v]) => `<div class="k">${k}</div><div class="mono" style="text-align:right">${v}</div>`).join('');
  }

  function renderMarkets(s) {
    const tb = $('markets').querySelector('tbody');
    tb.innerHTML = Object.entries(s.markets || {}).slice(0, 18).map(([sym, m]) => {
      const up = (m.trend || '').includes('up'); const tcol = m.trend ? (up ? 'pos' : 'neg') : 'flat';
      const tob = m.breakout_above_pct !== undefined ? (up ? `▲ ${fmt(m.breakout_above_pct, 1)}%` : `▼ ${fmt(m.breakdown_below_pct, 1)}%`) : '—';
      return `<tr><td><b>${sym.replace('USDT', '')}</b></td><td class="mono">${px(m.price)}</td><td class="mono ${cls(m.change24h)}">${sign(m.change24h, 2, '%')}</td><td class="${tcol}">${esc(m.trend || '…')}</td><td class="mono">${m.adx ?? '—'}</td><td class="mono">${tob}</td><td class="mono">${m.funding !== null && m.funding !== undefined ? (m.funding * 100).toFixed(3) + '%' : '—'}</td><td style="font-size:10px;color:var(--muted)">${(m.tags || []).join(', ')}</td></tr>`;
    }).join('');
  }

  function renderLog(s) {
    $('tab-log').innerHTML = (s.log || []).map(e => `<div><time>${hhmm(e.ts)}</time><span class="k ${esc(e.kind)}">${esc(e.kind)}</span><span>${esc(e.text)}</span></div>`).join('') || '<div class="empty">Nothing yet.</div>';
  }

  function hideShadow() { try { return localStorage.getItem('hideShadow') === '1'; } catch (e) { return false; } }
  $('hideShadow').checked = hideShadow();
  $('hideShadow').addEventListener('change', () => { try { localStorage.setItem('hideShadow', $('hideShadow').checked ? '1' : '0'); } catch (e) {} if (state) renderTrades(state); });
  function renderTrades(s) {
    const tb = $('trades').querySelector('tbody');
    const sh = (s.shadow_trades || []).map(t => `<tr style="opacity:.75"><td>${new Date(t.exit_at).toLocaleDateString([], { month: 'short', day: 'numeric' })} ${hhmm(t.exit_at)}</td><td><b>${t.symbol.replace('USDT', '')}</b> <span class="tag shadow">shadow</span></td><td><span class="side ${t.side}">${t.side}</span></td><td class="mono">${px(t.entry)}</td><td class="mono">${px(t.exit)}</td><td class="mono ${cls(t.r)}">${sign(t.r, 2, 'R')}</td><td style="white-space:normal;max-width:160px;font-size:11px;color:var(--muted)">${esc(t.why_closed)} · ${esc(t.strategy)}</td></tr>`).join('');
    window.__shadowRows = sh;
    tb.innerHTML = (s.trades || []).map(t => `<tr><td>${new Date(t.exit_at).toLocaleDateString([], { month: 'short', day: 'numeric' })} ${hhmm(t.exit_at)}</td><td><b>${t.symbol.replace('USDT', '')}</b></td><td><span class="side ${t.side}">${t.side}</span></td><td class="mono">${px(t.entry)}</td><td class="mono">${px(t.exit)}</td><td class="mono ${cls(t.pnl)}">${sign(t.pnl)}</td><td style="white-space:normal;max-width:160px;font-size:11px;color:var(--muted)">${esc(t.why_closed)}${t.strategy ? ' · ' + esc(t.strategy) : ''}</td></tr>`).join('') + (hideShadow() ? '' : (window.__shadowRows || '')) || `<tr><td colspan="7" class="empty">${hideShadow() && (s.shadow_trades || []).length ? 'No closed real trades yet (' + s.shadow_trades.length + ' shadow hidden).' : 'No closed trades yet.'}</td></tr>`;
  }

  function renderNews(s) {
    const n = s.news || {}; const pos = ((n.score || 0) + 1) / 2 * 100;
    $('tab-news').innerHTML = `<div style="font-size:12px;color:var(--muted)">Mood <b class="${cls(n.score)}">${n.label || '—'} ${sign(n.score, 2)}</b> · Fear &amp; Greed <b>${n.fng ? `${n.fng.value} ${esc(n.fng.label)}` : '—'}</b> · read ${n.ts ? ago(n.ts) + ' ago' : 'never'}${n.llm ? ` · LLM: <i>${esc(n.llm_reason)}</i>` : ' · keyword scorer only'}${n.shock ? ' · <b class="neg">SHOCK</b>' : ''}</div>
      <div class="gauge"><i style="left:${pos}%"></i></div>` +
      (n.headlines || []).map(h => `<div class="h"><span class="s" style="background:${h.score > 0.2 ? 'var(--green)' : h.score < -0.2 ? 'var(--red)' : 'var(--muted)'}"></span><span>${h.url ? `<a href="${esc(h.url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(h.title)}</a>` : esc(h.title)} <span class="src">${esc(h.source)}</span></span></div>`).join('');
  }

  let lastTasksKey = '', showDone = false;
  function tasksCollapsed() { try { return localStorage.getItem('tasksCollapsed') === '1'; } catch (e) { return false; } }
  // "Claim reward: BANK Trading Tournament: ..." -> "BANK"
  const tourName = t => ((t.title || '').match(/(?:Claim reward:\s*)?(\S+)\s+Trading Tournament/i) || [])[1] || t.title;
  const tourEnd = t => { const e = t.campaign && t.campaign.period_end; const d = e ? new Date(e.replace(' ', 'T') + 'Z') : null; return d && !isNaN(d) ? d : null; };
  const inDays = d => { const h = (d - Date.now()) / 3.6e6; return h <= 0 ? 'ended' : h < 36 ? `ends in ${Math.round(h)}h` : `ends in ${Math.round(h / 24)}d`; };
  const shortDate = x => { const d = new Date(String(x).length <= 10 ? x + 'T00:00:00' : x); return isNaN(d) ? String(x) : d.toLocaleDateString([], { day: 'numeric', month: 'short' }); };
  function renderTasks(s, force) {
    const tasks = s.tasks || [];
    const collapsed = tasksCollapsed();
    const key = JSON.stringify(tasks.map(t => [t.id, t.status, t.progress && t.progress.volume_done, t.progress && t.progress.state])) + '|' + openTask + '|' + collapsed + '|' + showDone;
    if (!force && key === lastTasksKey) return;   // do not rebuild the bar on every poll (keeps clicks stable)
    lastTasksKey = key;
    const active = t => ['pending', 'joined', 'running'].includes(t.status);
    // tournament rewards live in their own row: rewards to claim now, and tournaments we qualified in that have not ended yet
    const claims = tasks.filter(t => active(t) && (t.key || '').startsWith('claim-')).sort((a, b) => String(a.deadline || '9').localeCompare(String(b.deadline || '9')));
    const qualified = tasks.filter(t => !active(t) && t.progress && t.progress.volume_done > 0 && t.progress.tournament && t.progress.tournament.hours_left > 0);
    const pending = tasks.filter(t => active(t) && !claims.includes(t));
    const done = tasks.filter(t => !active(t) && !qualified.includes(t));
    const chip = (t, label, dot, extra) => `<span class="chip ${extra || ''} ${openTask === t.id ? 'on' : ''}" data-id="${t.id}" title="${esc(t.title)}"><i class="${dot}"></i>${label}</span>`;
    const bar = $('tbar');
    const summary = [`${pending.length} pending`, claims.length ? `<b class="pos">${claims.length} reward${claims.length > 1 ? 's' : ''} to claim</b>` : '', qualified.length ? `${qualified.length} qualified` : ''].filter(Boolean).join(' · ');
    bar.classList.toggle('collapsed', collapsed);
    bar.innerHTML = `<div class="thead"><button class="ttog" id="ttog" aria-expanded="${!collapsed}" title="${collapsed ? 'Show' : 'Hide'} tasks">▾</button><span class="tt">Tasks for you</span><span class="tsum">${summary}</span></div>` +
      (collapsed ? '' :
        `<div class="trow">` +
          pending.map(t => chip(t, `${t.status === 'running' ? '⟳ ' : t.status === 'joined' ? '✓ ' : ''}${esc(t.title)}`, t.status === 'running' ? 'good' : esc(t.fit))).join('') +
          (done.length ? `<span class="chip more" id="tdone">${showDone ? 'Hide done' : `Done (${done.length})`}</span>` + (showDone ? done.map(t => chip(t, esc(t.title), '', 'done')).join('') : '') : '') +
          (!tasks.length ? '<span class="empty">Nothing yet. The bot scouts Binance campaigns every 6 hours and lists the ones a small account can claim.</span>' : '') +
        `</div>` +
        (claims.length || qualified.length ? `<div class="trow rw"><span class="tl">Tournament rewards</span>` +
          (claims.length ? `<span class="sub">Claim now</span>` + claims.map(t => chip(t, `<b>${esc(tourName(t))}</b>${t.deadline ? ` · by ${esc(shortDate(t.deadline))}` : ''}`, 'good', 'claim')).join('') : '') +
          (qualified.length ? `<span class="sub">Qualified · waiting for results</span>` + qualified.map(t => { const e = tourEnd(t); return chip(t, `<b>${esc(tourName(t))}</b> · ${e ? inDays(e) : Math.round(t.progress.tournament.hours_left) + 'h left'}`, 'maybe'); }).join('') : '') +
          `</div>` : ''));
    $('ttog').addEventListener('click', () => { try { localStorage.setItem('tasksCollapsed', collapsed ? '0' : '1'); } catch (e) {} if (!collapsed) openTask = null; renderTasks(state, true); });
    const dn = $('tdone'); if (dn) dn.addEventListener('click', () => { showDone = !showDone; renderTasks(state, true); });
    bar.querySelectorAll('.chip[data-id]').forEach(c => c.addEventListener('click', () => { const id = +c.dataset.id; openTask = openTask === id ? null : id; renderTasks(state, true); }));
    const t = collapsed ? null : tasks.find(x => x.id === openTask);
    const d = $('tdetail');
    if (!t) { d.style.display = 'none'; return; }
    d.style.display = '';
    const camp = t.campaign || {}; const prog = t.progress || {}; const an = prog.analysis || t.preview || null;
    let volHtml = '';
    if (camp && camp.threshold_volume_usdt) {
      volHtml += `<div class="m">Campaign mechanics: ${esc(camp.product || '?')} volume on ${(camp.pairs || []).map(x => x.replace('USDT', '/USDT')).join(', ') || 'any pair'} · threshold ${fmt(camp.threshold_volume_usdt, 0)} USDT · reward ${esc(camp.reward_type || '?')}${camp.reward_value_usdt ? ` ≈ ${fmt(camp.reward_value_usdt, 2)} USDT (${esc(camp.reward_kind || '')})` : ''}${camp.period_end ? ` · ends ${esc(camp.period_end)} UTC` : ''}</div>`;
    }
    if (an) volHtml += `<div class="m">Bot verdict: <b class="${an.decision === 'go' ? 'pos' : 'flat'}">${an.decision === 'go' ? 'will generate the volume' : 'will not churn'}</b> — ${esc(an.why)}${an.cost !== undefined ? ` (est. fees ${fmt(an.cost, 2)} USDT)` : ''}</div>`;
    if (prog.state) {
      const pct = prog.target ? Math.min(100, prog.volume_done / prog.target * 100) : 0;
      const tr = prog.tournament;
      if (tr) volHtml += `<div class="m">Leaderboard (${ago(tr.checked)} ago): ${fmt(tr.eligible || 0, 0)} eligible · rank 1000 needs ${fmt(tr.rank1001_volume || 0, 0)} USDT · tail reward shown ${tr.tail_reward_shown ?? '?'} · ${tr.hours_left}h left · <b>${esc(tr.decision)}</b>: ${esc(tr.why)}</div>`;
      if (prog.window_volume !== undefined) volHtml += `<div class="m">Rolling-window volume covered by other churn: ${fmt(prog.window_volume, 0)} USDT</div>`;
      volHtml += `<div class="m">Volume progress: <b>${fmt(prog.volume_done || 0, 0)} / ${fmt(prog.target || 0, 0)} USDT</b> · fees ${fmt(prog.fees || 0, 3)} · drift <span class="${cls(prog.drift_pnl)}">${sign(prog.drift_pnl || 0, 3)}</span> · ${prog.clips || 0} round trips · state ${esc(prog.state)}</div>
        <div class="gauge" style="background:var(--panel2)"><i style="left:${pct}%"></i></div>`;
      if (prog.log && prog.log.length) volHtml += `<div class="m" style="font-family:ui-monospace,monospace;font-size:11px">${prog.log.slice(-4).map(esc).join('<br>')}</div>`;
    }
    const st = t.status;
    const btns = [t.url ? `<a class="btn p" href="${esc(t.url)}" target="_blank" rel="noopener">Open on Binance ↗</a>` : ''];
    if (st === 'pending') btns.push(`<button class="btn g" data-act="joined">I joined ✓</button>`, `<button class="btn" data-act="done">Done</button>`, `<button class="btn" data-act="dismissed">Not for me</button>`);
    else if (st === 'running') btns.push(`<button class="btn" data-act="stop">Stop churning</button>`, `<button class="btn" data-act="done">Done</button>`);
    else if (st === 'joined') btns.push(`<button class="btn g" data-act="joined">Re-check / start</button>`, `<button class="btn" data-act="done">Done</button>`, `<button class="btn" data-act="dismissed">Not for me</button>`);
    else btns.push(`<button class="btn" data-act="pending">Reopen</button>`);
    d.innerHTML = `<h4>${esc(t.title)} <span class="tag ${t.fit === 'good' ? 'easy' : t.fit}">${t.fit === 'good' ? 'worth it' : t.fit === 'maybe' ? 'check' : 'probably not'}</span> ${st !== 'pending' ? `<span class="tag ${st === 'running' ? 'live' : ''}">${esc(st)}</span>` : ''}</h4>
      <div class="m">${t.reward ? `Reward: <b>${esc(t.reward)}</b> · ` : ''}${t.deadline ? `Deadline: <b>${esc(t.deadline)}</b> · ` : ''}${esc(t.kind)} · added ${ago(t.created_at)} ago</div>
      ${t.why ? `<div class="m">${esc(t.why)}</div>` : ''}
      <ol>${(t.steps || []).map(x => `<li>${esc(x)}</li>`).join('')}</ol>
      ${t.note ? `<div class="m">Cost / catch: ${esc(t.note)}</div>` : ''}
      ${volHtml}
      <div class="btns">${btns.join('')}</div>`;
    d.querySelectorAll('button[data-act]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      await fetch('/api/task', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id: t.id, action: b.dataset.act }) });
      if (b.dataset.act === 'done' || b.dataset.act === 'dismissed') openTask = null;
      lastTasksKey = ''; poll();
    }));
  }

  function renderPromos(s) {
    const ps = s.promos || [];
    const label = { easy: 'claimable', maybe: 'check', 'needs-volume': 'needs volume', 'other-region': 'other region' };
    $('tab-promos').innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:6px">Binance campaigns the bot spotted (refreshed every 6h). Claiming needs the Binance app: Rewards Hub or the campaign page. Green = realistic for a small account.</div>` +
      (ps.map(p => `<div class="h"><span class="tag ${p.tag}">${label[p.tag] || p.tag}</span><span><a href="${esc(p.url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(p.title)}</a> <span class="src">${p.ts ? ago(p.ts) + ' ago' : ''}</span></span></div>`).join('') || '<div class="empty">Nothing scouted yet.</div>');
  }

  function renderAbout(s) {
    const st = s.strategies || {}; const r = s.risk || {};
    const fmtR = v => v === null || v === undefined ? '—' : sign(v, 2, 'R');
    const fmtPF = v => v === null || v === undefined ? '—' : fmt(v, 2);
    const cards = Object.entries(st).map(([name, v]) => {
      const live = v.live || {}, sh = v.shadow || {};
      const stats = v.mode === 'live' ? live : sh;
      const open = (s.shadow_positions || []).filter(p => p.strategy === name);
      return `<div class="scard">
        <div class="h"><span>${esc(v.label)} <span class="tag ${v.mode}">${v.mode === 'live' ? 'LIVE' : 'SHADOW'}</span></span>
          <span style="font-weight:400;color:var(--muted)">${v.timeframe} · ${v.symbols} pairs${v.btc_filter ? ' · BTC filter' : ''} · risk ${v.risk_pct}% · max ${v.max_positions}</span></div>
        <div class="g mono">
          <div><span class="k">Trades</span>${stats.trades || 0} <small class="flat">(${stats.open || 0} open)</small></div>
          <div><span class="k">Win rate</span>${stats.win_rate === null || stats.win_rate === undefined ? '—' : fmt(stats.win_rate, 0) + '%'}</div>
          <div><span class="k">Expectancy</span><span class="${cls(stats.expectancy_r)}">${fmtR(stats.expectancy_r)}</span></div>
          <div><span class="k">${v.mode === 'live' ? 'PnL' : 'Profit factor'}</span>${v.mode === 'live' ? `<span class="${cls(live.pnl)}">${sign(live.pnl)}</span>` : fmtPF(sh.profit_factor)}</div>
        </div>
        ${v.next_bar_close ? `<div class="d">next scan in ${dur(v.next_bar_close - Date.now())}${v.last_scan ? ` · last ${ago(v.last_scan * 1000)} ago` : ''}</div>` : `<div class="d">event-driven: checks the tape after every news read (every ${(s.news && s.news.interval) || 3} min)</div>`}
        ${open.length ? `<div class="d">Shadow open: ${open.map(p => `${p.side.toUpperCase()} ${esc(p.symbol.replace('USDT', ''))} ${sign(p.r, 2, 'R')}`).join(', ')}</div>` : ''}
        ${v.mode === 'shadow' ? `<div class="d">Paper only inside the live engine. It earns real money once its scorecard proves out (≥40 trades, profit factor ≥ 1.3, expectancy ≥ 0.15R). The owner flips <b>mode</b> to live in config.json.</div>` : ''}
      </div>`;
    }).join('');
    $('tab-about').innerHTML = cards + `<div class="foot" style="margin-top:6px">Global risk: max ${r.max_open} open positions, ${r.max_total_risk_pct}% total open risk, ${r.daily_loss_cap_pct}% daily loss cap, hard halt at ${r.max_dd_halt_pct}% drawdown. BTC daily bias is <b class="${s.btc_bias > 0 ? 'pos' : s.btc_bias < 0 ? 'neg' : 'flat'}">${s.btc_bias > 0 ? 'up' : s.btc_bias < 0 ? 'down' : 'unknown'}</b> (EMA20/60 on daily closes); long-only strategies on alts wait for it to be up. Longs on spot, shorts on USDⓈ-M futures (isolated). Idle USDT sleeps in Simple Earn. Stops live on the exchange.</div>`;
  }

  function renderUniverse(s) {
    const u = s.universe || [];
    $('tab-universe').innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:6px">${u.length} Binance USDT pairs with ≥ $10M daily volume (stables, pegged and tokenized stocks removed; refreshed every 6h). Tags from CoinGecko categories.</div>
      <table><thead><tr><th>Pair</th><th>Tier</th><th>24h volume</th><th>Tags</th></tr></thead><tbody>` +
      u.map(x => `<tr><td><b>${esc(x.symbol.replace('USDT', ''))}</b></td><td>${esc(x.tier)}</td><td class="mono">$${fmt(x.quote_volume / 1e6, 0)}M</td><td style="font-size:11px;color:var(--muted)">${(x.tags || []).join(', ')}</td></tr>`).join('') + '</tbody></table>';
  }

  function renderFoot(s) {
    const errs = (s.errors || []).length ? `<div class="err">${esc(s.errors.slice(-3).join('\n'))}</div>` : '';
    const sq = s.square || {};
    const sched = (sq.schedule || []).map(x => `<span class="k ${x.status === 'posted' ? 'square' : x.status === 'due' ? 'task' : 'skip'}" title="${x.status}">${x.time} ${esc(x.kind)}${x.status === 'posted' ? ' ✓' : x.status === 'due' ? ' …' : ''}</span>`).join(' ');
    const sqHtml = sq.enabled ? `Binance Square: ${sq.posts_today || 0} post(s) today · today's slots ${sched}${sq.last_error ? ` · last error: ${esc(sq.last_error)}` : ''}${(sq.recent || []).length ? '<br>' + sq.recent.slice(0, 3).map(p => `${ago(p.ts)} ago · ${esc(p.kind)} · ${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener">${esc(p.text.slice(0, 70))}…</a>` : esc(p.text.slice(0, 70)) + '…'}`).join('<br>') : ''}<br>` : 'Binance Square posting: off (no SQUARE_API_KEY in .env)<br>';
    const bg = s.button || {};
    let bgHtml = '';
    if (bg.status && bg.status !== 'sampling') bgHtml = `Button game sampler: ${esc(bg.status)}${bg.error ? ' (' + esc(bg.error) + ')' : ''}<br>`;
    if (bg.status === 'off') bgHtml = '';                    // the Button Game ended 11 Oct 2026 and its sampler is off: no stale stats
    else if (bg.last) {
      const hrs = Object.entries(bg.hours || {}).filter(([h, v]) => v.rate != null && v.minutes >= 3).sort((a, b) => a[1].rate - b[1].rate);
      const quiet = hrs.slice(0, 4).map(([h, v]) => `${String(h).padStart(2, '0')}:00 UTC ${v.rate}/s (max gap ${v.max_gap}s)`).join(' · ');
      bgHtml = `Button game sampler: last ${ago(bg.last.ts)} ago, ${bg.last.resets} clicks in ${Math.round(bg.last.seconds)}s (${(bg.last.resets / Math.max(1, bg.last.seconds)).toFixed(2)}/s, max gap ${bg.last.max_gap}s), attempts ${bg.last.attempts ?? '?'} · ${bg.minutes} min sampled${quiet ? ' · quietest: ' + quiet : ''}<br>`;
    }
    $('foot').innerHTML = sqHtml + bgHtml + `Mode <b>${esc(s.mode)}</b> · up ${dur(s.uptime_sec * 1000)} · last update ${ago(s.ts)} ago · ${s.public_url ? `<a href="${esc(s.public_url)}">${esc(s.public_url.replace('https://', ''))}</a>` : 'local only'}<br>
      Owner controls: create a file named <b>PAUSE</b> (no new entries), <b>STOP</b> (flatten &amp; halt), <b>RESUME</b> (clear a halt) in the bot folder.${errs}`;
  }

  // ---- equity curve ----
  async function loadCurve() {
    try { const r = await fetch('/api/curve?hours=720', { cache: 'no-store' }); curve = await r.json();
      if (REPLAY === 'start') { const v = (state && state.pnl && state.pnl.start_equity) || 100; curve = curve.slice(0, 40).map((p, i) => [p[0], v + Math.sin(i / 3) * 0.02]); }
      drawCurve(); } catch (e) { }
  }
  function drawCurve() {
    const c = $('curve'); const dpr = window.devicePixelRatio || 1; const w = c.clientWidth, h = c.clientHeight; c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, w, h);
    if (!curve || curve.length < 2) { g.fillStyle = '#8a93a8'; g.font = '12px Inter, sans-serif'; g.fillText('Equity history builds up over time.', 8, h / 2); return; }
    const ys = curve.map(p => p[1]); const mn = Math.min(...ys), mx = Math.max(...ys); const pad = (mx - mn) * 0.15 || 1;
    const x = i => 4 + i / (curve.length - 1) * (w - 8), y = v => h - 4 - (v - (mn - pad)) / ((mx + pad) - (mn - pad)) * (h - 8);
    const up = ys[ys.length - 1] >= ys[0]; const col = up ? '#3ddc84' : '#ff5c6c';
    const grad = g.createLinearGradient(0, 0, 0, h); grad.addColorStop(0, up ? 'rgba(61,220,132,0.25)' : 'rgba(255,92,108,0.25)'); grad.addColorStop(1, 'rgba(0,0,0,0)');
    g.beginPath(); g.moveTo(x(0), h); curve.forEach((p, i) => g.lineTo(x(i), y(p[1]))); g.lineTo(x(curve.length - 1), h); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath(); curve.forEach((p, i) => i ? g.lineTo(x(i), y(p[1])) : g.moveTo(x(i), y(p[1]))); g.strokeStyle = col; g.lineWidth = 1.5; g.stroke();
    g.fillStyle = '#8a93a8'; g.font = '11px Inter, sans-serif'; g.textAlign = 'right'; g.fillText(fmt(mx), w - 6, 12); g.fillText(fmt(mn), w - 6, h - 6);
    g.textAlign = 'left'; g.fillText(new Date(curve[0][0]).toLocaleDateString(), 6, h - 6);
  }

  // ---- tabs, clock, countdown ----
  document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b));
    ['log', 'trades', 'news', 'promos', 'about', 'universe'].forEach(t => $('tab-' + t).style.display = b.dataset.tab === t ? '' : 'none');
  }));
  setInterval(() => {
    $('clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    if (state && state.strategy) $('countdown').textContent = dur(state.strategy.next_bar_close - Date.now());
    if (state) $('caption').textContent = captionText(state);
  }, 1000);
  window.addEventListener('resize', drawCurve);

  const REMOTE = !/^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  poll(); setInterval(poll, REMOTE ? 15000 : 6000);          // tunnel bandwidth: the state is ~115 KB raw
  loadCurve(); setInterval(loadCurve, 60000);
})();
