/* The dhaba: a pixel-art scene drawn entirely from code (no external art, no audio files),
   the nine characters, the day/night wipe, confetti, and an audio-ready event hook.

   The game logic never depends on anything in here except through three small objects:
     MafiaChars  - which sprite/colour belongs to which seat
     MafiaScene  - build(), wipe(), confetti()
     MafiaAudio  - emit(name, data); nothing plays yet, but every UI beat already announces itself,
                   so ambience / clicks / voices can be plugged in later with MafiaAudio.on(...) */
(function () {
  'use strict';

  /* ---------- characters (seat i always gets the same neighbour) ---------- */
  var CHARS = [
    { key: 'penguin', label: 'Penguin', c: '#8fa3c9' },
    { key: 'panda',   label: 'Panda',   c: '#d9d4c7' },
    { key: 'pig',     label: 'Pig',     c: '#f4a3b8' },
    { key: 'sheep',   label: 'Sheep',   c: '#efe3cc' },
    { key: 'frog',    label: 'Frog',    c: '#8fcf6a' },
    { key: 'owl',     label: 'Owl',     c: '#8fb4e3' },
    { key: 'lion',    label: 'Lion',    c: '#e0b878' },
    { key: 'cow',     label: 'Cow',     c: '#c9b79a' },
    { key: 'fox',     label: 'Fox',     c: '#f08a4b' }
  ];
  var seatKeys = null;                       // which character sits in which seat (set from the server's setup)
  function info(c) { return { key: c.key, label: c.label, color: c.c, src: 'img/' + c.key + '.png' }; }
  function byKey(k) { for (var i = 0; i < CHARS.length; i++) if (CHARS[i].key === k) return info(CHARS[i]); return info(CHARS[0]); }
  window.MafiaChars = {
    all: CHARS.map(info), byKey: byKey, count: CHARS.length, MIN: 6, MAX: 9,
    setSeats: function (keys) { seatKeys = keys && keys.length ? keys.slice() : null; },
    get: function (i) { return seatKeys && seatKeys[i] ? byKey(seatKeys[i]) : info(CHARS[i % CHARS.length]); }
  };

  /* ---------- audio-ready hook (no assets, no sound yet) ---------- */
  var listeners = {};
  window.MafiaAudio = {
    /* names: click, speak, accuse, vote, death, save, tally, night, day, win, lose, bubble, ambience */
    emit: function (name, data) {
      (listeners[name] || []).concat(listeners['*'] || []).forEach(function (fn) { try { fn(name, data); } catch (e) { /* never break the game for a sound */ } });
    },
    on: function (name, fn) { (listeners[name] = listeners[name] || []).push(fn); }
  };

  /* ---------- tiny pixel-art helpers ---------- */
  function px(w, h, rects, cls) {
    var s = '<svg class="' + (cls || '') + '" viewBox="0 0 ' + w + ' ' + h + '" shape-rendering="crispEdges" aria-hidden="true">';
    rects.forEach(function (r) { s += '<rect x="' + r[0] + '" y="' + r[1] + '" width="' + r[2] + '" height="' + r[3] + '" fill="' + r[4] + '"/>'; });
    return s + '</svg>';
  }
  function disc(r, color, extra) {            // filled pixel circle
    var rects = [], d = r * 2 + 1;
    for (var y = 0; y < d; y++) for (var x = 0; x < d; x++) {
      var dx = x - r, dy = y - r;
      if (dx * dx + dy * dy <= r * r + r * .6) rects.push([x, y, 1, 1, color]);
    }
    return { w: d, h: d, rects: rects.concat(extra || []) };
  }
  var INK = '#3a2418';
  var ART = {
    kettle: function () { return px(16, 13, [[3, 4, 10, 8, INK], [4, 5, 8, 6, '#b3bcc4'], [4, 5, 2, 6, '#e3e9ee'], [10, 5, 2, 6, '#8d979f'], [4, 3, 8, 1, INK], [5, 2, 6, 1, '#cfd6dc'], [7, 1, 2, 1, INK], [1, 6, 3, 1, INK], [0, 5, 1, 2, INK], [13, 5, 2, 1, INK], [14, 5, 1, 5, INK], [13, 10, 2, 1, INK], [3, 12, 10, 1, 'rgba(0,0,0,.25)']], 'art kettle'); },
    jar: function (lid) { return px(10, 15, [[2, 0, 6, 2, INK], [3, 0, 4, 1, lid || '#c4572e'], [1, 2, 8, 12, INK], [2, 3, 6, 10, '#dcecf4'], [2, 8, 6, 2, '#d9a55a'], [2, 10, 6, 3, '#e8c48a'], [3, 4, 1, 3, '#ffffff']], 'art jar'); },
    glass: function () { return px(7, 10, [[1, 0, 5, 8, INK], [2, 1, 3, 2, '#f4e3bb'], [2, 3, 3, 4, '#b4561f'], [2, 3, 3, 1, '#d98a4e'], [0, 8, 7, 2, INK], [1, 8, 5, 1, '#fff1d0']], 'art glass'); },
    biscuits: function () { return px(14, 6, [[0, 3, 14, 3, INK], [1, 3, 12, 1, '#fff1d0'], [2, 1, 4, 3, INK], [3, 1, 2, 2, '#e8c48a'], [7, 0, 4, 4, INK], [8, 1, 2, 2, '#d9a55a']], 'art biscuits'); },
    samosa: function () { return px(14, 7, [[0, 4, 14, 3, INK], [1, 4, 12, 1, '#fff1d0'], [3, 0, 8, 4, INK], [4, 1, 6, 3, '#d9a55a'], [6, 0, 2, 1, '#e8c48a']], 'art samosa'); },
    plant: function () { return px(12, 22, [[5, 0, 2, 4, '#2f6b3a'], [3, 3, 3, 3, '#3f8a4a'], [6, 4, 3, 3, '#3f8a4a'], [2, 7, 3, 2, '#3f8a4a'], [7, 8, 3, 2, '#2f6b3a'], [4, 9, 2, 5, '#3f8a4a'], [6, 12, 2, 5, '#2f6b3a'], [2, 14, 2, 4, '#3f8a4a'], [8, 15, 2, 5, '#3f8a4a'], [1, 0, 10, 1, INK], [2, 1, 8, 1, '#a4262c']], 'art plant'); },
    fan: function () { return px(40, 10, [[19, 0, 2, 4, INK], [18, 4, 4, 2, '#6b3f22'], [0, 6, 17, 2, INK], [1, 6, 15, 1, '#c9a96e'], [23, 6, 17, 2, INK], [24, 6, 15, 1, '#c9a96e']], 'art fan'); },
    bird: function () { return px(9, 4, [[0, 0, 2, 1, '#3a2418'], [2, 1, 2, 1, '#3a2418'], [4, 2, 1, 1, '#3a2418'], [5, 1, 2, 1, '#3a2418'], [7, 0, 2, 1, '#3a2418']], 'art bird'); },
    person: function () { return px(7, 14, [[2, 0, 3, 3, 'currentColor'], [1, 3, 5, 5, 'currentColor'], [1, 8, 2, 6, 'currentColor'], [4, 8, 2, 6, 'currentColor']], 'art person'); }
  };
  function sunSvg() { var d = disc(6, '#ffd24a', [[6, -2, 1, 2, '#ffd24a'], [6, 13, 1, 2, '#ffd24a'], [-2, 6, 2, 1, '#ffd24a'], [13, 6, 2, 1, '#ffd24a']]); return px(d.w + 4, d.h + 4, d.rects.map(function (r) { return [r[0] + 2, r[1] + 2, r[2], r[3], r[4]]; }), 'art sun'); }
  function moonSvg() {
    var r = 6, d = r * 2 + 1, rects = [];
    for (var y = 0; y < d; y++) for (var x = 0; x < d; x++) {
      var a = (x - r) * (x - r) + (y - r) * (y - r) <= r * r + 3, b = (x - r - 3) * (x - r - 3) + (y - r + 2) * (y - r + 2) <= r * r - 1;
      if (a && !b) rects.push([x, y, 1, 1, '#fff3c4']);
    }
    rects.push([3, 8, 1, 1, '#e6d79a'], [4, 5, 1, 1, '#e6d79a']);
    return px(d, d, rects, 'art moon');
  }

  /* ---------- skyline: dome, minaret, flat roofs, lit windows ---------- */
  function skylineSvg() {
    var W = 1200, H = 96, seed = 11;
    function rnd() { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }
    var s = '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMax slice" shape-rendering="crispEdges" aria-hidden="true">';
    var x = -10, i = 0;
    while (x < W) {
      var w = 34 + Math.floor(rnd() * 44), h = 26 + Math.floor(rnd() * 46);
      s += '<rect class="bld b' + (i % 3) + '" x="' + x + '" y="' + (H - h) + '" width="' + w + '" height="' + h + '"/>';
      if (rnd() < .5) s += '<rect class="bld b' + ((i + 1) % 3) + '" x="' + (x + 6) + '" y="' + (H - h - 8) + '" width="' + (w - 18) + '" height="9"/>';       // rooftop water tank
      for (var wy = H - h + 8; wy < H - 6; wy += 12) for (var wx = x + 6; wx < x + w - 8; wx += 12) if (rnd() < .42) s += '<rect class="win" x="' + wx + '" y="' + wy + '" width="5" height="6"/>';
      x += w + (rnd() < .35 ? 8 : 0); i++;
    }
    /* a mosque: dome, minaret, crescent */
    var mx = 800;
    s += '<rect class="bld b1" x="' + mx + '" y="' + (H - 40) + '" width="96" height="40"/>';
    for (var k = 0; k <= 22; k++) { var half = Math.round(Math.sqrt(Math.max(0, 22 * 22 - k * k))); s += '<rect class="bld b2" x="' + (mx + 48 - half) + '" y="' + (H - 40 - 22 + k) + '" width="' + (half * 2) + '" height="1"/>'; }
    s += '<rect class="bld b1" x="' + (mx + 46) + '" y="' + (H - 78) + '" width="4" height="10"/><rect class="moonlit" x="' + (mx + 44) + '" y="' + (H - 84) + '" width="8" height="3"/>';
    s += '<rect class="bld b2" x="' + (mx + 104) + '" y="' + (H - 90) + '" width="12" height="90"/><rect class="bld b2" x="' + (mx + 101) + '" y="' + (H - 66) + '" width="18" height="5"/><rect class="bld b2" x="' + (mx + 106) + '" y="' + (H - 98) + '" width="8" height="8"/><rect class="moonlit" x="' + (mx + 109) + '" y="' + (H - 106) + '" width="2" height="8"/>';
    s += '<rect class="win" x="' + (mx + 40) + '" y="' + (H - 28) + '" width="6" height="12"/><rect class="win" x="' + (mx + 52) + '" y="' + (H - 28) + '" width="6" height="12"/>';
    return s + '</svg>';
  }

  /* ---------- scene markup ---------- */
  function build(el) {
    var h = '';
    h += '<div class="sky sky-day"></div><div class="sky sky-night"></div>';
    var stars = '<div class="stars">';
    var sd = 5; function sr() { sd = (sd * 16807) % 2147483647; return sd / 2147483647; }
    for (var s = 0; s < 46; s++) stars += '<i style="left:' + (sr() * 100).toFixed(1) + '%;top:' + (sr() * 34).toFixed(1) + '%;--d:' + (sr() * 4).toFixed(2) + 's;--s:' + (sr() < .25 ? 3 : 2) + 'px"></i>';
    h += stars + '</div>';
    h += '<div class="sun">' + sunSvg() + '</div><div class="moon">' + moonSvg() + '</div>';
    h += '<div class="clouds"><span style="--y:15%;--t:140s;--o:-20s;--k:1">' + px(24, 9, [[4, 3, 18, 6, '#fff'], [8, 0, 8, 4, '#fff'], [0, 5, 6, 4, '#fff']], 'art cloud') + '</span><span style="--y:23%;--t:190s;--o:-90s;--k:.7">' + px(24, 9, [[4, 3, 18, 6, '#fff'], [8, 0, 8, 4, '#fff'], [0, 5, 6, 4, '#fff']], 'art cloud') + '</span></div>';
    h += '<div class="birds"><span style="--y:19%;--t:70s;--o:-10s">' + ART.bird() + '</span><span style="--y:25%;--t:90s;--o:-55s">' + ART.bird() + '</span></div>';
    h += '<div class="skyline">' + skylineSvg() + '</div>';
    h += '<div class="walker">' + ART.person() + '</div>';
    h += '<div class="wall"><div class="cap"></div><div class="trim"></div><div class="wainscot"></div></div><div class="floor"></div>';

    /* decor on the wall (the signs now hang from the roof, see below) */
    h += '<div class="decor">';
    h += '<div class="shelf sh-left"><div class="items">' + ART.jar('#c4572e') + ART.jar('#3f6e55') + ART.kettle() + ART.jar('#e3a92b') + '<i class="steam k1"></i><i class="steam k2"></i></div><div class="board"></div></div>';
    h += '<div class="shelf sh-right"><div class="items">' + ART.kettle() + ART.glass() + ART.glass() + ART.jar('#a4262c') + ART.jar('#c4572e') + '<i class="steam k3"></i></div><div class="board"></div></div>';
    h += '<div class="hplant p-l">' + ART.plant() + '</div><div class="hplant p-r">' + ART.plant() + '</div>';
    h += '</div>';

    /* tin roof + timber beam, and the three signs hanging from it */
    h += '<div class="roof"></div><div class="beam"></div><div class="fan">' + ART.fan() + '</div>';
    function nails() { return '<i class="nail a"></i><i class="nail b"></i><i class="nail c"></i><i class="nail d"></i>'; }
    function fairy(n) { var f = '<span class="fairy">'; for (var q = 0; q < n; q++) f += '<i style="--d:' + (q * .43).toFixed(2) + 's"></i>'; return f + '</span>'; }
    h += '<div class="hang h-open" style="--rot:-1.6deg;--sd:-1.1s;--dur:5.4s"><span class="chain l"></span><span class="chain r"></span><div class="board"><b class="en">OPEN ALL NIGHT</b>' + nails() + '</div><i class="lamp"></i></div>';
    h += '<div class="hang h-main" style="--rot:.7deg;--sd:-2.6s;--dur:6.3s"><span class="chain l"></span><span class="chain r"></span><div class="board"><b class="ur" lang="ur" dir="rtl">محلہ مافیا</b><small>MOHALLA MAFIA</small>' + nails() + '</div>' + fairy(7) + '<i class="lamp"></i></div>';
    h += '<div class="hang h-chai" style="--rot:1.9deg;--sd:-.4s;--dur:5.8s"><span class="chain l"></span><span class="chain r"></span><div class="board"><b class="ur" lang="ur" dir="rtl">چائے اور سموسے</b><small>CHAI &amp; SAMOSAY</small>' + nails() + '</div><i class="lamp"></i></div>';
    h += '<div class="shade"></div>';                       /* night dims everything above; the lights below stay bright */
    var bulbs = '<div class="bulbs">';
    [2.5, 6, 30, 33.2, 91.5, 95, 98].forEach(function (x, b) { bulbs += '<span class="bulb" style="left:' + x + '%;--len:' + (3.4 + (b % 3) * 1.5).toFixed(1) + 'cqh;--sd:' + ((b * .37) % 2.2).toFixed(2) + 's"><i></i></span>'; });
    h += bulbs + '</div>';
    h += '<div class="moths"><i style="--r:26px;--t:5.5s;left:18%"></i><i style="--r:20px;--t:4.2s;left:46%"></i><i style="--r:30px;--t:6.3s;left:74%"></i></div>';
    el.innerHTML = h;
  }

  /* things that sit on the table, one per seat boundary (made by app.js via MafiaScene.tableItem) */
  function tableItem(i) {
    var k = i % 3;
    return '<span class="titem">' + (k === 0 ? ART.glass() + '<i class="steam t1"></i>' : k === 1 ? ART.biscuits() : ART.glass() + ART.samosa() + '<i class="steam t2"></i>') + '</span>';
  }

  /* ---------- day <-> night wipe (non-blocking, a decoration over the scene) ---------- */
  var wipeTimer = 0;
  function wipe(toNight, text, speedF) {
    var w = document.getElementById('wipe'), t = document.getElementById('wipe-txt');
    if (!w) return;
    window.MafiaAudio.emit(toNight ? 'night' : 'day', { text: text });
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var dur = Math.max(.55, 1.5 * (speedF || 1));
    t.textContent = text || '';
    w.className = 'wipe';
    void w.offsetWidth;                       // restart the animation
    w.style.setProperty('--dur', dur + 's');
    w.className = 'wipe ' + (toNight ? 'go-night' : 'go-day');
    clearTimeout(wipeTimer);
    wipeTimer = setTimeout(function () { w.className = 'wipe'; }, dur * 1000 + 80);
  }

  function confetti(colors) {
    var box = document.getElementById('confetti'); if (!box) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var cols = colors || ['#e3a92b', '#c4572e', '#4a7c59', '#fff1d0', '#a4262c', '#8fb4e3'], s = '', sd = 3;
    for (var i = 0; i < 46; i++) { sd = (sd * 16807) % 2147483647; var r = sd / 2147483647; s += '<i style="left:' + (r * 100).toFixed(1) + '%;--c:' + cols[i % cols.length] + ';--d:' + ((i * .07) % 1.6).toFixed(2) + 's;--t:' + (2.4 + (i % 5) * .35).toFixed(2) + 's"></i>'; }
    box.innerHTML = s;
    setTimeout(function () { box.innerHTML = ''; }, 6000);
  }

  var GHOST = px(11, 13, [[2, 0, 7, 1, '#3a2418'], [1, 1, 9, 1, '#3a2418'], [0, 2, 1, 10, '#3a2418'], [10, 2, 1, 10, '#3a2418'], [1, 2, 9, 9, '#f4f1ff'], [3, 4, 1, 2, '#3a2418'], [7, 4, 1, 2, '#3a2418'], [4, 7, 3, 1, '#3a2418'], [1, 11, 2, 2, '#3a2418'], [4, 11, 3, 2, '#3a2418'], [8, 11, 2, 2, '#3a2418'], [3, 11, 1, 1, '#f4f1ff'], [7, 11, 1, 1, '#f4f1ff']], 'art ghost');
  var BRAIN = px(14, 12, [[2, 1, 10, 1, '#3a2418'], [1, 2, 12, 8, '#3a2418'], [2, 10, 10, 1, '#3a2418'], [2, 2, 10, 8, '#ff9bbd'], [6, 2, 2, 8, '#d9668d'], [3, 4, 2, 1, '#d9668d'], [9, 6, 2, 1, '#d9668d'], [3, 7, 2, 1, '#d9668d'], [9, 4, 2, 1, '#d9668d']], 'art brain');
  window.MafiaScene = { build: build, tableItem: tableItem, wipe: wipe, confetti: confetti, art: ART, sun: sunSvg, moon: moonSvg, ghost: function () { return GHOST; }, brain: function () { return BRAIN; } };
  document.addEventListener('DOMContentLoaded', function () { var s = document.getElementById('scene'); if (s) build(s); });
  if (document.readyState !== 'loading') { var s0 = document.getElementById('scene'); if (s0 && !s0.firstChild) build(s0); }
})();
