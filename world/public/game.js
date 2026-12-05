/* Fable world: a small pixel house where the survivor lives, plus the social studio on the left where the social worker
   sits. Pure canvas, no assets. The trader is driven by state.activity, the social worker by state.square.activity
   (the social worker's state file, served by the engine). */
(function () {
  const W = 1240, H = 540, CY = 270, CX = 760, OX = 280;          // the four original rooms are shifted right by OX for the studio
  const canvas = document.getElementById('game');
  const ctx = canvas.getContext('2d');
  ctx.scale(canvas.width / W, canvas.height / H);           // logical 1240x540, drawn at 2x for crisp text
  ctx.imageSmoothingEnabled = false;

  const ROOMS = {
    studio:      { x: 20,  y: 20,  w: 230, h: 500, door: { x: 236, y: CY }, side: true, spot: { x: 140, y: 128 }, label: 'SOCIAL STUDIO', floor: '#2a2e2a', wall: '#3a463a' },
    bedroom:     { x: OX + 20,  y: 20,  w: 420, h: 210, door: { x: OX + 230, y: 230 }, spot: { x: OX + 300, y: 150 }, label: 'BEDROOM',      floor: '#2a2438', wall: '#3b3350' },
    newsroom:    { x: OX + 520, y: 20,  w: 420, h: 210, door: { x: OX + 730, y: 230 }, spot: { x: OX + 700, y: 175 }, label: 'NEWS ROOM',    floor: '#22303a', wall: '#2f4452' },
    kitchen:     { x: OX + 20,  y: 310, w: 420, h: 210, door: { x: OX + 230, y: 310 }, spot: { x: OX + 250, y: 430 }, spot2: { x: OX + 330, y: 470 }, label: 'KITCHEN', floor: '#2e3626', wall: '#414c35' },
    tradingroom: { x: OX + 520, y: 310, w: 420, h: 210, door: { x: OX + 730, y: 310 }, spot: { x: OX + 700, y: 450 }, label: 'TRADING ROOM', floor: '#1e2740', wall: '#2b3a5e' },
  };
  const ROOM_OF = { sleep: 'bedroom', wake: 'bedroom', halt: 'bedroom', news: 'newsroom', coffee: 'kitchen',
                    scan: 'tradingroom', trade: 'tradingroom', charts: 'tradingroom', earn: 'tradingroom', roam: 'hall', celebrate: 'hall' };
  // social worker: API room -> 2D room + spot + pose
  const SOCIAL_ROOM = { deskwork: ['studio', 'desk', 'type'], deskread: ['studio', 'desk', 'read'], studio: ['studio', 'stage', 'film'],
                        couch: ['studio', 'couch', 'nap'], kitchen: ['kitchen', 'spot2', 'coffee'], hall: ['hall', null, 'roam'] };
  const STUDIO_SPOTS = { desk: { x: 140, y: 128 }, stage: { x: 150, y: 290 }, couch: { x: 130, y: 470 } };

  function makeChar(o) { return Object.assign({ x: 0, y: 0, dir: 1, frame: 0, path: [], room: 'hall', act: 'roam', walking: false, bob: Math.random() * 3, lastKey: '', roamTimer: 0, bubble: '', mood: 'calm', pal: {} }, o); }
  const trader = makeChar({ x: ROOMS.bedroom.spot.x, y: ROOMS.bedroom.spot.y, room: 'bedroom', act: 'wake', name: 'trader',
                            pal: { SKIN: '#f2c9a0', HAIR: '#2b1d14', TOP: '#4f8cff', TOP2: '#3a6fd6', PANTS: '#2a2f45', SHOE: '#1a1a1a' } });
  const social = makeChar({ x: STUDIO_SPOTS.desk.x, y: STUDIO_SPOTS.desk.y, room: 'studio', act: 'read', name: 'social',
                            pal: { SKIN: '#e8b892', HAIR: '#5a3a1a', TOP: '#3fbf8a', TOP2: '#2f9a6c', PANTS: '#3a3340', SHOE: '#2a1a10' }, glasses: true });
  const chars = [trader, social];
  let state = null, socialState = null, headlines = [], floaters = [], confetti = [], tickerX = W, lastT = 0;

  function inRoom(r, x, y) { return x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h; }
  function whereAmI(x, y) { for (const k in ROOMS) if (inRoom(ROOMS[k], x, y)) return k; return 'hall'; }

  function pathTo(ch, target) {
    // axis-aligned waypoints through the corridors; every door is reached at corridor level (door.y == CY for side doors)
    const cur = whereAmI(ch.x, ch.y);
    const pts = [];
    let x = ch.x, y = ch.y;
    if (cur !== 'hall') {
      const r = ROOMS[cur];
      pts.push({ x: r.door.x, y }); pts.push({ x: r.door.x, y: r.door.y }); pts.push({ x: r.door.x, y: CY });
      x = r.door.x; y = CY;
    } else if (Math.abs(y - CY) > 2) { pts.push({ x: CX, y }); pts.push({ x: CX, y: CY }); x = CX; y = CY; }
    if (target.room === 'hall') {
      if (Math.abs(target.y - CY) > 2) { pts.push({ x: CX, y: CY }); pts.push({ x: CX, y: target.y }); }
      else pts.push({ x: target.x, y: CY });
    } else {
      const r = ROOMS[target.room];
      pts.push({ x: r.door.x, y: CY }); pts.push({ x: r.door.x, y: r.door.y }); pts.push({ x: r.door.x, y: target.y }); pts.push({ x: target.x, y: target.y });
    }
    return pts;
  }
  function goTo(ch, room, x, y) { ch.path = pathTo(ch, { room, x, y }); ch.walking = ch.path.length > 0; }
  function pickRoamPoint(ch) {
    if (Math.random() < 0.6) goTo(ch, 'hall', 300 + Math.random() * 900, CY);
    else goTo(ch, 'hall', CX, 40 + Math.random() * 460);
  }
  function burst(ch) { for (let i = 0; i < 60; i++) confetti.push({ x: ch.x, y: ch.y - 30, vx: (Math.random() - .5) * 220, vy: -80 - Math.random() * 220, c: ['#3ddc84', '#ffcc4d', '#4f8cff', '#ff5c6c', '#b48cff'][i % 5], t: 1.6 }); }

  window.FableWorld = {
    /** preview helper: FableWorld.say('trader'|'social', text) parks the character and shows the bubble */
    say(name, msg) { const ch = name === 'social' ? social : trader; ch.path = []; ch.walking = false; ch.bubble = msg; ch.frozen = Date.now() + 15000; },
    update(s) {
      if (trader.frozen > Date.now() || social.frozen > Date.now()) return;
      state = s;
      const a = s.activity || {};
      headlines = (s.news && s.news.headlines || []).map(h => h.title);
      trader.bubble = a.bubble || ''; trader.mood = a.mood || 'calm';
      const room = ROOM_OF[a.name] || 'hall';
      if (a.name !== trader.lastKey || (room !== 'hall' && trader.room !== room && !trader.walking)) {
        trader.lastKey = a.name; trader.act = a.name;
        if (room === 'hall') { trader.roamTimer = 0; pickRoamPoint(trader); }
        else goTo(trader, room, ROOMS[room].spot.x, ROOMS[room].spot.y);
        if (a.name === 'celebrate') burst(trader);
        if (a.name === 'news') floaters = [];
      }
      socialState = s.square || null;
      const sa = (socialState && socialState.activity) || { room: 'deskread', name: 'off', bubble: 'Social worker is not running.', mood: 'worried' };
      social.bubble = sa.bubble || ''; social.mood = sa.mood || 'calm';
      const [sroom, spotKey, pose] = SOCIAL_ROOM[sa.room] || SOCIAL_ROOM.deskread;
      const key = sa.room + '|' + sa.name + '|' + (sa.since || '');
      if (key !== social.lastKey || (sroom !== 'hall' && social.room !== sroom && !social.walking)) {
        social.lastKey = key; social.act = pose;
        if (sroom === 'hall') { social.roamTimer = 0; pickRoamPoint(social); }
        else if (sroom === 'studio') { const p = STUDIO_SPOTS[spotKey]; goTo(social, 'studio', p.x, p.y); }
        else goTo(social, sroom, ROOMS[sroom][spotKey].x, ROOMS[sroom][spotKey].y);
        if (sa.name === 'posted' || sa.mood === 'happy') burst(social);
      }
    }
  };

  // ---------------- update ----------------
  function stepChar(ch, dt) {
    const speed = 95;
    if (ch.path.length) {
      const p = ch.path[0]; const dx = p.x - ch.x, dy = p.y - ch.y; const d = Math.hypot(dx, dy);
      if (d < 2) { ch.x = p.x; ch.y = p.y; ch.path.shift(); if (!ch.path.length) { ch.walking = false; ch.room = whereAmI(ch.x, ch.y); } }
      else { const m = Math.min(d, speed * dt); ch.x += dx / d * m; ch.y += dy / d * m; if (Math.abs(dx) > 1) ch.dir = dx > 0 ? 1 : -1; ch.walking = true; }
      ch.frame += dt * 9;
    } else if (ch.act === 'roam' || ch.act === 'celebrate') {
      ch.roamTimer += dt; if (ch.roamTimer > 2 + Math.random() * 3) { ch.roamTimer = 0; if (ch.act === 'roam') pickRoamPoint(ch); }
    }
    ch.bob += dt;
  }
  function step(dt) {
    chars.forEach(ch => stepChar(ch, dt));
    tickerX -= dt * 60; if (tickerX < -4000) tickerX = W;
    if (trader.act === 'news' && !trader.walking && headlines.length && Math.random() < dt * 0.5)
      floaters.push({ text: headlines[Math.floor(Math.random() * headlines.length)], x: OX + 560 + Math.random() * 200, y: 120, t: 0 });
    floaters.forEach(f => { f.t += dt; f.y -= dt * 14; }); floaters = floaters.filter(f => f.t < 6);
    confetti.forEach(c => { c.t -= dt; c.x += c.vx * dt; c.y += c.vy * dt; c.vy += 400 * dt; }); confetti = confetti.filter(c => c.t > 0);
  }

  // ---------------- drawing helpers ----------------
  function px(x, y, w, h, c) { ctx.fillStyle = c; ctx.fillRect(Math.round(x), Math.round(y), w, h); }
  const FONT = size => `700 ${size}px Inter, 'Segoe UI', system-ui, sans-serif`;
  function text(t, x, y, size, color, align, outline) {
    ctx.font = FONT(size); ctx.textAlign = align || 'left'; ctx.textBaseline = 'top';
    if (outline !== false && !/^#[0-3]|^#7a3030|^#222|^#111/.test(color)) { ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(2, size / 6); ctx.strokeStyle = 'rgba(0,0,0,0.85)'; ctx.strokeText(t, x, y); }
    ctx.fillStyle = color; ctx.fillText(t, x, y);
  }
  function fit(t, maxW, size) { ctx.font = FONT(size); t = String(t); if (ctx.measureText(t).width <= maxW) return t; while (t.length > 1 && ctx.measureText(t + '…').width > maxW) t = t.slice(0, -1); return t + '…'; }
  function wrap(t, maxW, size) {
    ctx.font = FONT(size); const words = String(t).split(' '); const lines = []; let cur = '';
    for (const w of words) { const test = cur ? cur + ' ' + w : w; if (ctx.measureText(test).width > maxW && cur) { lines.push(cur); cur = w; } else cur = test; }
    if (cur) lines.push(cur);
    const max = arguments[3] || 4;
    if (lines.length > max) { lines.length = max; let last = lines[max - 1]; while (last.length > 1 && ctx.measureText(last + '…').width > maxW) last = last.slice(0, -1).replace(/\s+$/, ''); lines[max - 1] = last + '…'; }
    return lines;
  }
  function roundRect(x, y, w, h, r, fill, stroke) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); } if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 2; ctx.stroke(); }
  }

  function drawRoom(r) {
    roundRect(r.x - 8, r.y - 8, r.w + 16, r.h + 16, 8, r.wall);
    px(r.x - 8, r.y - 8, r.w + 16, 3, 'rgba(255,255,255,0.10)');                         // lit top edge of the wall
    px(r.x - 8, r.y + r.h + 5, r.w + 16, 3, 'rgba(0,0,0,0.35)');                           // wall base
    roundRect(r.x, r.y, r.w, r.h, 4, r.floor);
    ctx.strokeStyle = 'rgba(255,255,255,0.045)'; ctx.lineWidth = 1;
    if (r.label === 'KITCHEN') { for (let gx = r.x; gx < r.x + r.w; gx += 30) for (let gy = r.y; gy < r.y + r.h; gy += 30) if (((gx - r.x) / 30 + (gy - r.y) / 30) % 2 === 0) px(gx, gy, 30, 30, 'rgba(255,255,255,0.035)'); }
    else { for (let gy = r.y; gy < r.y + r.h; gy += 18) { ctx.beginPath(); ctx.moveTo(r.x, gy); ctx.lineTo(r.x + r.w, gy); ctx.stroke(); }
      for (let gx = r.x + ((r.x / 7) | 0) % 90; gx < r.x + r.w; gx += 90) { ctx.beginPath(); ctx.moveTo(gx, r.y); ctx.lineTo(gx, r.y + r.h); ctx.stroke(); } }
    const g = ctx.createLinearGradient(0, r.y, 0, r.y + 40); g.addColorStop(0, 'rgba(0,0,0,0.28)'); g.addColorStop(1, 'rgba(0,0,0,0)'); ctx.fillStyle = g; ctx.fillRect(r.x, r.y, r.w, 40);
    // door gap: on the right wall for the studio, top/bottom edge for the others
    px(r.x, r.y, r.w, 10, 'rgba(0,0,0,0.18)');                                              // shadow under the top wall
    if (r.side) { px(r.x + r.w, r.door.y - 18, 6, 36, '#4a4030'); px(r.x + r.w - 2, r.door.y - 22, 2, 44, '#7a6a50'); }
    else { const dy = r.door.y === r.y + r.h ? r.y + r.h : r.y - 6; px(r.door.x - 18, dy, 36, 6, '#4a4030'); px(r.door.x - 22, dy === r.y - 6 ? r.y : r.y + r.h - 2, 44, 2, '#7a6a50'); }
    ctx.font = FONT(18); const lw = ctx.measureText(r.label).width; px(r.x + 6, r.y + 6, lw + 14, 24, 'rgba(0,0,0,0.5)'); text(r.label, r.x + 13, r.y + 9, 18, '#f1f4fa', 'left', false);
  }

  function drawHouse() {
    px(0, 0, W, H, '#0a0c12');
    // corridors: the hall runs from the studio door to the right wall, the cross corridor between the four rooms
    px(240, CY - 26, W - 240, 52, '#232838'); px(CX - 26, 0, 52, H, '#232838'); px(240, CY - 22, W - 240, 44, '#1b1f2a'); px(CX - 22, 0, 44, H, '#1b1f2a');
    ctx.strokeStyle = 'rgba(255,255,255,0.05)'; for (let gx = 240; gx < W; gx += 24) { ctx.beginPath(); ctx.moveTo(gx, CY - 24); ctx.lineTo(gx, CY + 24); ctx.stroke(); }
    px(CX - 30, CY - 12, 60, 24, 'rgba(0,0,0,0.35)'); text('HALL', CX, CY - 9, 17, 'rgba(255,255,255,0.7)', 'center', false);
    for (const k in ROOMS) drawRoom(ROOMS[k]);
    drawStudio(); drawBedroom(); drawNewsroom(); drawKitchen(); drawTradingroom();
    // window glow in the bedroom and the studio (warm at night, cool by day)
    const night = hourNow() >= 19 || hourNow() < 6;
    for (const [wx, wy] of [[ROOMS.bedroom.x + 75, ROOMS.bedroom.y + 55], [ROOMS.studio.x + 180, ROOMS.studio.y + 420]]) {
      const rg = ctx.createRadialGradient(wx, wy, 10, wx, wy, 120); rg.addColorStop(0, night ? 'rgba(255,225,160,0.10)' : 'rgba(170,200,255,0.12)'); rg.addColorStop(1, 'rgba(0,0,0,0)'); ctx.fillStyle = rg; ctx.fillRect(wx - 120, wy - 120, 240, 240); }
    // vignette
    const vg = ctx.createRadialGradient(W / 2, H / 2, H * 0.45, W / 2, H / 2, W * 0.75); vg.addColorStop(0, 'rgba(0,0,0,0)'); vg.addColorStop(1, 'rgba(0,0,0,0.35)'); ctx.fillStyle = vg; ctx.fillRect(0, 0, W, H);
  }

  function hourNow() { return new Date().getHours() + new Date().getMinutes() / 60; }

  function drawStudio() {
    const r = ROOMS.studio; const so = socialState || {}; const pl = so.platforms || {}, today = so.today || {};
    // desk + wide monitor with the platform board
    px(r.x + 24, r.y + 118, 182, 12, '#4a3a2c'); px(r.x + 32, r.y + 130, 8, 40, '#3a2c20'); px(r.x + 190, r.y + 130, 8, 40, '#3a2c20');
    const mx = r.x + 26, my = r.y + 34; px(mx - 3, my - 3, 184, 82, '#2a3348'); px(mx, my, 178, 76, '#060a12'); px(mx + 83, my + 76, 12, 8, '#2a3348');
    [['square', 'SQ'], ['x', 'X'], ['instagram', 'IG'], ['youtube', 'YT']].forEach(([k, lab], i) => {
      const p = pl[k] || {}; const y = my + 5 + i * 18; const col = p.ok ? '#3ddc84' : p.configured ? '#ff5c6c' : '#4a5260';
      px(mx + 6, y + 5, 7, 7, col); text(lab, mx + 18, y, 15, '#cfe3ff', 'left', false); text(fit(p.ok ? '@' + (p.user || '') : p.configured ? 'key error' : 'no key', 96, 14), mx + 46, y + 1, 14, p.ok ? '#9fb3d9' : '#6a7383', 'left', false);
      text(String(today[k] || 0), mx + 172, y, 15, '#e8e4d8', 'right', false);
    });
    if (social.act === 'type' && !social.walking && Math.floor(social.bob * 6) % 2 === 0) px(mx, my, 178, 76, 'rgba(63,191,138,0.08)');
    // chair
    px(r.x + 124, r.y + 150, 34, 8, '#333a4a'); px(r.x + 138, r.y + 158, 6, 14, '#333a4a');
    // poster
    px(r.x + 132, r.y + 184, 88, 44, '#111'); px(r.x + 135, r.y + 187, 82, 38, '#f0b90b'); text('SURVIVOR', r.x + 176, r.y + 189, 14, '#111', 'center', false); text('BOT', r.x + 176, r.y + 206, 14, '#111', 'center', false);
    // ring light on a stand + phone on a tripod (the stage)
    const rx = r.x + 60, ry = r.y + 250; const on = social.act === 'film' && !social.walking;
    ctx.strokeStyle = on ? '#fff2c8' : '#555'; ctx.lineWidth = 5; ctx.beginPath(); ctx.arc(rx, ry, 22, 0, Math.PI * 2); ctx.stroke();
    if (on) { ctx.fillStyle = 'rgba(255,242,200,0.10)'; ctx.beginPath(); ctx.arc(rx, ry, 70, 0, Math.PI * 2); ctx.fill(); }
    px(rx - 2, ry + 22, 4, 60, '#444'); px(rx - 14, ry + 82, 28, 4, '#444');
    px(r.x + 188, r.y + 246, 4, 60, '#444'); px(r.x + 178, r.y + 306, 24, 4, '#444'); px(r.x + 182, r.y + 226, 16, 26, '#111'); px(r.x + 184, r.y + 229, 12, 20, on ? '#7fd0ff' : '#1a2230');
    if (on) { const rec = Math.floor(social.bob * 2) % 2 === 0; px(r.x + 186, r.y + 231, 3, 3, rec ? '#ff3b3b' : '#5a1a1a'); text('REC', r.x + 176, r.y + 208, 16, rec ? '#ff5c6c' : '#5a2a2a'); }
    // couch under the window
    px(r.x + 40, r.y + 40 + 0, 0, 0, '#000');
    px(r.x + 60, r.y + 456, 130, 40, '#3f6b4f'); px(r.x + 66, r.y + 462, 118, 18, '#5a8f6c'); px(r.x + 54, r.y + 450, 8, 46, '#3f6b4f'); px(r.x + 190, r.y + 450, 8, 46, '#3f6b4f');
    px(r.x + 150, r.y + 400, 60, 40, '#0b1020'); px(r.x + 146, r.y + 396, 68, 4, '#5a4a3a'); px(r.x + 146, r.y + 440, 68, 4, '#5a4a3a'); px(r.x + 146, r.y + 396, 4, 48, '#5a4a3a'); px(r.x + 210, r.y + 396, 4, 48, '#5a4a3a');
    const night = hourNow() >= 19 || hourNow() < 6; if (night) px(r.x + 190, r.y + 408, 10, 10, '#f5f0c8'); else px(r.x + 186, r.y + 406, 14, 14, '#ffd45a');
    // plant
    px(r.x + 30, r.y + 410, 18, 22, '#7a4a30'); px(r.x + 22, r.y + 390, 34, 22, '#2f8a4a');
    // next slot / queue line
    const nxt = (so.schedule || []).find(x => x.status === 'due' || x.status === 'pending');
    text(fit(nxt ? `next ${nxt.time} ${nxt.kind}` : (so.enabled ? 'slots done' : 'offline'), 130, 15), r.x + 10, r.y + r.h - 24, 15, '#9fb3d9');
    if (so.queue) text(`queue ${so.queue}`, r.x + r.w - 10, r.y + r.h - 24, 15, '#9fb3d9', 'right');
  }

  function drawBedroom() {
    const r = ROOMS.bedroom;
    // window
    px(r.x + 40, r.y + 30, 70, 50, '#0b1020'); px(r.x + 36, r.y + 26, 78, 4, '#5a4a3a'); px(r.x + 36, r.y + 80, 78, 4, '#5a4a3a'); px(r.x + 36, r.y + 26, 4, 58, '#5a4a3a'); px(r.x + 110, r.y + 26, 4, 58, '#5a4a3a'); px(r.x + 74, r.y + 26, 3, 58, '#5a4a3a');
    const h = hourNow(); const night = h >= 19 || h < 6;
    if (night) { px(r.x + 85, r.y + 40, 12, 12, '#f5f0c8'); px(r.x + 55, r.y + 45, 2, 2, '#fff'); px(r.x + 65, r.y + 62, 2, 2, '#fff'); px(r.x + 95, r.y + 68, 2, 2, '#fff'); }
    else { px(r.x + 80, r.y + 38, 16, 16, '#ffd45a'); }
    // bed
    const bx = r.x + 250, by = r.y + 90;
    px(bx - 6, by - 6, 132, 72, '#5a3d2b'); px(bx, by, 120, 60, '#c9c3b8'); px(bx + 4, by + 8, 30, 44, '#eee9df'); px(bx + 40, by + 4, 78, 52, '#5d5fb8'); px(bx + 40, by + 4, 78, 6, '#7f81d6');
    // nightstand + lamp
    px(r.x + 150, r.y + 110, 34, 40, '#5a3d2b'); px(r.x + 160, r.y + 92, 14, 18, '#3a2a20'); px(r.x + 154, r.y + 84, 26, 10, trader.act === 'sleep' ? '#4a4a3a' : '#ffe9a0');
    if (trader.act !== 'sleep') { ctx.fillStyle = 'rgba(255,233,160,0.08)'; ctx.beginPath(); ctx.arc(r.x + 167, r.y + 96, 50, 0, Math.PI * 2); ctx.fill(); }
    // rug
    px(r.x + 240, r.y + 165, 140, 30, '#6a3c4a'); px(r.x + 250, r.y + 170, 120, 20, '#8a4c5a');
    // red alert lamp when halted
    if (state && state.risk && state.risk.halted) { const p = (Math.sin(trader.bob * 4) + 1) / 2; px(r.x + 390, r.y + 30, 14, 14, `rgba(255,60,80,${0.4 + p * 0.6})`); text('HALT', r.x + 372, r.y + 46, 16, '#ff5c6c'); }
  }

  function drawNewsroom() {
    const r = ROOMS.newsroom;
    // wall screen with ticker
    px(r.x + 30, r.y + 28, 360, 60, '#0a0f18'); px(r.x + 26, r.y + 24, 368, 68, '#3a4656'); px(r.x + 30, r.y + 28, 360, 60, '#0a1520');
    ctx.save(); ctx.beginPath(); ctx.rect(r.x + 30, r.y + 28, 360, 60); ctx.clip();
    const tick = headlines.length ? headlines.slice(0, 8).join('   •   ') : 'no headlines yet';
    text(tick, r.x + 30 + tickerX, r.y + 32, 20, '#7fd0ff', 'left', false);
    ctx.font = FONT(20); const tw = ctx.measureText(tick).width; if (tickerX < -tw) tickerX = 360;
    if (state && state.news) { const fng = state.news.fng; text(fit(`MOOD ${state.news.label || '-'} ${(state.news.score || 0) >= 0 ? '+' : ''}${(state.news.score || 0).toFixed(2)}   F&G ${fng ? fng.value + ' ' + fng.label : '-'}`, 348, 18), r.x + 36, r.y + 62, 18, '#cfe3ff', 'left', false); }
    ctx.restore();
    // couch
    px(r.x + 300, r.y + 140, 100, 40, '#6b4a3a'); px(r.x + 306, r.y + 146, 88, 18, '#8a6350'); px(r.x + 296, r.y + 134, 8, 46, '#6b4a3a'); px(r.x + 396, r.y + 134, 8, 46, '#6b4a3a');
    // bookshelf
    px(r.x + 40, r.y + 110, 70, 80, '#4a3728'); for (let i = 0; i < 3; i++) { px(r.x + 44, r.y + 116 + i * 24, 62, 4, '#2c2018'); const cols = ['#c94f4f', '#4f8cff', '#3ddc84', '#ffcc4d', '#b48cff']; for (let b = 0; b < 6; b++) px(r.x + 46 + b * 10, r.y + 100 + i * 24 + 20, 8, 16, cols[(b + i) % 5]); }
    // coffee table with papers
    px(r.x + 150, r.y + 150, 70, 30, '#3a2a20'); px(r.x + 158, r.y + 144, 24, 14, '#e8e4d8'); px(r.x + 186, r.y + 146, 24, 14, '#e8e4d8'); px(r.x + 160, r.y + 146, 20, 2, '#888'); px(r.x + 160, r.y + 150, 20, 2, '#888');
    floaters.forEach(f => { ctx.globalAlpha = Math.max(0, 1 - f.t / 6); text(f.text.slice(0, 40), Math.min(f.x, r.x + r.w - 300), f.y, 17, '#bfe0ff'); ctx.globalAlpha = 1; });
  }

  function drawKitchen() {
    const r = ROOMS.kitchen;
    px(r.x + 30, r.y + 40, 60, 100, '#d6dbe0'); px(r.x + 34, r.y + 44, 52, 40, '#c2c8cf'); px(r.x + 34, r.y + 88, 52, 48, '#c2c8cf'); px(r.x + 80, r.y + 60, 4, 12, '#666'); px(r.x + 80, r.y + 100, 4, 12, '#666');
    px(r.x + 110, r.y + 100, 200, 40, '#7a6a55'); px(r.x + 110, r.y + 96, 200, 6, '#a89880'); px(r.x + 130, r.y + 92, 40, 8, '#333'); px(r.x + 136, r.y + 94, 10, 4, '#ff7a3a'); px(r.x + 154, r.y + 94, 10, 4, '#ff7a3a');
    px(r.x + 220, r.y + 84, 30, 14, '#3a3a3a'); px(r.x + 226, r.y + 76, 18, 10, '#999');
    // table + mug
    px(r.x + 300, r.y + 150, 100, 40, '#5a3d2b'); px(r.x + 306, r.y + 146, 88, 8, '#7a5a40');
    px(r.x + 340, r.y + 132, 14, 14, '#4f8cff'); px(r.x + 354, r.y + 136, 4, 6, '#4f8cff');
    chars.forEach(ch => { if (ch.act === 'coffee' && !ch.walking) { for (let i = 0; i < 3; i++) { const t = (ch.bob * 0.8 + i * 0.7) % 2; ctx.globalAlpha = 1 - t / 2; px(r.x + 343 + i * 4 + Math.sin(ch.bob * 3 + i) * 3, r.y + 128 - t * 18, 2, 2, '#fff'); ctx.globalAlpha = 1; } } });
    // plant
    px(r.x + 380, r.y + 40, 20, 24, '#7a4a30'); px(r.x + 372, r.y + 20, 36, 24, '#2f8a4a'); px(r.x + 380, r.y + 12, 20, 12, '#3aa85a');
  }

  function spark(x, y, w, h, closes, up) {
    if (!closes || closes.length < 2) return;
    const mn = Math.min(...closes), mx = Math.max(...closes) || 1; const n = closes.length; const cw = Math.max(2, Math.floor(w / n));
    for (let i = 1; i < n; i++) { const o = closes[i - 1], c = closes[i]; const y1 = y + h - (Math.max(o, c) - mn) / (mx - mn || 1) * h; const y2 = y + h - (Math.min(o, c) - mn) / (mx - mn || 1) * h; px(x + i * cw, y1, cw - 1, Math.max(1, y2 - y1), c >= o ? '#3ddc84' : '#ff5c6c'); }
  }

  function drawTradingroom() {
    const r = ROOMS.tradingroom;
    // desk
    px(r.x + 60, r.y + 110, 300, 14, '#4a3a2c'); px(r.x + 70, r.y + 124, 8, 50, '#3a2c20'); px(r.x + 342, r.y + 124, 8, 50, '#3a2c20');
    const syms = state && state.strategy ? state.strategy.symbols : ['BTCUSDT', 'ETHUSDT', 'SOLUSDT'];
    const busy = ['scan', 'trade', 'earn'].includes(trader.act) && !trader.walking;
    for (let i = 0; i < 3; i++) {
      const mx = r.x + 60 + i * 104, my = r.y + 40; px(mx - 3, my - 3, 104, 66, '#2a3348'); px(mx, my, 98, 60, '#060a12');
      const s = syms[i]; const m = state && state.markets && state.markets[s];
      if (m) { const pr = !m.price ? '' : m.price >= 10000 ? (m.price / 1000).toFixed(1) + 'k' : m.price >= 100 ? m.price.toFixed(0) : m.price >= 1 ? m.price.toFixed(2) : m.price.toFixed(3);
        text(fit(s.replace('USDT', ''), 46, 14), mx + 4, my + 3, 14, '#9fb3d9', 'left', false); text(pr, mx + 94, my + 3, 14, (m.change24h || 0) >= 0 ? '#3ddc84' : '#ff5c6c', 'right', false); spark(mx + 4, my + 20, 90, 36, m.spark, true); }
      if (busy && Math.floor(trader.bob * 6) % 2 === 0) px(mx, my, 98, 60, 'rgba(79,140,255,0.08)');
      px(mx + 44, my + 60, 10, 8, '#2a3348');
    }
    // chair
    px(r.x + 200, r.y + 150, 34, 8, '#333a4a'); px(r.x + 214, r.y + 158, 6, 14, '#333a4a');
    // safe (Earn)
    px(r.x + 372, r.y + 120, 52, 54, '#3a4152'); px(r.x + 378, r.y + 126, 40, 42, '#2b3140'); px(r.x + 392, r.y + 140, 12, 12, '#8a93a8'); px(r.x + 396, r.y + 144, 4, 4, '#3a4152');
    text('EARN', r.x + 398, r.y + 104, 15, '#9fb3d9', 'center');
    if (state && state.equity) text(`${(state.equity.earn_usdt || 0).toFixed(2)}`, r.x + 398, r.y + 176, 18, '#3ddc84', 'center');
    // clock
    px(r.x + 30, r.y + 130, 8, 8, '#3ddc84'); if (state && state.strategy) { const ms = state.strategy.next_bar_close - Date.now(); text(fit('next 4h ' + fmtDur(ms), 150, 16), r.x + 44, r.y + 127, 16, '#9fb3d9'); }
    // plant
    px(r.x + 30, r.y + 170, 18, 22, '#7a4a30'); px(r.x + 22, r.y + 150, 34, 22, '#2f8a4a');
  }

  function fmtDur(ms) { if (!(ms > 0)) return '…'; const s = Math.floor(ms / 1000); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h}h ${m}m` : `${m}m ${s % 60}s`; }

  // ---------------- characters ----------------
  const SIT = ['scan', 'trade', 'charts', 'earn', 'news', 'type', 'read'];
  function drawGuy(ch) {
    const { SKIN, HAIR, TOP, TOP2, PANTS, SHOE } = ch.pal;
    const x = Math.round(ch.x), y = Math.round(ch.y); const mood = ch.mood;
    const act = ch.walking ? 'walk' : ch.act;
    if (act === 'sleep') { drawSleeping(ch); return; }
    if (act === 'nap') { drawNapping(ch); return; }
    ctx.save(); ctx.translate(x, y); ctx.scale(ch.dir < 0 ? -1.25 : 1.25, 1.25);        // 25% larger sprites read better on a stream
    const sit = SIT.includes(act);
    const bounce = act === 'celebrate' ? -Math.abs(Math.sin(ch.bob * 8)) * 10 : 0;
    const legF = act === 'walk' ? Math.floor(ch.frame) % 2 : 0;
    ctx.translate(0, bounce);
    // shadow
    ctx.fillStyle = 'rgba(0,0,0,0.35)'; ctx.beginPath(); ctx.ellipse(0, 2 - bounce, 14, 4, 0, 0, Math.PI * 2); ctx.fill();
    // legs
    if (sit) { px(-8, -14, 7, 10, PANTS); px(1, -14, 7, 10, PANTS); px(-8, -6, 8, 4, SHOE); px(1, -6, 8, 4, SHOE); }
    else { px(-8, -16 + (legF ? 2 : 0), 7, 14 - (legF ? 2 : 0), PANTS); px(1, -16 + (legF ? 0 : 2), 7, 14 - (legF ? 0 : 2), PANTS); px(-9, -4, 8, 4, SHOE); px(1, -4, 8, 4, SHOE); }
    // body (hoodie / tee)
    const by = sit ? -34 : -36; px(-10, by, 20, 20, TOP); px(-10, by, 20, 4, TOP2); px(-2, by + 6, 4, 10, TOP2);
    // arms
    const typing = act === 'type' && Math.floor(ch.bob * 8) % 2 === 0;
    if (act === 'celebrate') { px(-14, by - 10, 4, 14, TOP); px(10, by - 10, 4, 14, TOP); px(-14, by - 13, 4, 4, SKIN); px(10, by - 13, 4, 4, SKIN); }
    else if (sit) { px(-13, by + 6, 4, 8, TOP); px(9, by + 6, 4, 8, TOP); px(-13, by + 13 - (typing ? 2 : 0), 4, 3, SKIN); px(9, by + 13 + (typing ? 2 : 0), 4, 3, SKIN); }
    else if (act === 'film') { px(-13, by + 3, 4, 8, TOP); px(9, by - 4, 4, 10, TOP); px(-13, by + 10, 4, 3, SKIN); px(9, by - 7, 4, 3, SKIN); }
    else { px(-13, by + 3, 4, 14, TOP); px(9, by + 3, 4, 14, TOP); px(-13, by + 16, 4, 3, SKIN); px(9, by + 16, 4, 3, SKIN); }
    // head
    const hy = by - 18; px(-8, hy, 16, 16, SKIN); px(-9, hy - 3, 18, 6, HAIR); px(-9, hy + 3, 3, 6, HAIR); px(7, hy + 3, 2, 5, HAIR);
    // eyes / mouth by mood
    const eyeY = hy + 7; px(2, eyeY, 2, 2, '#111'); px(-4, eyeY, 2, 2, '#111');
    if (ch.glasses) { px(-6, eyeY - 1, 6, 4, 'rgba(120,200,255,0.35)'); px(0, eyeY - 1, 6, 4, 'rgba(120,200,255,0.35)'); px(-6, eyeY - 1, 12, 1, '#222'); }
    if (mood === 'worried') { px(-4, hy + 12, 8, 1, '#7a3030'); px(-5, eyeY - 2, 3, 1, '#111'); px(2, eyeY - 2, 3, 1, '#111'); }
    else if (mood === 'sad') { px(-3, hy + 13, 6, 1, '#7a3030'); px(-4, hy + 12, 1, 1, '#7a3030'); px(3, hy + 12, 1, 1, '#7a3030'); }
    else if (mood === 'happy' || act === 'celebrate') { px(-3, hy + 12, 6, 2, '#7a3030'); px(-4, hy + 11, 1, 1, '#7a3030'); px(3, hy + 11, 1, 1, '#7a3030'); }
    else px(-2, hy + 12, 4, 1, '#7a3030');
    // props
    if (act === 'news') { px(6, by + 2, 16, 12, '#efe9dc'); px(8, by + 4, 12, 1, '#777'); px(8, by + 7, 12, 1, '#777'); px(8, by + 10, 8, 1, '#777'); }
    if (act === 'read') { px(8, by + 4, 8, 12, '#111'); px(9, by + 5, 6, 9, '#7fd0ff'); }
    if (act === 'film') { px(11, by - 12, 6, 10, '#111'); px(12, by - 11, 4, 7, '#7fd0ff'); }
    if (act === 'coffee') { px(8, by + 6, 8, 8, '#e8e4d8'); px(16, by + 8, 3, 4, '#e8e4d8'); }
    if (act === 'trade') { px(-4, hy - 18, 8, 12, '#ffcc4d'); px(-4, hy - 4, 8, 3, '#ffcc4d'); }
    ctx.restore();
  }
  function drawSleeping(ch) {
    const { SKIN, HAIR, TOP } = ch.pal;
    const r = ROOMS.bedroom; const bx = r.x + 250, by = r.y + 90;
    // head on pillow, body under blanket
    px(bx + 12, by + 22, 16, 16, SKIN); px(bx + 8, by + 20, 6, 18, HAIR); px(bx + 12, by + 19, 16, 4, HAIR);
    px(bx + 20, by + 28, 2, 2, '#111'); px(bx + 20, by + 34, 3, 1, '#7a3030');
    px(bx + 40, by + 4, 78, 52, '#5d5fb8'); px(bx + 40, by + 4, 78, 6, '#7f81d6'); px(bx + 34, by + 26, 8, 6, TOP);
    for (let i = 0; i < 3; i++) { const t = (ch.bob * 0.6 + i * 0.66) % 2; ctx.globalAlpha = 1 - t / 2; text('z', bx + 34 + i * 10 + t * 8, by - 6 - t * 22 - i * 6, 18 + i * 4, '#cfd8ff'); ctx.globalAlpha = 1; }
  }
  function drawNapping(ch) {
    // lying on the studio couch, phone on the chest
    const { SKIN, HAIR, TOP, PANTS, SHOE } = ch.pal;
    const r = ROOMS.studio; const cx = r.x + 66, cy = r.y + 452;
    px(cx + 4, cy - 2, 16, 16, SKIN); px(cx, cy - 4, 6, 18, HAIR); px(cx + 4, cy - 5, 16, 4, HAIR); px(cx + 12, cy + 4, 2, 2, '#111'); px(cx + 12, cy + 10, 3, 1, '#7a3030');
    px(cx + 22, cy, 44, 14, TOP); px(cx + 66, cy + 2, 40, 10, PANTS); px(cx + 106, cy + 1, 6, 12, SHOE); px(cx + 40, cy - 3, 12, 6, '#111');
    for (let i = 0; i < 3; i++) { const t = (ch.bob * 0.6 + i * 0.66) % 2; ctx.globalAlpha = 1 - t / 2; text('z', cx + 20 + i * 10 + t * 8, cy - 16 - t * 22 - i * 6, 18 + i * 4, '#cfe8d8'); ctx.globalAlpha = 1; }
  }

  function drawBubble(ch) {
    if (!ch.bubble || ch.walking) return;
    const msg = String(ch.bubble).trim(); const n = msg.length;
    const size = n > 150 ? 16 : n > 90 ? 18 : 20;                                  // long messages shrink instead of overflowing
    const maxW = 300, pad = 12, lh = Math.round(size * 1.28), chipH = 18;
    const lines = wrap(msg, maxW, size, 5);
    ctx.font = FONT(size); const tw = Math.max(...lines.map(l => ctx.measureText(l).width));
    const w = Math.max(120, Math.ceil(tw) + pad * 2), h = chipH + 6 + lines.length * lh + pad;
    const lying = ch.act === 'sleep' || ch.act === 'nap';
    const ax = ch.act === 'sleep' ? ROOMS.bedroom.x + 310 : ch.act === 'nap' ? ROOMS.studio.x + 110 : ch.x;        // anchor x (the tail points here)
    const ay = ch.act === 'sleep' ? ROOMS.bedroom.y + 108 : ch.act === 'nap' ? ROOMS.studio.y + 448 : ch.y - 76;   // anchor y (top of the head)
    let bx = ax - w / 2, by = ay - h - 10;
    bx = Math.max(8, Math.min(W - w - 8, bx));
    if (by < 8) { by = 8; }
    const col = ch.name === 'social' ? '#3fbf8a' : '#4f8cff';
    ctx.save();
    ctx.shadowColor = 'rgba(0,0,0,0.45)'; ctx.shadowBlur = 12; ctx.shadowOffsetY = 4;
    roundRect(bx, by, w, h, 10, '#f7f5ee');
    ctx.restore();
    roundRect(bx, by, w, h, 10, null, col);
    if (!lying) { const tx = Math.max(bx + 16, Math.min(bx + w - 16, ax)); ctx.fillStyle = '#f7f5ee'; ctx.beginPath(); ctx.moveTo(tx - 8, by + h - 1); ctx.lineTo(tx + 8, by + h - 1); ctx.lineTo(tx, by + h + 9); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(tx - 8, by + h); ctx.lineTo(tx, by + h + 9); ctx.lineTo(tx + 8, by + h); ctx.stroke(); }
    const tag = ch.name === 'social' ? 'SOCIAL' : 'TRADER';
    ctx.font = FONT(11); const cw = ctx.measureText(tag).width + 14;
    roundRect(bx + pad - 2, by + 6, cw, chipH - 2, 8, col); text(tag, bx + pad + 5, by + 8, 11, '#fff', 'left', false);
    lines.forEach((l, i) => text(l, bx + pad, by + chipH + 6 + i * lh, size, '#1a1a1a', 'left', false));
  }

  function drawConfetti() { confetti.forEach(c => px(c.x, c.y, 4, 4, c.c)); }

  function frame(t) {
    const dt = Math.min(0.1, (t - lastT) / 1000 || 0); lastT = t;
    step(dt);
    drawHouse();
    chars.slice().sort((a, b) => a.y - b.y).forEach(ch => drawGuy(ch));          // painter's order: lower on screen = in front
    chars.forEach(ch => drawBubble(ch)); drawConfetti();
    if (!state) text('connecting to the survivor…', W / 2, H / 2 - 10, 30, '#9fb3d9', 'center');
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
