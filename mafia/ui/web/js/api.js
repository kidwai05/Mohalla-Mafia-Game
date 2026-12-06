/* Thin wrapper over the Flask API. Every call resolves to JSON or throws an Error
   with a message fit to show the player. */
(function () {
  'use strict';
  function req(method, url, body) {
    var opt = { method: method };
    if (body) { opt.headers = { 'Content-Type': 'application/json' }; opt.body = JSON.stringify(body); }
    return fetch(url, opt).catch(function () {
      throw new Error('Cannot reach the game server. Check your connection (running locally? start it with:  python main.py serve)');
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || ('Server error ' + r.status));
        return j;
      });
    });
  }
  var q = encodeURIComponent;
  window.MafiaAPI = {
    newGame: function (o) { return req('POST', '/api/new', o); },
    act: function (gid, a) { return req('POST', '/api/action', Object.assign({ game_id: gid }, a)); },
    mind: function (gid, viewer) { return req('GET', '/api/mind?game_id=' + q(gid) + '&viewer=' + viewer); },
    reasons: function (gid, to, kind) { return req('GET', '/api/reasons?game_id=' + q(gid) + '&to=' + to + '&kind=' + q(kind)); }
  };
})();
