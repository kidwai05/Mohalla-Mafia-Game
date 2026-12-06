(function () {
  'use strict';
  /* The game now runs on the server (Python Director). What is left of the old
     engine are a few constants and tiny pure helpers. */
  var M = { RN: ['Villager', 'Mafia', 'Doctor', 'Detective'] };
  var API = window.MafiaAPI;
  function aliveIds(g) { return g.players.filter(function (p) { return p.alive; }).map(function (p) { return p.id; }); }
  function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }
  function heatOf(g, j) {
    var seen = {};
    g.log.forEach(function (e) { if (e.kind === 'accuse' && e.target === j && e.day === g.day && g.players[e.actor].alive) seen[e.actor] = 1; });
    return Object.keys(seen).length;
  }
  var NS = 'http://www.w3.org/2000/svg';
  var RAD = 34;
  var S = { run: 0, speedF: 1, paused: false, skipUntil: 0, human: true, reveal: false, name: 'Ali', g: null, pg: null, preview: true, adv: false, speaker: null, target: null, marks: {}, pending: null, vp: null, phase: 'pre', gid: null, mode: 'mixed', minds: {}, settled: false, worlds: 1512, reveal_list: null, lastKill: null, myProtect: null, cast: null, pickStep: 'cast', brains: null, mindOpen: false, mindStamp: '', bubbleFor: null, unread: 0, logOpen: false, pickSet: null, pickCb: null, picked: null, typeT: 0, annT: 0, opener: null };
  /* random anonymous id kept in this browser; only sent when the player ticks "Share my game" */
  function playerId() {
    try {
      var k = 'mm_player', v = localStorage.getItem(k);
      if (!v) { v = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now(); localStorage.setItem(k, v); }
      return v;
    } catch (e) { return null; }
  }
  window.__mafia = S;
  function Cancel() { this.cancel = true; }
  var $ = function (s) { return document.querySelector(s); };
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  function h(tag, cls, content) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (content != null) {
      if (content instanceof Node) e.appendChild(content);
      else if (Array.isArray(content)) content.forEach(function (c) { if (c) e.append(c); });
      else e.textContent = content;
    }
    return e;
  }
  function btn(label, cls, fn) { var b = h('button', cls || 'btn', label); b.type = 'button'; if (fn) b.addEventListener('click', fn); return b; }
  var logEl = $('#log'), seatsEl = $('#seats'), hubEl = $('#hub'), actionsEl = $('#actions'), mindEl = $('#mind'), overEl = $('#over'), layer = $('#arrow-layer');
  var stageEl = $('#stage'), bubbleEl = $('#bubble'), announceEl = $('#announce'), miniEl = $('#mini'), drawerEl = $('#drawer'), scrimEl = $('#scrim'), ROOT = document.documentElement;
  var CH = window.MafiaChars, SC = window.MafiaScene, AU = window.MafiaAudio;
  var seatEls = [], POS = [], miniEls = [];
  var ROLE_BLURB = { 0: 'Find the Mafia. Your vote is your weapon.', 1: 'Stay hidden. Reach parity with the town.', 2: 'Protect one player each night.', 3: 'Investigate one player each night.' };

  /* ---------- helpers ---------- */
  var nmOf = function (i) { return S.g.players[i].name; };
  var godView = function () { var g = S.g; return !!g && !S.preview && (g.over || !S.human || !g.players[0].alive); };
  var humanAlive = function () { var g = S.g; return !!g && S.human && g.players[0].alive; };
  function roleVisible(i) {
    var g = S.g; if (!g || S.preview) return false;
    var p = g.players[i];
    if (godView()) return true;
    if (S.human && i === 0) return true;
    if (S.human && g.players[0].role === 1 && p.role === 1) return true;
    return p.revealed != null;
  }
  /* Roles on the plates. Watching the AIs no longer shows everything: a role appears only once the
     game itself reveals it (a death with reveal-roles on, or the end of the game). */
  function showRole(i) {
    var g = S.g; if (!g || S.preview) return false;
    if (!S.human) return !!g.over || g.players[i].revealed != null;
    return roleVisible(i);
  }
  function brainOf(i) {          // the brain really assigned to this character (spectator setup, or the final reveal)
    var g = S.g; if (!g || S.preview) return null;
    if (S.brains && S.brains[i]) return { name: S.brains[i].archetype, tip: S.brains[i].technique };
    if (g.over && S.reveal_list) { var x = S.reveal_list.filter(function (r) { return r.seat === i; })[0]; if (x && x.archetype && x.archetype !== 'You') return { name: x.archetype, tip: x.technique }; }
    return null;
  }
  /* "Suspicion": how suspicious the table finds this character = the average chance the other living AIs
     (the ones that keep beliefs) give it of being Mafia, from the server's own numbers. Null until they exist. */
  function suspicion(i) {
    var g = S.g, vals = [];
    Object.keys(S.minds).forEach(function (k) {
      var v = +k, m = S.minds[k];
      if (v === i || !g.players[v] || !g.players[v].alive || !m || !m.available || !m.players || !m.players[i]) return;
      vals.push(m.players[i].m);
    });
    return vals.length ? vals.reduce(function (a, b) { return a + b; }, 0) / vals.length : null;
  }
  var COUNT_WORD = { 6: 'Six', 7: 'Seven', 8: 'Eight', 9: 'Nine' };
  function live(g) { if (g !== S.g) throw new Cancel(); }
  function wait(ms) {
    var run = S.run;
    return new Promise(function (res, rej) {
      var t = 0;
      (function tick() {
        if (run !== S.run) return rej(new Cancel());
        if (S.skipUntil > Date.now()) { S.skipUntil = 0; return res(); }
        if (!S.paused) t += 50;
        if (t >= ms * S.speedF) return res();
        setTimeout(tick, 50);
      })();
    });
  }
  function ask(build) {
    return new Promise(function (resolve, reject) {
      S.pending = { reject: reject };
      var nodes = build(function (v) { S.pending = null; resolve(v); });
      setPanel([].concat(nodes));
      requestAnimationFrame(function () { var r = actionsEl.getBoundingClientRect(); if (r.top < 0 || r.bottom > window.innerHeight) actionsEl.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'nearest' }); });
    });
  }

  /* ---------- the row of neighbours ---------- */
  function buildSeats(players) {
    seatsEl.innerHTML = ''; seatEls = []; POS = []; miniEls = []; miniEl.innerHTML = '';
    players.forEach(function (p, i) {
      var ch = CH.get(i);
      var ang = (90 + i * 360 / players.length) * Math.PI / 180;
      POS[i] = { x: 50 + RAD * Math.cos(ang), y: 50 + RAD * Math.sin(ang) };
      var d = h('div', 'seat'); d.setAttribute('role', 'listitem');
      d.style.setProperty('--c', ch.color);
      d.style.setProperty('--idur', (11 + (i * 7) % 5) + 's');
      d.style.setProperty('--idel', '-' + ((i * 2.3) % 9).toFixed(1) + 's');
      d.style.setProperty('--bdur', (4.6 + ((i * 3) % 4) * .6).toFixed(1) + 's');
      d.style.setProperty('--bdel', '-' + ((i * 1.7) % 5).toFixed(1) + 's');
      d.innerHTML = '<div class="spr-wrap"><div class="bob"><img class="spr" draggable="false" alt=""></div><i class="mk" hidden></i><i class="bang" aria-hidden="true">!</i><i class="sweat"></i><span class="spirit"></span><b class="stamp">OUT</b></div><div class="plate"><div class="nm"></div><div class="sub"></div><div class="brn" hidden><b>Brain:</b><span></span></div><div class="susp" hidden><b>Suspicion:</b><span class="sv"></span><span class="sb"><i></i></span></div></div>';
      var im = d.querySelector('.spr'); im.src = ch.src; im.alt = p.name + ' the ' + ch.label.toLowerCase();
      d.querySelector('.spirit').innerHTML = SC.ghost();
      d.querySelector('.nm').textContent = p.name;
      var bb = h('button', 'pxbtn brain'); bb.type = 'button'; bb.hidden = true;
      bb.innerHTML = SC.brain() + '<span></span>';
      bb.addEventListener('click', function () { openMind(i, bb); });
      d.appendChild(bb);
      d.insertAdjacentHTML('beforeend', SC.tableItem(i));
      d.querySelector('.spr-wrap').addEventListener('click', function () { if (S.pickSet && S.pickSet[i] && S.pickCb) S.pickCb(i); });
      seatsEl.appendChild(d); seatEls.push(d);
      var m = document.createElement('i'); m.style.left = POS[i].x + '%'; m.style.top = POS[i].y + '%'; m.style.setProperty('--c', ch.color); m.title = p.name;
      miniEl.appendChild(m); miniEls.push(m);
    });
  }
  /* what the brain button under seat i should say, or null to hide it */
  function brainLabel(i) {
    var g = S.g; if (!g || S.preview) return null;
    if (S.human && i === 0) return humanAlive() ? 'Your<br>advisor' : null;
    if (!godView()) return null;
    return (g.players[i].alive || g.over) ? 'Look in<br>their brain' : null;
  }
  function refreshSeats() {
    var g = S.g || S.pg; if (!g) return;
    var inGame = !!S.g && !S.preview;
    g.players.forEach(function (p, i) {
      var d = seatEls[i]; if (!d) return;
      var dead = inGame && !p.alive;
      d.classList.toggle('dead', !!dead);
      d.classList.toggle('speaking', S.speaker === i);
      d.classList.toggle('target', S.target === i && S.speaker !== i);
      d.classList.toggle('me', !!(S.human && i === 0 && inGame));
      var lean = inGame && S.speaker != null && S.speaker !== i && !dead;
      d.classList.toggle('lean-r', !!lean && i < S.speaker);
      d.classList.toggle('lean-l', !!lean && i > S.speaker);
      var pk = !!(S.pickSet && S.pickSet[i]);
      d.classList.toggle('pickable', pk); d.classList.toggle('picked', pk && S.picked === i);
      var sub = d.querySelector('.sub'), parts = [];
      if (S.human && i === 0 && inGame) parts.push('you');
      if (showRole(i)) { parts.push(M.RN[p.role]); sub.className = 'sub r' + p.role; }
      else { if (dead) parts.push('out'); sub.className = 'sub'; }
      sub.textContent = parts.join(' · ');
      var bt = brainOf(i), brn = d.querySelector('.brn');
      brn.hidden = !bt;
      if (bt) { brn.lastChild.textContent = bt.name; brn.title = 'Brain: ' + bt.name + (bt.tip ? ' (' + bt.tip + ')' : ''); }
      var su = d.querySelector('.susp'), watching = inGame && !S.human;
      su.hidden = !watching;
      if (watching) {
        var sv = dead ? null : suspicion(i);
        su.classList.toggle('hi', sv != null && sv >= .5);
        su.querySelector('.sv').textContent = sv == null ? '—' : Math.round(sv * 100) + '%';
        su.querySelector('.sb i').style.width = sv == null ? '0%' : Math.round(sv * 100) + '%';
        su.title = 'How suspicious the table finds ' + p.name + ': the average chance the other AIs give them of being Mafia';
      }
      var mk = d.querySelector('.mk'), v = S.marks[i], voting = !!(S.g && S.g.phase === 'vote');
      mk.hidden = !v; mk.textContent = v ? (voting ? '✓' : '?') + v : '';
      d.classList.toggle('hot', !!v && !voting && !dead);
      d.classList.toggle('voting', !!v && voting);
      var bl = brainLabel(i), bb = d.querySelector('.brain');
      bb.hidden = bl == null;
      if (bl != null) { bb.querySelector('span').innerHTML = bl; bb.setAttribute('aria-label', (S.human && i === 0 ? 'Open your advisor' : 'Look in ' + p.name + '’s brain')); }
      var m = miniEls[i];
      if (m) { m.classList.toggle('dead', !!dead); m.classList.toggle('speaking', S.speaker === i); m.classList.toggle('target', S.target === i && S.speaker !== i); m.classList.toggle('me', !!(S.human && i === 0 && inGame)); m.title = p.name + (dead ? ' (out)' : ''); }
    });
    if (S.speaker == null || S.bubbleFor !== S.speaker) hideBubble();
    if (S.speaker != null && inGame) centerOn(S.speaker);
  }
  function centerOn(i) {
    var sc = $('#scroller'); if (!sc || !seatEls[i] || sc.scrollWidth <= sc.clientWidth + 2) return;
    var r = seatEls[i].getBoundingClientRect(), s0 = sc.getBoundingClientRect();
    sc.scrollBy({ left: (r.left + r.width / 2) - (s0.left + s0.width / 2), behavior: reduced ? 'auto' : 'smooth' });
  }
  /* characters can be clicked while the player is choosing one */
  function setPickable(options, cb) {
    S.pickSet = null; S.pickCb = cb || null; S.picked = null;
    if (options) { S.pickSet = {}; options.forEach(function (j) { S.pickSet[j] = 1; }); }
    refreshSeats();
  }
  function clearPick() { if (S.pickSet || S.pickCb) setPickable(null); }

  /* ---------- accusation arrows: little dashed arcs over the row ---------- */
  function arrow(from, to, kind) {
    if (from === to || !seatEls[from] || !seatEls[to]) return;
    var sr = stageEl.getBoundingClientRect();
    function head(i) { var r = seatEls[i].querySelector('.spr-wrap').getBoundingClientRect(); return { x: r.left + r.width / 2 - sr.left, y: r.top - sr.top + r.height * .06 }; }
    var a = head(from), b = head(to), dist = Math.abs(b.x - a.x), lift = Math.min(160, 40 + dist * .24), top = Math.min(a.y, b.y) - lift;
    var ln = document.createElementNS(NS, 'path');
    ln.setAttribute('d', 'M' + a.x.toFixed(1) + ' ' + (a.y - 4).toFixed(1) + ' Q' + ((a.x + b.x) / 2).toFixed(1) + ' ' + top.toFixed(1) + ' ' + b.x.toFixed(1) + ' ' + (b.y - 12).toFixed(1));
    ln.setAttribute('class', 'arr ' + kind); ln.setAttribute('marker-end', 'url(#ma-' + kind + ')');
    layer.appendChild(ln);
    setTimeout(function () { if (ln.parentNode) ln.parentNode.removeChild(ln); }, 3100);
  }

  /* ---------- speech bubbles ---------- */
  function placeBubble(i) {
    var d = seatEls[i]; if (!d) return;
    var sr = stageEl.getBoundingClientRect(), r = d.querySelector('.spr-wrap').getBoundingClientRect();
    var bw = bubbleEl.offsetWidth, cx = r.left + r.width / 2 - sr.left;
    var left = Math.max(12, Math.min(cx - bw / 2, sr.width - bw - 12));
    bubbleEl.style.left = left + 'px'; bubbleEl.style.bottom = (sr.bottom - r.top + 14) + 'px';
    bubbleEl.style.setProperty('--tx', Math.max(20, Math.min(bw - 20, cx - left)) + 'px');
  }
  function typeText(el, text) {
    clearInterval(S.typeT);
    var seen = document.createElement('span'), rest = document.createElement('span'), per = 9 * S.speedF, n = 0;
    el.textContent = ''; el.append(seen, rest);
    if (reduced || per < 2.5 || text.length < 2) { seen.textContent = text; return; }
    rest.style.visibility = 'hidden'; rest.textContent = text;             // the unseen part keeps the bubble from resizing
    S.typeT = setInterval(function () { n++; seen.textContent = text.slice(0, n); rest.textContent = text.slice(n); if (n >= text.length) clearInterval(S.typeT); }, per);
  }
  function showBubble(i, act, cls, text, why) {
    if (!seatEls[i]) return;
    bubbleEl.className = 'bubble ' + (cls || '');
    var ab = $('#b-act'), mine = S.human && i === 0;
    ab.hidden = mine; ab.textContent = mine ? '' : nmOf(i) + (act ? ' · ' + act : '');
    $('#b-why').textContent = why ? 'Because ' + why.replace(/^./, function (c) { return c.toLowerCase(); }) : '';
    bubbleEl.hidden = false; bubbleEl.style.animation = 'none'; void bubbleEl.offsetWidth; bubbleEl.style.animation = '';
    typeText($('#b-text'), text || act || '');
    S.bubbleFor = i; placeBubble(i);
  }
  function hideBubble() { clearInterval(S.typeT); if (!bubbleEl.hidden) bubbleEl.hidden = true; S.bubbleFor = null; }
  function announce(title, body, cls, sticky) {
    clearTimeout(S.annT);
    announceEl.className = 'announce ' + (cls || ''); announceEl.innerHTML = '';
    announceEl.appendChild(h('h4', null, title)); if (body) announceEl.appendChild(h('p', null, body));
    announceEl.hidden = false;
    AU.emit(cls === 'death' ? 'death' : 'save', { title: title });
    S.annT = setTimeout(function () { announceEl.hidden = true; }, sticky ? 7000 : Math.max(900, 2700 * S.speedF));
  }
  var SVG_MOON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>';
  var SVG_SUN = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><g stroke-width="2" stroke-linecap="round"><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/></g></svg>';
  function setHub(kicker, title, quote) {
    var night = S.phase === 'night';
    hubEl.innerHTML = '<div class="k">' + (S.phase === 'pre' ? '' : (night ? SVG_MOON : SVG_SUN)) + '<span>' + esc(kicker) + '</span></div><div class="t">' + esc(title) + '</div>' + (quote ? '<p class="q">' + esc(quote) + '</p>' : '');
  }
  function setPhase(kind, label, chip) {
    var wasNight = ROOT.getAttribute('data-phase') === 'night';
    S.phase = kind;
    var nowNight = (kind === 'night' || kind === 'pre');
    ROOT.setAttribute('data-phase', nowNight ? 'night' : 'day');
    var title = chip || label, sub = '', m;
    if (kind === 'night' && /^Night/.test(title)) { title = title.toUpperCase(); sub = 'The city sleeps…'; }
    else if ((m = /^Dawn · Day (\d+)/.exec(title))) { title = 'DAY ' + m[1]; sub = 'Dawn'; }
    else if ((m = /^Day (\d+) · Talk/.exec(title))) { title = 'DAY ' + m[1]; sub = 'Discussion'; }
    else if ((m = /^Vote · Day (\d+)/.exec(title))) { title = 'DAY ' + m[1]; sub = 'The vote'; }
    else if (title === 'Dealing') sub = 'Shuffling the street';
    else if (title === 'Game over') sub = 'Chai’s gone cold';
    else if (title === 'Pre-game') sub = 'Pull up a stool';
    $('#phase-chip').textContent = title; $('#ph-sub').textContent = sub;
    $('#ph-ico').innerHTML = nowNight ? SC.moon() : SC.sun();
    if (wasNight !== nowNight && S.g && !S.preview && (/^NIGHT/.test(title) || sub === 'Dawn')) SC.wipe(nowNight, title + '\n' + sub.toUpperCase(), S.speedF);
  }
  function recomputeHeat() {
    var g = S.g; S.marks = {};
    g.players.forEach(function (p, j) { if (p.alive) { var c = heatOf(g, j); if (c > 0) S.marks[j] = c; } });
  }

  /* ---------- log ---------- */
  function bottom() { requestAnimationFrame(function () { logEl.scrollTo({ top: logEl.scrollHeight, behavior: reduced ? 'auto' : 'smooth' }); }); }
  function logAdd(node) { var em = logEl.querySelector('.empty'); if (em) em.remove(); logEl.appendChild(node); bottom(); if (!S.logOpen) { S.unread++; $('#log-dot').hidden = false; } }
  function sysLine(text, big) { var d = h('div', 'sys' + (big ? ' big' : ''), text); logAdd(d); }
  function eventCard(title, body, cls, o) { var d = h('div', 'event ' + (cls || '')); d.appendChild(h('h4', null, title)); if (body) d.appendChild(h('p', null, body)); logAdd(d); if (!(o && o.quiet)) announce(title, body, cls, o && o.sticky); return d; }
  function msgNode(i, opts) {
    var d = h('article', 'msg' + (opts.secret ? ' secret' + (opts.priv ? ' priv' : '') : ''));
    d.style.setProperty('--c', CH.get(i).color);
    var av = h('div', 'av'); var avi = document.createElement('img'); avi.src = CH.get(i).src; avi.alt = ''; av.appendChild(avi);
    var bd = h('div', 'bd');
    var hd = h('div', 'hd');
    if (opts.secret) hd.appendChild(h('span', 'lock', opts.secret));
    var who = nmOf(i) + (S.human && i === 0 ? ' (you)' : '');
    hd.appendChild(h('span', 'who', who));
    if (opts.act) hd.appendChild(h('span', 'act ' + (opts.cls || ''), opts.act));
    bd.appendChild(hd);
    if (opts.text) bd.appendChild(h('p', 'said', '“' + opts.text + '”'));
    if (opts.why) { var w = h('p', 'why'); w.appendChild(h('b', null, opts.label || 'Because')); w.append(opts.why); bd.appendChild(w); }
    d.appendChild(av); d.appendChild(bd);
    return d;
  }
  function msDelay(text, why) { return 450 + ((text || '').length + (why || '').length) * 11; }

  /* ---------- speech display ---------- */
  async function show(g, i, sp) {
    live(g);
    S.speaker = i;
    var to = sp.to != null && sp.to >= 0 ? sp.to : null;
    S.target = to;
    var act, cls = '', ak = null, nm = function (j) { return nmOf(j); };
    switch (sp.type) {
      case 'accuse': act = 'accuses ' + nm(to); cls = 'accuse'; ak = 'accuse'; break;
      case 'defend': act = to === i ? 'defends themselves' : 'defends ' + nm(to); cls = 'defend'; ak = 'defend'; break;
      case 'claim': act = 'claims Detective · ' + nm(to) + ' is ' + (sp.verdict === 'mafia' ? 'Mafia' : 'innocent'); cls = 'claim'; ak = 'claim'; break;
      case 'reply': act = 'answers ' + nm(to); break;
      case 'vote': act = 'votes to eliminate ' + nm(to); cls = 'vote'; ak = 'vote'; break;
      case 'abstain': act = 'abstains'; break;
      case 'stand': act = 'holds position'; break;
      default: act = 'passes';
    }
    if (ak && to != null && to !== i) arrow(i, to, ak);
    if (sp.type === 'vote') { S.marks[to] = (S.marks[to] || 0) + 1; } else if (g.phase !== 'vote') recomputeHeat();
    logAdd(msgNode(i, { act: act, cls: cls, text: sp.text, why: sp.why }));
    setHub(nmOf(i), sp.type === 'vote' ? 'Votes ' + nm(to) : act.replace(/^./, function (c) { return c.toUpperCase(); }).split(' ·')[0], sp.text);
    refreshSeats(); renderMind();
    showBubble(i, act, cls, sp.text, sp.why);
    AU.emit(sp.type === 'vote' ? 'vote' : sp.type === 'accuse' ? 'accuse' : 'speak', { seat: i, type: sp.type });
    await wait(msDelay(sp.text, sp.why));
  }
  async function showReply(g, i, rp) {
    await show(g, i, { type: 'reply', to: rp.to, text: rp.text, why: rp.why });
    if (rp.counter) {
      await show(g, i, { type: 'accuse', to: rp.counter.to, text: pick(['And since we are naming names, let us talk about ' + nmOf(rp.counter.to) + '.', 'If anyone is suspicious here, it is ' + nmOf(rp.counter.to) + '.']), why: rp.counter.why });
    }
  }

  /* ---------- human panels ---------- */
  function setPanel(nodes) {
    var strip = roleStrip(), body = h('div', 'prompt');
    nodes.filter(Boolean).forEach(function (n) { body.appendChild(n); });
    actionsEl.replaceChildren.apply(actionsEl, [strip, body].filter(Boolean));
  }
  function roleStrip() {
    var g = S.g; if (!g || S.preview) return null;
    var d = h('div', 'strip');
    if (!S.human) { d.appendChild(h('div', 'rn', 'Spectating')); d.appendChild(h('p', null, 'Roles stay hidden until the game reveals them.')); return d; }
    var me = g.players[0], r = me.role;
    d.appendChild(h('div', 'rn r' + r, M.RN[r] + (me.alive ? '' : ' · out of the game')));
    d.appendChild(h('p', null, me.alive ? ROLE_BLURB[r] : 'You can see every role now. Watch how the rest play out.'));
    if (r === 1) { var pr = g.players.find(function (p) { return p.role === 1 && p.id !== 0; }); if (pr) d.appendChild(h('p', null, 'Your partner is ' + pr.name + (pr.alive ? '.' : ' (out).'))); }
    if (r === 3 && g.invest[0] && g.invest[0].length) {
      var ul = h('ul');
      g.invest[0].forEach(function (x) { var li = h('li'); li.append('Night ' + x.night + ' · ' + nmOf(x.target) + ': '); li.appendChild(h('b', null, x.mafia ? 'MAFIA' : 'not Mafia')); ul.appendChild(li); });
      d.appendChild(ul);
    }
    return d;
  }
  function idleNote(text, sub) { setPanel([h('div', 'q', text), sub ? h('p', 'sub-q', sub) : null]); }
  function chipFor(g, j, pct) {
    var b = h('button', 'chip'); b.type = 'button'; b.setAttribute('aria-pressed', 'false');
    b.style.setProperty('--c', CH.get(j).color);
    b.innerHTML = '<img class="dot" alt=""><span class="cn"></span>' + (pct != null ? '<span class="pc"></span>' : '');
    b.querySelector('.dot').src = CH.get(j).src;
    b.querySelector('.cn').textContent = g.players[j].name;
    if (pct != null) b.querySelector('.pc').textContent = Math.round(pct * 100) + '%';
    return b;
  }
  /* ---------- reasons the human can attach (fetched from the server) ---------- */
  async function fetchReasons(to, kind) {
    var base = [];
    try { base = (await API.reasons(S.gid, to, kind === 'defend' ? 'defend' : 'accuse')).reasons || []; } catch (e) { base = []; }
    var extra = kind === 'defend'
      ? (to === 0 ? ['I am Town, and I would not waste my vote on a lie.', 'Look at how I voted and who I named. That is my case.'] : ['Nothing they have said or done adds up to Mafia.'])
      : ['They have said very little that can be checked.', 'Their votes and accusations do not add up.', 'It is a hunch, but I trust it.'];
    var seen = {}, out = [];
    base.concat(extra).forEach(function (t) { if (!seen[t]) { seen[t] = 1; out.push(t); } });
    return out.slice(0, 5);
  }
  function mindProbs(viewer) {
    var m = S.minds[viewer];
    if (!m || !m.available) return null;
    var out = {};
    Object.keys(m.players).forEach(function (k) { out[k] = m.players[k].m; });
    return out;
  }
  /* pick a player (and optionally a reason). resolves {to, why}, null when Back is pressed, or an extra's value */
  function pickPlayer(o) {
    var g = S.g;
    return ask(function (resolve0) {
      var resolve = function (v) { clearPick(); resolve0(v); };
      var sel = null, why = '', tok = 0;
      var B = S.adv ? mindProbs(0) : null;
      var grid = h('div', 'grid'), chips = {};
      o.options.forEach(function (j) {
        var c = chipFor(g, j, B && j !== 0 && B[j] != null ? B[j] : null);
        c.addEventListener('click', function () {
          sel = j; S.picked = j; refreshSeats();
          Object.keys(chips).forEach(function (k) { chips[k].setAttribute('aria-pressed', String(+k === j)); });
          if (o.reasons) buildReasons();
          ok.disabled = false;
        });
        chips[j] = c; grid.appendChild(c);
      });
      var reasonBox = h('div', 'reasons');
      function buildReasons() {
        var mine = ++tok;
        reasonBox.innerHTML = '';
        reasonBox.appendChild(h('div', 'cap', 'Say why'));
        fetchReasons(sel, o.kind).then(function (list) {
          if (mine !== tok) return;
          why = list[0] || '';
          list.forEach(function (t, k) {
            var l = h('label', 'reason'), inp = document.createElement('input');
            inp.type = 'radio'; inp.name = 'why'; inp.checked = k === 0;
            inp.addEventListener('change', function () { why = t; });
            l.appendChild(inp); l.appendChild(h('span', null, t)); reasonBox.appendChild(l);
          });
        });
      }
      var ok = btn(o.confirm || 'Confirm', 'btn primary', function () { resolve({ to: sel, why: why }); });
      ok.disabled = true;
      var row = h('div', 'row'); row.appendChild(ok);
      setPickable(o.options, function (j) { if (chips[j]) chips[j].click(); });
      if (o.auto != null) setTimeout(function () { if (chips[o.auto]) chips[o.auto].click(); }, 0);
      (o.extras || []).forEach(function (x) { row.appendChild(btn(x.label, 'btn', function () { resolve(x.value); })); });
      if (o.back) row.appendChild(btn('Back', 'btn', function () { resolve(null); }));
      return [h('div', 'q', o.title), o.sub ? h('p', 'sub-q', o.sub) : null, o.quote ? o.quote : null, grid, reasonBox, row];
    });
  }
  function choiceRow(title, sub, items) {
    return ask(function (resolve) {
      var row = h('div', 'row');
      items.forEach(function (it) { var b = btn(it.label, it.cls || 'btn', function () { resolve(it.value); }); if (it.disabled) b.disabled = true; row.appendChild(b); });
      return [h('div', 'q', title), sub ? h('p', 'sub-q', sub) : null, row];
    });
  }
  /* ---------- brains: a pixel thought-panel (beliefs come from the server) ---------- */
  function mindViewer() { return godView() ? (S.vp == null ? 0 : S.vp) : 0; }
  function wantMind() { var g = S.g; return !!g && !S.preview && (godView() || S.mindOpen || (S.adv && humanAlive())); }
  function stampNow() { var g = S.g; return g ? (g.phase === 'night' ? 'Night ' : 'Day ') + g.day : ''; }
  /* Fetched only when the screen has caught up with the server (the pauses), so a brain never shows
     what has not happened yet on screen. In god view every character's brain is cached at once. */
  async function refreshMind() {
    if (!wantMind()) return;
    var g = S.g, run = S.run, st = stampNow();
    var ids = godView() ? g.players.filter(function (p) { return p.alive || g.over; }).map(function (p) { return p.id; }) : [0];
    await Promise.all(ids.map(function (v) {
      return API.mind(S.gid, v).then(function (m) { if (run === S.run) { m._at = st; S.minds[v] = m; } }).catch(function () {});
    }));
    if (run !== S.run) return;
    renderMind(); refreshSeats();               // the plates' suspicion numbers come from the same snapshot
  }
  function syncScrim() { scrimEl.hidden = !(S.mindOpen || S.logOpen || !overEl.hidden || !$('#how').hidden); }
  function openMind(i, opener) {
    if (!S.g || S.preview) return;
    S.vp = i; S.mindOpen = true; S.opener = opener || null;
    if (!godView()) S.adv = true;
    renderMind(); syncScrim();
    var c = $('#mind-close'); if (c) c.focus();
    if (S.settled || S.g.over) refreshMind();
  }
  function closeMind() {
    if (!S.mindOpen) return;
    S.mindOpen = false; mindEl.hidden = true; syncScrim();
    var o = S.opener; S.opener = null; if (o && o.focus && !o.hidden) o.focus();
  }
  function renderMind() {
    var g = S.g;
    if (!g || S.preview || !S.mindOpen) { mindEl.hidden = true; return; }
    mindEl.hidden = false;
    var god = godView(), viewer = mindViewer();
    if (god) {
      var alive = g.players.filter(function (p) { return p.alive || g.over; });
      if (S.vp == null || !g.players[S.vp] || (!g.over && !g.players[S.vp].alive)) S.vp = alive.length ? alive[0].id : 0;
      viewer = S.vp;
    }
    var m = S.minds[viewer], ch = CH.get(viewer), me = g.players[viewer];
    var head = h('div', 'mind-head');
    var por = h('div', 'portrait'); por.style.setProperty('--c', ch.color); var pim = document.createElement('img'); pim.src = ch.src; pim.alt = ''; por.appendChild(pim);
    var ttl = h('div', 'ttl');
    ttl.appendChild(h('h2', null, god || viewer !== 0 ? me.name + '’s brain' : 'Your advisor'));
    if (m) { ttl.appendChild(h('div', 'who', m.archetype + (god && showRole(viewer) && me.role === 1 ? ' · Mafia' : ''))); if (m.technique) ttl.appendChild(h('div', 'tech', m.technique)); }
    head.appendChild(por); head.appendChild(ttl);
    if (god) {
      var sel = document.createElement('select'); sel.id = 'vp'; sel.setAttribute('aria-label', 'Whose brain to show');
      alive.forEach(function (p) { var o = document.createElement('option'); o.value = p.id; o.textContent = p.name; if (p.id === viewer) o.selected = true; sel.appendChild(o); });
      sel.addEventListener('change', function () { S.vp = +sel.value; renderMind(); if (S.settled || g.over) refreshMind(); });
      head.appendChild(sel);
    }
    var nodes = [head];
    if (!m) {
      nodes.push(h('p', 'thought note', S.settled || g.over ? 'Reading their mind…' : 'Their thoughts appear at the next pause in the conversation.'));
    } else if (!m.available) {
      nodes.push(h('p', 'thought note', m.archetype + ' keeps no beliefs. It plays by: ' + m.technique + '.'));
    } else {
      var rows = g.players.filter(function (p) { return p.id !== viewer && (p.alive || g.over) && m.players[p.id]; })
        .map(function (p) { return { p: p, v: m.players[p.id].m, line: m.players[p.id].line }; });
      rows.sort(function (a, b) { return b.v - a.v; });
      nodes.push(h('p', 'thought note', 'Chance each player is Mafia, as ' + (god || viewer !== 0 ? me.name + ' sees it' : 'you see it') + (m._at ? ' (as of ' + m._at + ')' : '') + '. Worked out over ' + m.worlds.toLocaleString('en-US') + ' possible role assignments, updated after every accusation, vote and claim.'));
      var bars = h('div', 'bars');
      rows.forEach(function (r) {
        var row = h('div', 'bar' + (r.v >= .5 ? ' hi' : '')), c = CH.get(r.p.id);
        var pic = h('span', 'pic'); pic.style.setProperty('--c', c.color); var im = document.createElement('img'); im.src = c.src; im.alt = ''; pic.appendChild(im);
        var nm = h('span', 'nmx', r.p.name);
        if (god && showRole(r.p.id) && r.p.role === 1) nm.appendChild(h('span', 'truth', 'Mafia'));
        var tr = h('span', 'tr'), fl = h('span', 'fl'); fl.style.width = Math.round(r.v * 100) + '%'; tr.appendChild(fl);
        row.appendChild(pic); row.appendChild(nm); row.appendChild(tr); row.appendChild(h('span', 'pv', Math.round(r.v * 100) + '%'));
        row.appendChild(h('span', 'ev', r.line)); bars.appendChild(row);
      });
      nodes.push(bars);
    }
    var acts = h('div', 'modal-actions');
    if (!god) acts.appendChild(btn('Turn advisor off', 'pxbtn', function () { S.adv = false; closeMind(); }));
    var cl = btn('Close ✕', 'pxbtn gold', closeMind); cl.id = 'mind-close'; acts.appendChild(cl);
    nodes.push(acts);
    mindEl.replaceChildren.apply(mindEl, nodes);
  }

  /* ---------- the chat log drawer and the results card ---------- */
  function openLog() {
    S.logOpen = true; S.unread = 0; $('#log-dot').hidden = true;
    drawerEl.classList.add('open'); drawerEl.setAttribute('aria-hidden', 'false'); syncScrim();
    logEl.scrollTop = logEl.scrollHeight; $('#btn-log-close').focus();
  }
  function closeLog() {
    if (!S.logOpen) return;
    S.logOpen = false; drawerEl.classList.remove('open'); drawerEl.setAttribute('aria-hidden', 'true'); syncScrim(); $('#btn-log').focus();
  }
  function openOver() { overEl.hidden = false; syncScrim(); var b = overEl.querySelector('button'); if (b) b.focus(); }
  function closeOver() { overEl.hidden = true; syncScrim(); }
  function closeHow() { $('#how').hidden = true; syncScrim(); }
  function closeAll() { closeLog(); closeMind(); closeOver(); closeHow(); }

  /* ================= game flow: driven by the server ================= */

  function newG(setup) {
    var players = setup.names.map(function (nm, i) { return { id: i, name: nm, alive: true, role: null, revealed: null }; });
    if (setup.roles) setup.roles.forEach(function (r, i) { players[i].role = r; });
    if (setup.you) { players[0].role = setup.you.role; setup.you.teammates.forEach(function (t) { players[t].role = 1; }); }
    return { players: players, day: 0, phase: 'setup', over: false, winner: null, log: [], invest: { 0: [] }, lastProtect: -1, n: setup.n };
  }
  function roleWord(r) { return r === 0 ? 'a Villager' : 'the ' + M.RN[r]; }
  function applyRoles(g, roles) { roles.forEach(function (r, i) { g.players[i].role = r; }); }

  /* ---- one transcript item at a time, with the original pacing ---- */
  async function onPhase(g, it) {
    live(g);
    g.day = it.day;
    if (it.phase === 'night') {
      g.phase = 'night'; S.speaker = null; S.target = null; S.marks = {}; S.lastKill = null;
      setPhase('night', 'Night ' + g.day, 'Night ' + g.day);
      sysLine('Night ' + g.day + ' — the city sleeps', true);
      setHub('Night ' + g.day, 'Lights out', 'The mohalla goes quiet.');
      refreshSeats(); renderMind();
      if (humanAlive() && g.players[0].role === 0) { idleNote('You pull the blanket up.', 'Somewhere outside, footsteps.'); await wait(2300); }
      else { if (humanAlive()) idleNote('Night falls...', 'Waiting for the others.'); await wait(1100); }
    } else if (it.phase === 'dawn') {
      g.phase = 'dawn';
      setPhase('day', 'Dawn', 'Dawn · Day ' + g.day);
      sysLine('Dawn — Day ' + g.day);
    } else if (it.phase === 'day') {
      g.phase = 'day'; S.marks = {};
      setPhase('day', 'Day ' + g.day, 'Day ' + g.day + ' · Talk');
      sysLine('Day ' + g.day + ' — discussion', true);
      setHub('Day ' + g.day, 'Discuss', 'Who is lying?');
      refreshSeats(); renderRoleLater();
      await wait(900);
    } else if (it.phase === 'round2') {
      sysLine('Day ' + g.day + ' — second round');
    } else if (it.phase === 'vote') {
      g.phase = 'vote'; S.marks = {}; S.speaker = null; S.target = null;
      setPhase('day', 'Vote', 'Vote · Day ' + g.day);
      sysLine('Day ' + g.day + ' — the vote', true);
      setHub('Day ' + g.day, 'Vote', 'One name each.');
      refreshSeats();
      await wait(900);
    }
  }
  function renderRoleLater() { if (humanAlive() && !S.pending) idleNote('Day ' + (S.g ? S.g.day : ''), 'Listen carefully.'); }

  async function onMsg(g, it) {
    live(g);
    var sp = { type: it.kind, to: it.to, text: it.text, why: it.why, verdict: it.verdict };
    if (it.kind === 'reply') {
      if (!it.text && !it.why) return;            // the human stayed quiet
      sp.counter = it.counter;
      await showReply(g, it.seat, sp);
    } else await show(g, it.seat, sp);
  }

  async function onEvent(g, it) {
    live(g);
    g.log.push(it);
    var P = g.players;
    if (it.kind === 'vote') {
      await show(g, it.actor, { type: 'vote', to: it.target, text: 'My vote goes to ' + nmOf(it.target) + '.', why: it.reason });
    } else if (it.kind === 'accuse') {
      recomputeHeat(); refreshSeats();
    } else if (it.kind === 'death') {
      var p = P[it.target];
      p.alive = false;
      if (it.role != null) { p.revealed = it.role; p.role = it.role; }
      g.lastDeath = it;
      if (it.how === 'night') {
        eventCard(p.name + ' was found dead', it.role != null ? 'They were ' + roleWord(it.role) + '.' : 'Their role stays hidden.', 'death');
        setHub('Dawn', p.name, 'was found dead.');
        if (it.target === 0) logAdd(h('div', 'sys', 'You are out. You can now see everyone’s roles'));
        refreshSeats(); renderMind();
        await wait(1800);
      }
    } else if (it.kind === 'save') {
      eventCard('Nobody died last night', 'Someone was targeted, and somebody got there in time.', 'safe');
      setHub('Dawn', 'Everyone lives', 'Nobody died last night.');
      if (godView() && S.lastKill != null) logAdd(h('div', 'sys', nmOf(S.lastKill) + ' was saved by the Doctor'));
      if (humanAlive() && P[0].role === 2 && S.myProtect != null) logAdd(msgNode(0, { secret: 'Only you see this', priv: true, text: 'My protection of ' + nmOf(S.myProtect) + ' saved a life tonight.', label: 'Your notes' }));
      refreshSeats(); renderMind();
      await wait(1800);
    }
  }

  async function onTally(g, it) {
    live(g);
    S.speaker = null; S.target = null; S.marks = {};
    var names = Object.keys(it.counts).map(function (j) { return nmOf(+j) + ' ' + it.counts[j]; }).join('  ·  ');
    if (it.eliminated != null) {
      var p = g.players[it.eliminated];
      eventCard(p.name + ' is eliminated', p.revealed != null ? 'They were ' + roleWord(p.role) + '.' : 'The street has spoken. Their role stays hidden.', 'death');
      setHub('Eliminated', p.name, names);
      if (it.eliminated === 0) logAdd(h('div', 'sys', 'You are out. You can now see everyone’s roles'));
    } else {
      eventCard(it.tie ? 'A tie. Nobody is eliminated' : 'No votes were cast', names || '', 'safe');
      setHub('Vote', it.tie ? 'Tie' : 'No vote', names);
    }
    refreshSeats(); renderMind();
    await wait(2300);
  }

  async function onNight(g, it) {          // secret moves: only sent to spectators / the dead
    live(g);
    if (it.kill) {
      S.lastKill = it.kill.target;
      logAdd(msgNode(it.kill.seat, { secret: 'Mafia whisper', act: 'proposes ' + nmOf(it.kill.target), text: 'We take ' + nmOf(it.kill.target) + ' tonight.', why: it.kill.why }));
      var pt = g.players.find(function (p) { return p.alive && p.role === 1 && p.id !== it.kill.seat; });
      if (pt) logAdd(msgNode(pt.id, { secret: 'Mafia whisper', text: 'Agreed.' }));
      await wait(1500);
    }
    if (it.protect) { logAdd(msgNode(it.protect.seat, { secret: 'Behind the scenes', act: 'protects ' + nmOf(it.protect.target), why: it.protect.why })); await wait(1000); }
    if (it.probe) { logAdd(msgNode(it.probe.seat, { secret: 'Behind the scenes', act: 'investigates ' + nmOf(it.probe.target), why: it.probe.why })); await wait(1000); }
  }

  async function playItems(g, items) {
    var skip = {};
    for (var k = 0; k < items.length; k++) {
      if (skip[k]) continue;
      live(g);
      var it = items[k];
      /* the server sends the accusation event right after the line spoken; apply it
         first so the heat marks and arrows match what the player is reading */
      if (it.t === 'msg' && (it.kind === 'accuse' || it.kind === 'claim' || it.kind === 'defend' || (it.kind === 'reply' && it.counter))) {
        var nx = items[k + 1];
        if (nx && nx.t === 'ev' && nx.actor === it.seat && (nx.kind === 'accuse' || nx.kind === 'claim' || nx.kind === 'defend')) { g.log.push(nx); skip[k + 1] = true; }
      }
      switch (it.t) {
        case 'phase': await onPhase(g, it); break;
        case 'msg': await onMsg(g, it); break;
        case 'ev': await onEvent(g, it); break;
        case 'tally': await onTally(g, it); break;
        case 'night': await onNight(g, it); break;
        case 'probe':
          g.invest[0].push({ night: it.night, target: it.target, mafia: it.mafia });
          logAdd(msgNode(0, { secret: 'Only you see this', priv: true, act: 'investigated ' + nmOf(it.target), text: nmOf(it.target) + ' is ' + (it.mafia ? 'MAFIA.' : 'not Mafia.'), label: 'Your notes', why: it.mafia ? 'Make the street believe you, or stay alive until you can.' : 'One name off the list.' }));
          await wait(1000);
          break;
        case 'god': applyRoles(g, it.roles); refreshSeats(); renderMind(); break;
        case 'over': g.over = true; g.winner = it.winner; S.reveal_list = it.reveal; finish(g); break;
      }
    }
  }

  /* ---- the human's decisions ---- */
  function humanText(g, sp) {
    var n = sp.to != null ? nmOf(sp.to) : '';
    if (sp.type === 'accuse') return pick(["I'm pointing at " + n + '.', "Let's talk about " + n + '.']);
    if (sp.type === 'defend') return sp.to === 0 ? "That is not me, and here's why." : "I don't think " + n + ' is the problem.';
    if (sp.type === 'claim') return "I'm the Detective. On night " + (sp.night || g.day) + ' I investigated ' + n + ': ' + (sp.verdict === 'mafia' ? 'they are Mafia.' : 'they are not Mafia.');
    return 'I will listen this round.';
  }
  function speechAction(g, sp) {
    return { kind: sp.type, target: sp.to == null ? -1 : sp.to, text: humanText(g, sp), why: sp.why || '', verdict: sp.verdict || '' };
  }

  async function askSpeak(g, p) {
    S.speaker = 0; S.target = null; refreshSeats();
    setHub('Your turn', nmOf(0), 'Round ' + p.round + ' of 2.');
    var others = p.options, me = g.players[0];
    for (;;) {
      var items = [{ label: 'Accuse someone', value: 'accuse', cls: 'btn primary' }, { label: 'Defend someone', value: 'defend' }];
      if (me.role === 3 && g.invest[0].some(function (x) { return g.players[x.target].alive; })) items.push({ label: 'Reveal my investigation', value: 'claim' });
      if (me.role === 1) items.push({ label: 'Bluff: claim to be the Detective', value: 'bluff' });
      items.push({ label: 'Pass', value: 'pass' });
      var c = await choiceRow('Your turn to speak', 'Round ' + p.round + ' of 2. Name a suspect, back someone up, or listen.', items);
      if (c === 'pass') return speechAction(g, { type: 'pass' });
      if (c === 'accuse') {
        var r = await pickPlayer({ title: 'Whom do you accuse?', options: others, kind: 'accuse', reasons: true, confirm: 'Accuse', back: true });
        if (!r) continue;
        return speechAction(g, { type: 'accuse', to: r.to, why: r.why });
      }
      if (c === 'defend') {
        var d = await pickPlayer({ title: 'Whom do you defend?', sub: 'You can defend yourself too.', options: aliveIds(g), kind: 'defend', reasons: true, confirm: 'Defend', back: true });
        if (!d) continue;
        return speechAction(g, { type: 'defend', to: d.to, why: d.why });
      }
      if (c === 'claim') {
        var targets = g.invest[0].filter(function (x) { return g.players[x.target].alive; });
        var cl = await ask(function (resolve) {
          var row = h('div', 'row');
          targets.forEach(function (x) { row.appendChild(btn('Night ' + x.night + ' · ' + nmOf(x.target) + ' is ' + (x.mafia ? 'Mafia' : 'not Mafia'), 'btn', function () { x.announced = true; resolve(x); })); });
          row.appendChild(btn('Back', 'btn', function () { resolve(null); }));
          return [h('div', 'q', 'Which result do you reveal?'), h('p', 'sub-q', 'Going public makes you a target for the Mafia.'), row];
        });
        if (!cl) continue;
        return speechAction(g, { type: 'claim', night: cl.night, to: cl.target, verdict: cl.mafia ? 'mafia' : 'innocent', why: 'I stayed quiet as long as I could. This is what I found.' });
      }
      if (c === 'bluff') {
        var bt = await pickPlayer({ title: 'Whom do you falsely name?', sub: 'You will claim to have investigated them.', options: others.filter(function (j) { return g.players[j].role !== 1; }), reasons: false, confirm: 'Next', back: true });
        if (!bt) continue;
        var ver = await choiceRow('What is your fake result?', 'Naming a Town player as Mafia is the classic lie.', [{ label: nmOf(bt.to) + ' is Mafia', value: 'mafia', cls: 'btn primary' }, { label: nmOf(bt.to) + ' is innocent', value: 'innocent' }, { label: 'Back', value: null }]);
        if (!ver) continue;
        return speechAction(g, { type: 'claim', to: bt.to, verdict: ver, why: 'I hid my role to stay alive, but we cannot lose more time.' });
      }
    }
  }

  async function askReply(g, p) {
    var from = nmOf(p.challenger);
    var innocent = p.challenge === 'claim' && p.verdict === 'innocent';
    var kind = p.challenge === 'claim' ? (innocent ? 'says you are innocent' : 'claims you are Mafia') : 'accuses you';
    var q = h('div', 'quote'); q.append(from + ' ' + kind + ': “' + p.quote + '”');
    q.appendChild(h('span', 'why', 'Because ' + (p.quote_why || '').replace(/^./, function (c) { return c.toLowerCase(); })));
    if (innocent) {
      await ask(function (resolve) { return [h('div', 'q', from + ' vouched for you'), q, h('div', 'row', [btn('Carry on', 'btn primary', function () { resolve(1); })])]; });
      return { text: '', why: '' };
    }
    for (;;) {
      var c = await ask(function (resolve) {
        var row = h('div', 'row');
        row.appendChild(btn('Defend yourself', 'btn primary', function () { resolve('defend'); }));
        row.appendChild(btn('Counter-accuse', 'btn', function () { resolve('counter'); }));
        row.appendChild(btn('Stay quiet', 'btn', function () { resolve('quiet'); }));
        return [h('div', 'q', 'You are under fire'), q, row];
      });
      if (c === 'quiet') return { text: '', why: '' };
      if (c === 'defend') {
        var d = await pickPlayer({ title: 'How do you answer?', options: [0], kind: 'defend', reasons: true, confirm: 'Say it', back: true, auto: 0 });
        if (!d) continue;
        return { text: "That is not me, and here's why.", why: d.why };
      }
      if (c === 'counter') {
        var r = await pickPlayer({ title: 'Whom do you turn on?', options: p.options, kind: 'accuse', reasons: true, confirm: 'Accuse', back: true });
        if (!r) continue;
        return { text: 'I deny it, and I have my own suspicion.', why: '', counter: { to: r.to, why: r.why } };
      }
    }
  }

  async function handlePending(g, p) {
    S.settled = true;
    if (p.kind === 'continue') { await refreshMind(); return {}; }
    refreshMind();
    if (p.kind === 'night_kill') {
      var quote = null;
      if (p.hint) { quote = h('div', 'quote'); quote.append(nmOf(p.hint.seat) + ' whispers: “Let’s take ' + nmOf(p.hint.target) + '.”'); quote.appendChild(h('span', 'why', p.hint.why)); }
      var r = await pickPlayer({ title: 'Choose tonight’s victim', sub: 'You and your partner decide together. The pick is yours.', options: p.options, quote: quote, reasons: false, confirm: 'Take them out' });
      return { target: r.to };
    }
    if (p.kind === 'night_protect') {
      var rd = await pickPlayer({ title: 'Whom do you protect tonight?', sub: p.forbidden != null ? nmOf(p.forbidden) + ' is off limits: you protected them last night.' : 'You may protect yourself.', options: p.options, reasons: false, confirm: 'Protect' });
      S.myProtect = rd.to;
      return { target: rd.to };
    }
    if (p.kind === 'night_probe') {
      var rp = await pickPlayer({ title: 'Whom do you investigate?', sub: 'You learn one fact: Mafia or not.', options: p.options, reasons: false, confirm: 'Investigate' });
      return { target: rp.to };
    }
    if (p.kind === 'speak') return askSpeak(g, p);
    if (p.kind === 'reply') return askReply(g, p);
    if (p.kind === 'vote') {
      S.speaker = 0; refreshSeats();
      var tallyNow = {}; p.votes.forEach(function (v) { if (v[1] >= 0) tallyNow[v[1]] = (tallyNow[v[1]] || 0) + 1; });
      var sub = p.votes.length ? 'So far: ' + Object.keys(tallyNow).map(function (j) { return nmOf(+j) + ' ' + tallyNow[j]; }).join(', ') + '.' : 'You vote first.';
      var v = await pickPlayer({ title: 'Cast your vote', sub: sub, options: p.options, kind: 'accuse', reasons: true, confirm: 'Vote', extras: [{ label: 'Abstain', value: { to: -1, why: '' } }] });
      return { target: v.to, why: v.why };
    }
    throw new Error('Unexpected request from the server: ' + p.kind);
  }

  async function runSteps(first, run) {
    var step = first;
    for (;;) {
      await playItems(S.g, step.items);
      if (run !== S.run) throw new Cancel();
      if (!step.pending) return;
      var action = await handlePending(S.g, step.pending);
      S.settled = false;
      if (run !== S.run) throw new Cancel();
      try { step = await API.act(S.gid, action); }
      catch (e) {
        if (run !== S.run) throw new Cancel();
        eventCard('That move was not accepted', e.message, 'death', { sticky: true });
        step = { items: [], pending: step.pending };
      }
      if (run !== S.run) throw new Cancel();
    }
  }

  function finish(g) {
    live(g);
    var P = g.players, win = g.winner;
    ROOT.setAttribute('data-over', '1');
    setPhase('day', 'Game over', 'Game over');
    S.speaker = null; S.target = null; S.marks = {}; S.settled = true;
    var mineTeam = P[0].role === 1 ? 'mafia' : 'town';
    var title = win === 'town' ? 'The town wins' : 'The Mafia wins';
    var sub = win === 'town' ? 'Every Mafia member is gone.' : 'The Mafia now match the town in numbers.';
    var cls = win === 'town' ? 'safe' : 'death';
    var humanWon = S.human && win === mineTeam;
    eventCard(title, sub, cls, { quiet: true });                 // the chat log keeps the ending too
    var card = h('div', 'over-card ' + cls);
    card.appendChild(h('h4', null, title));
    card.appendChild(h('p', null, sub + (S.human ? (humanWon ? ' You won.' : ' You lost.') : '')));
    var ro = h('div', 'roster');
    var info = S.reveal_list || [];
    info.forEach(function (x) { var s = h('span'); s.append(x.name + (S.human && x.you ? ' (you)' : '')); s.appendChild(h('em', 'r' + x.role, M.RN[x.role])); ro.appendChild(s); });
    card.appendChild(ro);
    var tech = h('div', 'techs');
    tech.appendChild(h('h5', null, 'Who was thinking how'));
    info.filter(function (x) { return !x.you; }).forEach(function (x) {
      var row = h('p');
      row.appendChild(h('b', null, x.name));
      row.append(' · ' + M.RN[x.role] + ' · ');
      row.appendChild(h('i', null, x.archetype));
      row.append(': ' + x.technique);
      tech.appendChild(row);
    });
    card.appendChild(tech);
    var macts = h('div', 'modal-actions');
    macts.appendChild(btn('See the table', 'pxbtn', closeOver));
    macts.appendChild(btn('Play again', 'pxbtn gold', function () { closeOver(); start(S.human); }));
    overEl.replaceChildren(card, macts);
    info.forEach(function (x) { if (seatEls[x.seat]) seatEls[x.seat].classList.toggle('winner', (x.role === 1) === (win === 'mafia')); });
    setHub('Game over', title, S.human ? (humanWon ? 'You won.' : 'You lost.') : '');
    refreshSeats(); renderMind(); refreshMind();
    AU.emit(humanWon || !S.human ? 'win' : 'lose', { winner: win });
    SC.confetti(win === 'town' ? null : ['#a4262c', '#2b1a12', '#e3a92b', '#fff1d0']);
    setTimeout(function () { if (S.g === g && overEl.firstChild) openOver(); }, reduced ? 200 : Math.max(250, 1500 * S.speedF));
    var lines = [h('div', 'q', S.human ? (humanWon ? 'You won as ' + roleWord(P[0].role) + '.' : 'You lost as ' + roleWord(P[0].role) + '.') : title), h('p', 'sub-q', 'Every role is revealed. Click a character’s brain to see what each one believed.')];
    var row = h('div', 'row');
    row.appendChild(btn('Play again', 'btn primary', function () { start(S.human); }));
    row.appendChild(btn('Who was who', 'btn', openOver));
    row.appendChild(btn('Back to menu', 'btn', toMenu));
    lines.push(row);
    setPanel(lines);
    $('#btn-menu').hidden = false;
  }

  async function start(withHuman, meKey) {
    S.run++; if (S.pending) { try { S.pending.reject(new Cancel()); } catch (e) {} S.pending = null; }
    var run = S.run;
    S.human = withHuman; S.preview = false; S.adv = false; S.vp = null; S.paused = false; S.minds = {}; S.settled = false;
    S.gid = null; S.reveal_list = null; S.lastKill = null; S.myProtect = null; S.brains = null; $('#btn-pause').textContent = 'Pause';
    S.g = null; S.pg = S.pg || null;
    ROOT.removeAttribute('data-over');
    clearPick(); hideBubble(); closeAll(); announceEl.hidden = true; S.unread = 0; $('#log-dot').hidden = true;
    ROOT.setAttribute('data-mode', withHuman ? 'human' : 'spectate');
    $('#intro').hidden = true; $('#btn-menu').hidden = false;
    logEl.innerHTML = ''; layer.innerHTML = ''; S.marks = {}; S.speaker = null; S.target = null; actionsEl.innerHTML = ''; mindEl.hidden = true;
    setPhase('night', 'Setup', 'Dealing');
    setHub('Dealing', 'Shuffling the street', 'One moment.');
    var resp;
    /* the player chooses only the characters (and which one they are); the server deals every brain and role at random */
    try { var share = withHuman && !!$('#consent') && $('#consent').checked;
    resp = await API.newGame({ chars: castKeys(), me: withHuman ? meKey : undefined, human: withHuman, reveal: S.reveal, mode: S.mode, consent: share, player: share ? playerId() : undefined }); }
    catch (e) { if (run === S.run) { eventCard('Could not start the game', e.message, 'death', { sticky: true }); if (S.cast) { toMenu(); } } return; }
    if (run !== S.run) return;
    S.gid = resp.setup.game_id; S.worlds = resp.setup.worlds; S.brains = resp.setup.brains || null;
    CH.setSeats(resp.setup.chars);
    var g = S.g = newG(resp.setup);
    buildSeats(g.players); refreshSeats(); renderMind();
    var me = g.players[0], cnt = COUNT_WORD[g.players.length] || String(g.players.length);
    setHub('Dealing', withHuman ? 'You are ' + roleWord(me.role).replace(/^the /, 'the ') : cnt + ' neighbours', withHuman ? ROLE_BLURB[me.role] : 'Two of them are Mafia.');
    sysLine(cnt + ' neighbours sit down', true);
    setPanel([]);
    if (withHuman) {
      var extra = me.role === 1 && resp.setup.you.teammates.length ? ' Your partner is ' + g.players[resp.setup.you.teammates[0]].name + '.' : '';
      eventCard('You are ' + roleWord(me.role), ROLE_BLURB[me.role] + extra, me.role === 1 ? 'death' : 'safe');
    } else eventCard('Watching the AIs', 'See how each brain argues, bluffs and votes. Roles stay hidden until the game reveals them.', 'safe');
    try {
      await wait(1600);
      await runSteps(resp.step, run);
    } catch (e) {
      if (!(e && e.cancel)) { console.error(e); eventCard('Something went wrong', String(e && e.message || e), 'death', { sticky: true }); }
    }
  }

  function toMenu() {
    S.run++; if (S.pending) { try { S.pending.reject(new Cancel()); } catch (e) {} S.pending = null; }
    S.g = null; S.gid = null; S.preview = true; S.speaker = null; S.target = null; S.marks = {}; S.phase = 'pre'; S.brains = null;
    ROOT.removeAttribute('data-over');
    clearPick(); hideBubble(); closeAll(); announceEl.hidden = true; S.unread = 0; $('#log-dot').hidden = true;
    ROOT.setAttribute('data-mode', 'pre');
    $('#intro').hidden = false; $('#btn-menu').hidden = true;
    logEl.innerHTML = ''; layer.innerHTML = ''; actionsEl.innerHTML = '';
    setPickStep('cast');
    preview(); window.scrollTo({ top: 0, behavior: 'auto' });
  }
  function preview() {
    CH.setSeats(null);
    S.pg = { players: CH.all.map(function (c, i) { return { id: i, name: c.label, alive: true, role: 0 }; }) };
    buildSeats(S.pg.players); refreshSeats();
    setPhase('pre', 'Pre-game', 'Pre-game');
    document.documentElement.setAttribute('data-phase', 'night');
    setHub('Take a seat', 'Pick your neighbours', 'Deal yourself in, or watch the AIs play it out.');
    logEl.innerHTML = '<p class="empty">Nobody has said anything yet. Once the game starts, every accusation and its reason will be kept here.</p>';
    actionsEl.innerHTML = '';
    mindEl.hidden = true;
  }

  /* ---------- the character-select dashboard ---------- */
  var castBox = $('#cast');
  S.cast = {}; CH.all.forEach(function (c) { S.cast[c.key] = true; });
  function castKeys() { return CH.all.map(function (c) { return c.key; }).filter(function (k) { return S.cast[k]; }); }
  function renderCast() {
    var me = S.pickStep === 'me', keys = castKeys();
    castBox.innerHTML = '';
    castBox.style.gridTemplateColumns = me ? 'repeat(' + keys.length + ', minmax(0, 116px))' : '';
    castBox.style.justifyContent = me ? 'center' : '';
    CH.all.forEach(function (c) {
      if (me && !S.cast[c.key]) return;
      var b = h('button', 'card'); b.type = 'button'; b.setAttribute('data-key', c.key);
      b.innerHTML = '<img alt="" draggable="false"><span class="cn"></span><i class="tick" aria-hidden="true">✓</i>';
      b.querySelector('img').src = c.src; b.querySelector('.cn').textContent = c.label;
      if (me) {
        b.classList.add('pickme'); b.setAttribute('aria-label', 'Play as ' + c.label);
        b.addEventListener('click', function () { readSetup(); start(true, c.key); });
      } else {
        b.setAttribute('aria-label', c.label); b.setAttribute('aria-pressed', String(!!S.cast[c.key]));
        b.addEventListener('click', function () { S.cast[c.key] = !S.cast[c.key]; renderCast(); });
      }
      castBox.appendChild(b);
    });
    var n = keys.length, ok = n >= CH.MIN;
    var cEl = $('#pick-count'); cEl.classList.toggle('bad', !ok);
    cEl.textContent = n + ' of ' + CH.count + ' chosen' + (ok ? '' : ' · need at least ' + CH.MIN);
    $('#btn-play').disabled = !ok; $('#btn-watch').disabled = !ok;
  }
  function setPickStep(step) {
    S.pickStep = step; var me = step === 'me';
    $('#pick-title').innerHTML = me ? 'Which neighbour <em>are you</em>?' : 'Who is at the <em>chai table</em>?';
    $('#pick-lede').textContent = me ? 'Pick the neighbour you will be. Your role is dealt at random once everyone sits down.' : 'Choose 6 to 9 neighbours. Who thinks how, and who is Mafia, is dealt at random when the game starts.';
    ['pick-bar', 'rules', 'cta'].forEach(function (id) { $('#' + id).hidden = me; });
    $('#cta-me').hidden = !me;
    renderCast();
  }

  /* ---------- wiring ---------- */
  document.querySelectorAll('[data-speed]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.speedF = parseFloat(b.getAttribute('data-speed'));
      document.querySelectorAll('[data-speed]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
    });
  });
  $('#btn-pause').addEventListener('click', function () { S.paused = !S.paused; this.textContent = S.paused ? 'Resume' : 'Pause'; });
  $('#btn-skip').addEventListener('click', function () { S.skipUntil = Date.now() + 500; });
  $('#btn-menu').addEventListener('click', toMenu);
  $('#btn-log').addEventListener('click', function () { if (S.logOpen) closeLog(); else openLog(); });
  $('#btn-log-close').addEventListener('click', closeLog);
  scrimEl.addEventListener('click', closeAll);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeAll(); });
  window.addEventListener('resize', function () { if (S.bubbleFor != null && !bubbleEl.hidden) placeBubble(S.bubbleFor); });
  document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('button, a.pxbtn')) AU.emit('click'); });
  $('#btn-play').addEventListener('click', function () { readSetup(); if (castKeys().length >= CH.MIN) setPickStep('me'); });
  $('#btn-back').addEventListener('click', function () { setPickStep('cast'); });
  $('#btn-watch').addEventListener('click', function () { readSetup(); if (castKeys().length >= CH.MIN) start(false); });
  $('#pick-all').addEventListener('click', function () { CH.all.forEach(function (c) { S.cast[c.key] = true; }); renderCast(); });
  $('#pick-six').addEventListener('click', function () {            // a random six, for a quick small game
    var ks = CH.all.map(function (c) { return c.key; }).sort(function () { return Math.random() - .5; }).slice(0, CH.MIN);
    CH.all.forEach(function (c) { S.cast[c.key] = ks.indexOf(c.key) >= 0; }); renderCast();
  });
  $('#btn-how').addEventListener('click', function () { $('#how').hidden = false; syncScrim(); $('#how-close').focus(); });
  $('#how-close').addEventListener('click', closeHow);
  function readSetup() {
    var r = document.querySelector('input[name="reveal"]:checked'); S.reveal = !!r && r.value === 'show';
    var m = document.querySelector('input[name="lineup"]:checked'); S.mode = m ? m.value : 'mixed';
  }
  setPickStep('cast');
  preview();
})();
