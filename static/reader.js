// reader.js, bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
// A plain EPUB reader: one chapter at a time in a frame that may not run scripts (sandbox, and the server sends
// script-src 'none' with every part). Remembers the chapter and how far down it you were, in this browser.
(function () {
  'use strict';
  var C = JSON.parse(document.getElementById('rdcfg').textContent);
  var fr = document.querySelector('.reader iframe'), ch = document.querySelector('.rbar .ch'), LS = 'bs-read-' + C.id;
  var st = { i: 0, y: 0, fs: 110 }; try { st = Object.assign(st, JSON.parse(localStorage.getItem(LS) || '{}')); } catch (e) {}
  function save() { try { localStorage.setItem(LS, JSON.stringify(st)); } catch (e) {} }
  function style() {
    var d = fr.contentDocument; if (!d || !d.documentElement) return;
    var s = d.getElementById('bs-reader') || d.createElementNS('http://www.w3.org/1999/xhtml', 'style');
    s.id = 'bs-reader';
    s.textContent = 'html{font-size:' + st.fs + '%}body{max-width:42em;margin:2em auto;padding:0 1.2em;line-height:1.6}img{max-width:100%;height:auto}';
    (d.head || d.documentElement).appendChild(s);
  }
  function go(i, y) {
    if (!C.spine.length) { ch.textContent = 'This EPUB has no readable chapters.'; return; }
    st.i = Math.max(0, Math.min(C.spine.length - 1, i)); save();
    ch.textContent = 'Part ' + (st.i + 1) + ' of ' + C.spine.length;
    fr.onload = function () {
      style();
      var w = fr.contentWindow; if (y) w.scrollTo(0, y);
      w.addEventListener('scroll', function () { st.y = w.scrollY; save(); });
    };
    fr.src = C.spine[st.i];
  }
  document.querySelector('.prev').onclick = function () { st.y = 0; go(st.i - 1, 0); };
  document.querySelector('.next').onclick = function () { st.y = 0; go(st.i + 1, 0); };
  document.querySelector('.smaller').onclick = function () { st.fs = Math.max(70, st.fs - 10); save(); style(); };
  document.querySelector('.bigger').onclick = function () { st.fs = Math.min(220, st.fs + 10); save(); style(); };
  document.addEventListener('keydown', function (e) { if (e.key === 'ArrowRight') document.querySelector('.next').click(); if (e.key === 'ArrowLeft') document.querySelector('.prev').click(); });
  go(st.i, st.y);
})();
