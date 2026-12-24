// player.js, bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
// The audiobook player: its parts played in order as one book. The place (part and time) is saved every 5 seconds
// while playing, on pause and on leaving, both on the server and in this browser; reopening starts where you were.
// The end of the last part marks the book finished.
(function () {
  'use strict';
  var C = JSON.parse(document.getElementById('lscfg').textContent);
  var CSRF = (document.querySelector('meta[name=csrf]') || {}).content || '';
  var a = document.querySelector('.player audio'), state = document.querySelector('.pstate'), LS = 'bs-place-' + C.id;
  var local = null; try { local = JSON.parse(localStorage.getItem(LS) || 'null'); } catch (e) {}
  var place = C.place || local || { part: 0, t: 0 };
  if (local && C.place && (local.at || 0) > (C.place.at || 0)) place = local;
  var part = Math.min(place.part || 0, C.parts.length - 1), lastSave = 0;
  document.querySelector('.player h1').textContent = C.title;
  document.querySelector('.player .by').textContent = (C.authors || []).join(', ');
  var cov = document.querySelector('.pcov');
  if (C.cover) { var img = document.createElement('img'); img.alt = ''; img.src = '/books/cover?id=' + C.id; cov.appendChild(img); }
  var ol = document.querySelector('.parts');
  if (C.parts.length > 1) C.parts.forEach(function (p) { var li = document.createElement('li'); li.textContent = p.name; li.onclick = function () { load(p.n, 0, true); }; ol.appendChild(li); });
  function mark() { [].forEach.call(ol.children, function (li, i) { li.className = i === part ? 'on' : ''; }); }
  function load(n, t, play) {
    part = n; a.src = '/books/file?id=' + C.id + '&n=' + n + '&inline=1'; mark();
    a.addEventListener('loadedmetadata', function once() { a.removeEventListener('loadedmetadata', once); if (t) a.currentTime = t; if (play) a.play().catch(function () {}); });
  }
  function save(ended) {
    var p = { part: part, t: a.currentTime || 0, fraction: a.duration ? a.currentTime / a.duration : 0, ended: !!ended, at: Date.now() };
    try { localStorage.setItem(LS, JSON.stringify(p)); } catch (e) {}
    p.id = C.id;
    return fetch('/audio/place', { method: 'POST', credentials: 'same-origin', keepalive: true,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: JSON.stringify(p) })
      .then(function (r) { return r.json(); }).then(function (j) { if (j.finished && ended) state.textContent = 'Finished: it is on the Finished reading shelf now.'; })
      .catch(function () {});
  }
  a.addEventListener('timeupdate', function () { if (Date.now() - lastSave > 5000) { lastSave = Date.now(); save(); } });
  a.addEventListener('pause', function () { save(); });
  a.addEventListener('ended', function () { if (part < C.parts.length - 1) load(part + 1, 0, true); else save(true); });
  window.addEventListener('pagehide', function () { save(); });
  document.querySelectorAll('.pctl button').forEach(function (b) { b.onclick = function () { a.currentTime = Math.max(0, a.currentTime + +b.dataset.j); }; });
  var rate = document.querySelector('.rate'); rate.onchange = function () { a.playbackRate = +rate.value; };
  // Close: inside the shelf's frame it asks the shelf to close it; opened on its own, it goes back
  document.querySelector('.pclose').onclick = function () { if (window.parent !== window) window.parent.postMessage('books-close', location.origin); else history.back(); };
  load(part, place.t || 0, false);
  if (place.t) state.textContent = 'Picking up where you left off: ' + (C.parts.length > 1 ? 'part ' + (part + 1) + ', ' : '') + Math.floor(place.t / 60) + ' min ' + Math.round(place.t % 60) + ' s.';
})();
