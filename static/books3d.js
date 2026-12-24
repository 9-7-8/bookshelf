// books3d.js, bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
// The shelves: every book, fic and audiobook stands on 3D shelves drawn with CSS (each book a box of faces);
// Spines / Covers swaps which face is out, List shows rows. Only shelves near the screen are filled.
// A book opens the detail view: the book in 3D (drag to turn it) and what's known about it, with Read or Listen,
// Download, Finished and the book page (where everything can be edited) along the bottom.
// Finished books stand on a "Finished reading" shelf at the bottom, newest first; "Hide finished" and "Hide sequels"
// work in every view and are remembered. matches() here and filters.matches() on the server follow the same rules.
(function () {
  'use strict';
  var root = document.getElementById('books');
  var cfgEl = document.getElementById('bkcfg');
  var CFG = cfgEl ? JSON.parse(cfgEl.textContent) : { mode: '', owner: false };   // the book page uses only the helpers
  var MODE = CFG.mode, AUD = MODE === 'audio', SER = MODE === 'series';
  var LS = 'books3d-' + MODE;
  var pref = {};
  try { pref = JSON.parse(localStorage.getItem(LS) || '{}'); } catch (e) {}
  var view = MODE === 'list' ? 'list' : pref.view || (CFG.view === 'list' && MODE !== 'list' ? 'covers' : CFG.view) || 'covers';
  var sortBy = SER ? 'series' : pref.sort || CFG.sort || 'author', query = CFG.q || '';
  var hideSeq = pref.hseq != null ? !!pref.hseq : !!CFG.hideSequels;
  var hideFin = pref.hfin != null ? !!pref.hfin : !!CFG.hideFinished;
  var fic = pref.fic || { fandom: '', rating: '', status: '', relationship: '' };
  var books = [], byKey = {}, list = [], rows = [], io = null, S = 1;
  var CLOTH = ['#6d1f4f', '#2c4a6b', '#2f5d3a', '#7a4a1d', '#4b2a6b', '#1f5b5b', '#7a1f1f', '#3d3d5c', '#5c4b2a', '#26455c'];
  var CSRF = (document.querySelector('meta[name=csrf]') || {}).content || '';

  function $(s, el) { return (el || document).querySelector(s); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fold(s) { return String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
  function hash(s) { var h = 2166136261; s = String(s); for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967296; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function colour(b) { return CLOTH[Math.floor(hash(b.t + '|' + b.k + '|' + (b.a || []).join()) * 7919) % CLOTH.length]; }
  function surname(b) { var a = (b.a || [])[0] || ''; var w = a.replace(/\(.*\)/, '').trim().split(/\s+/); return w[w.length - 1] || ''; }
  function authors(b) { return (b.a || []).join(', '); }
  function save() { try { localStorage.setItem(LS, JSON.stringify({ view: view, sort: sortBy, hseq: hideSeq, hfin: hideFin, fic: fic })); } catch (e) {} }
  function post(url, data) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF }, body: JSON.stringify(data), credentials: 'same-origin' })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); });
  }
  function toast(msg, bad) {
    var t = document.createElement('div');
    t.textContent = msg;
    t.style.cssText = 'position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:200;background:var(--raised);border:1px solid ' +
      (bad ? 'var(--red)' : 'var(--accent)') + ';padding:8px 14px;font-size:.85rem';
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 5000 : 1800);
  }
  window.Books3D = { esc: esc, colour: colour, post: post, toast: toast };

  // ---- sizes ----
  function dims(b) {
    var H = (view === 'spines' ? 176 : 182) * S, h = H * (0.84 + 0.16 * hash('h' + b.k));
    var p = b.p || 300 + 200 * hash('p' + b.k), T = clamp(10 + p / 15, 14, 56) * S, ar = 0.66;
    return { h: h, T: T, W: h * ar, w: view === 'spines' ? T : h * ar };
  }
  function rowH() { return (view === 'spines' ? 214 : 226) * S; }
  function gap() { return view === 'spines' ? 1 : 12 * S; }

  // ---- spines and covers (a generated cover when the book has none) ----
  function spineHTML(b, T, h) {
    var t = b.t || '', au = surname(b);
    if (t.length > 44 && t.indexOf(':') > 0) t = t.split(':')[0];
    var L = Math.max(20, h * 0.86 - (au ? Math.min(h * 0.26, au.length * T * 0.3 + 10) : 0) - 10);
    var fs = Math.max(6, Math.min(T * 0.6, L / (Math.max(4, t.length) * 0.6)));
    var as = au ? Math.max(5.5, Math.min(clamp(T * 0.34, 6, 11), (h * 0.26) / (au.length * 0.62))) : 6;
    return "<div class='sp dk' style='--c:" + colour(b) + "'><span class='t' style='font-size:" + fs.toFixed(1) + "px;max-height:" + L.toFixed(0) + "px'>" +
      esc(t) + '</span>' + (au ? "<span class='a' style='font-size:" + as.toFixed(1) + "px'>" + esc(au) + '</span>' : '') + '</div>';
  }
  function genCover(b, W, big) {
    var fs = clamp(W / Math.max(5, Math.sqrt((b.t || '').length) * 2.6), 8, big ? 46 : 22);
    return "<div class='cvgen dk' style='--c:" + colour(b) + "'><i class='frame'></i><b style='font-size:" + fs.toFixed(1) + "px'>" + esc(b.t) +
      "</b><i style='font-size:" + (fs * 0.55).toFixed(1) + "px'>" + esc(authors(b)) + '</i></div>';
  }
  function coverHTML(b, W, big) {
    if (!b.cv) return genCover(b, W, big);
    return "<div class='cvwrap' style='--c:" + colour(b) + "'><img alt='' loading='lazy' decoding='async' src='" + esc(b.cu) + "'></div>";
  }
  function finBtn(b) {
    return CFG.owner ? "<button type='button' class='fin" + (b.fin ? ' on' : '') + "' title='" + (b.fin ? 'Finished ' + esc(b.fin) + ' (click to unmark)' : 'Mark finished') + "' aria-label='Finished'>✓</button>" : '';
  }
  function bookEl(b) {
    var d = dims(b), el = document.createElement('div');
    el.className = 'bk';
    el.tabIndex = 0;
    el.dataset.k = b.k;
    el.title = b.t + (authors(b) ? ' — ' + authors(b) : '');
    el.style.cssText = 'width:' + d.w.toFixed(1) + 'px;height:' + d.h.toFixed(1) + 'px;--T:' + d.T.toFixed(1) + 'px;--D:' + d.W.toFixed(1) + 'px;--c:' + colour(b);
    el.innerHTML = view === 'spines'
      ? "<div class='f fr'>" + spineHTML(b, d.T, d.h) + finBtn(b) + "</div><div class='f tp'></div><div class='f sd'></div>"
      : "<div class='f fr'>" + coverHTML(b, d.W) + finBtn(b) + "</div><div class='f tp'></div><div class='f sd'>" + spineHTML(b, d.T, d.h) + '</div>';
    return el;
  }

  // ---- what's shown, in what order ----
  function cmp(a, b) { return a < b ? -1 : a > b ? 1 : 0; }
  function tkey(b) { return fold(b.t).replace(/^(the|a|an) /, ''); }
  var SORTS = {
    author: function (a, b) { return cmp(fold(surname(a)), fold(surname(b))) || (!a.d) - (!b.d) || cmp(a.d || '', b.d || '') || cmp(fold(a.s), fold(b.s)) || (a.si || 0) - (b.si || 0) || cmp(tkey(a), tkey(b)); },
    title: function (a, b) { return cmp(tkey(a), tkey(b)); },
    series: function (a, b) { return (!a.s) - (!b.s) || cmp(fold(a.s), fold(b.s)) || (a.si || 0) - (b.si || 0) || SORTS.author(a, b); },
    added: function (a, b) { return cmp(b.ad || '', a.ad || '') || SORTS.author(a, b); },
    date: function (a, b) { return cmp(b.d || '', a.d || '') || SORTS.author(a, b); },
    finished: function (a, b) { return cmp(b.fin || '', a.fin || '') || SORTS.author(a, b); }
  };
  function label(b) {
    switch (sortBy) {
      case 'title': return (tkey(b)[0] || '').toUpperCase();
      case 'series': return b.s || 'No series';
      case 'added': return b.ad || '';
      case 'date': return (b.d || '').slice(0, 4) || 'Undated';
      case 'finished': return b.fin || '';
      default: return surname(b);
    }
  }
  function matches(b) {
    if (hideFin && b.fin) return false;
    if (hideSeq && b.s && b.si != null && b.si !== '' && +b.si !== 1) return false;
    if (query) {
      var f = b.fic || {};
      var hay = b._hay || (b._hay = fold([b.t, authors(b), b.s, (b.g || []).join(' '), (f.fd || []).join(' '), (f.rel || []).join(' ')].join(' ')));
      var words = fold(query).split(/\s+/);
      for (var i = 0; i < words.length; i++) if (words[i] && hay.indexOf(words[i]) < 0) return false;
    }
    var x = b.fic;
    if (fic.fandom && !(x && x.fd.some(function (v) { return fold(v) === fold(fic.fandom); }))) return false;
    if (fic.relationship && !(x && x.rel.some(function (v) { return fold(v) === fold(fic.relationship); }))) return false;
    if (fic.rating && !(x && fold(x.rt) === fold(fic.rating))) return false;
    if (fic.status && !(x && fold(x.st) === fold(fic.status))) return false;
    return true;
  }

  // ---- shelves ----
  function pack(items, width) {
    var out = [], cur = [], x = 0, g = gap();
    items.forEach(function (b) { var w = dims(b).w + g; if (cur.length && x + w > width) { out.push(cur); cur = []; x = 0; } cur.push(b); x += w; });
    if (cur.length) out.push(cur);
    return out;
  }
  function rowEl(items, lbl) {
    var r = document.createElement('div');
    r.className = 'row';
    r.style.height = rowH() + 'px';
    r._items = items;
    r.innerHTML = "<div class='books'></div><div class='plank'></div>" + (lbl && items.length ? "<div class='lbl'>" +
      esc(label(items[0]) + (label(items[items.length - 1]) !== label(items[0]) ? ' – ' + label(items[items.length - 1]) : '')) + '</div>' : '');
    rows.push(r); io.observe(r);
    return r;
  }
  function fill(r) { if (r._full) return; r._full = true; var f = document.createDocumentFragment(); r._items.forEach(function (b) { f.appendChild(bookEl(b)); }); r.firstChild.appendChild(f); }
  function empty(r) { if (!r._full) return; r._full = false; r.firstChild.innerHTML = ''; }
  function caseWidth() { var c = $('.bkcase'); return Math.max(200, c.clientWidth - parseFloat(getComputedStyle(c).paddingLeft) * 2 - 48); }
  function section(name, note, cls) {
    var sec = document.createElement('section');
    sec.className = 'bksec' + (cls ? ' ' + cls : '');
    sec.innerHTML = '<h2>' + esc(name) + ' <small>' + esc(note) + '</small></h2>';
    return sec;
  }
  function shelvesInto(sec, items, lbl) { pack(items, caseWidth()).forEach(function (r) { sec.appendChild(rowEl(r, lbl)); }); }

  function listTable(items) {
    var t = document.createElement('table');
    t.className = 'bklist';
    t.innerHTML = '<thead><tr><th></th><th>Title</th><th>Author</th><th>Series</th><th>Kind</th><th>Finished</th></tr></thead>';
    var tb = document.createElement('tbody');
    items.forEach(function (b) {
      var tr = document.createElement('tr');
      tr.dataset.k = b.k;
      tr.innerHTML = '<td>' + (b.cv ? "<img alt='' loading='lazy' src='" + esc(b.cu) + "'>" : "<span class='nocv' style='--c:" + colour(b) + "'></span>") + '</td><td>' + esc(b.t) +
        '</td><td>' + esc(authors(b)) + '</td><td>' + esc(b.s ? b.s + (b.si != null ? ' #' + b.si : '') : '') + '</td><td>' +
        esc(b.kind === 'fic' ? 'Fic' + (b.fic && b.fic.st ? ' · ' + b.fic.st : '') : b.kind === 'audio' ? 'Audiobook' : 'Book') + '</td><td>' +
        (CFG.owner ? "<label><input type='checkbox' class='finchk'" + (b.fin ? ' checked' : '') + " aria-label='Finished'> " + esc(b.fin) + '</label>' : esc(b.fin)) + '</td>';
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    return t;
  }

  function draw() {
    var cs = $('.bkcase'), keepY = window.scrollY;
    if (io) io.disconnect();
    io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) fill(e.target); else empty(e.target); }); }, { rootMargin: '900px 0px' });
    rows = [];
    cs.className = 'bkcase ' + view;
    cs.innerHTML = '';
    var shown = books.filter(matches);
    var frag = document.createDocumentFragment();
    if (SER) {
      var groups = {}, order = [];
      shown.forEach(function (b) { if (!b.s) return; if (!groups[b.s]) { groups[b.s] = []; order.push(b.s); } groups[b.s].push(b); });
      order.sort(function (a, b) { return cmp(fold(a), fold(b)); });
      list = [];
      order.forEach(function (s) {
        var items = groups[s].sort(SORTS.series), sec = section(s, items.length + (items.length === 1 ? ' book' : ' books'));
        list = list.concat(items);
        if (view === 'list') sec.appendChild(listTable(items)); else shelvesInto(sec, items, false);
        frag.appendChild(sec);
      });
      if (!order.length) cs.innerHTML = "<p class='bkload'>No series match.</p>";
    } else {
      // the Finished reading shelf goes at the bottom, newest finished first
      var reading = shown.filter(function (b) { return !b.fin; }).sort(SORTS[sortBy] || SORTS.author);
      var fin = shown.filter(function (b) { return b.fin; }).sort(SORTS.finished);
      list = reading.concat(fin);
      if (view === 'list') { if (reading.length) frag.appendChild(listTable(reading)); }
      else shelvesInto(frag, reading, true);
      if (fin.length) {
        var sec = section('Finished reading', fin.length + ' finished, newest first', 'finished');
        if (view === 'list') sec.appendChild(listTable(fin)); else shelvesInto(sec, fin, false);
        frag.appendChild(sec);
      }
      if (!list.length) cs.innerHTML = "<p class='bkload'>" + (books.length ? 'No books match.' : 'No books yet. ' + (CFG.owner ? "<a href='/upload'>Upload some</a>." : '')) + '</p>';
    }
    cs.appendChild(frag);
    $('.count').textContent = (list.length === books.length ? books.length : list.length + ' of ' + books.length) + (AUD ? ' audiobooks' : ' books');
    window.scrollTo(0, keepY);
  }

  // ---- the toolbar ----
  function opts(vals, cur, all) {
    return "<option value=''>" + esc(all) + '</option>' + vals.map(function (v) { return "<option" + (v === cur ? ' selected' : '') + " value='" + esc(v) + "'>" + esc(v) + '</option>'; }).join('');
  }
  function bar() {
    var b = document.createElement('div');
    b.className = 'bkbar';
    var title = { shelf: 'Shelf', list: 'List', search: 'Search', audio: 'Audiobooks', fics: 'Fics', series: 'Series' }[MODE];
    var fics = books.filter(function (x) { return x.fic; }), uniq = function (f) {
      var seen = {}; fics.forEach(function (x) { [].concat(f(x) || []).forEach(function (v) { if (v) seen[v] = 1; }); }); return Object.keys(seen).sort();
    };
    b.innerHTML = '<h1>' + esc(title) + "</h1><span class='count'></span>" +
      "<input type='search' placeholder='Search title, author, series, tag, fandom' aria-label='Search' value='" + esc(query) + "'>" +
      (SER ? '' : "<select class='sort' aria-label='Sort'><option value='author'>By author</option><option value='title'>By title</option>" +
        "<option value='series'>By series</option><option value='added'>Recently added</option><option value='date'>Newest published</option></select>") +
      "<span class='ficf'" + (fics.length ? '' : ' hidden') + '>' +
        "<select data-f='fandom' aria-label='Fandom'>" + opts(uniq(function (x) { return x.fic.fd; }), fic.fandom, 'Every fandom') + '</select>' +
        "<select data-f='rating' aria-label='Rating'>" + opts(uniq(function (x) { return x.fic.rt; }), fic.rating, 'Any rating') + '</select>' +
        "<select data-f='status' aria-label='Status'>" + opts(uniq(function (x) { return x.fic.st; }), fic.status, 'Complete or not') + '</select>' +
        "<select data-f='relationship' aria-label='Relationship'>" + opts(uniq(function (x) { return x.fic.rel; }), fic.relationship, 'Any relationship') + '</select></span>' +
      "<button type='button' class='hseq' title='Hide books in a series that are not #1'>Hide sequels</button>" +
      "<button type='button' class='hfin' title='Hide books marked finished'>Hide finished</button>" +
      (MODE === 'list' ? '' : "<span class='seg' role='group' aria-label='View'><button type='button' data-v='spines'>Spines</button><button type='button' data-v='covers'>Covers</button><button type='button' data-v='list'>List</button></span>");
    root.appendChild(b);
    var s = $('.sort', b);
    if (s) { s.value = sortBy; if (s.value !== sortBy) { sortBy = 'author'; s.value = 'author'; } s.onchange = function () { sortBy = s.value; save(); draw(); }; }
    b.querySelectorAll('.ficf select').forEach(function (x) { x.onchange = function () { fic[x.dataset.f] = x.value; save(); draw(); }; });
    function tog(cls, get, set) {
      var x = $(cls, b); x.setAttribute('aria-pressed', get() ? 'true' : 'false');
      x.onclick = function () { set(!get()); x.setAttribute('aria-pressed', get() ? 'true' : 'false'); save(); draw(); };
    }
    tog('.hseq', function () { return hideSeq; }, function (v) { hideSeq = v; });
    tog('.hfin', function () { return hideFin; }, function (v) { hideFin = v; });
    var q = $('input', b), qt;
    q.oninput = function () { clearTimeout(qt); qt = setTimeout(function () { query = q.value.trim(); window.scrollTo(0, 0); draw(); }, 150); };
    function seg() { b.querySelectorAll('.seg button').forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.v === view ? 'true' : 'false'); }); }
    b.querySelectorAll('.seg button').forEach(function (x) { x.onclick = function () { view = x.dataset.v; save(); seg(); draw(); }; });
    seg();
  }

  // ---- finished: the quick toggle (shelf, list, open book) ----
  function setFinished(b, on) {
    return post('/api/book/' + b.id + '/finished', { finished: on }).then(function (r) {
      b.fin = r.finished; toast(on ? 'Finished: moved to the Finished reading shelf' : 'Unmarked finished'); draw();
      if (detailB === b) info(b);
    }).catch(function (e) { toast('Not saved: ' + e.message, true); });
  }

  // ---- the open book ----
  var det, b3, rot = { y: 26, x: -8 }, spin = null, detailB = null;
  function buildDetail() {
    det = document.createElement('div');
    det.className = 'bkdet';
    det.hidden = true;
    det.setAttribute('role', 'dialog');
    det.setAttribute('aria-modal', 'true');
    det.innerHTML = "<button type='button' class='bkx' aria-label='Close'>✕</button><div class='bkdl'><div class='b3'></div><div class='hint'>Drag to turn the book</div></div>" +
      "<div class='bkdr'></div><div class='bkmenu'><a class='primary' data-a='read'>Read</a><a data-a='download'>⬇ Download</a>" +
      (CFG.owner ? "<button type='button' data-a='finished'>Mark finished</button>" : '') + "<a data-a='page'>Book page" + (CFG.owner ? ' (edit)' : '') + '</a></div>';
    document.body.appendChild(det);
    b3 = $('.b3', det);
    $('.bkx', det).onclick = closeDetail;
    var fb = $('[data-a=finished]', det);
    if (fb) fb.onclick = function () { if (detailB) setFinished(detailB, !detailB.fin); };
    window.Books3D.dragTurn($('.bkdl', det), function () { return b3; });
  }
  function info(b) {
    var f = b.fic, rows = [], add = function (k, v) { if (v) rows.push('<dt>' + esc(k) + '</dt><dd>' + esc(v) + '</dd>'); };
    var chips = (b.g || []).map(function (t) { return '<span>' + esc(t) + '</span>'; });
    if (b.fin) chips.unshift("<span class='g'>Finished " + esc(b.fin) + '</span>');
    if (f) {
      add('Fandom', f.fd.join(', ')); add('Rating', f.rt); add('Relationships', f.rel.join(', '));
      add('Status', f.st); add('Chapters', f.chs); add('Words', f.w ? f.w.toLocaleString() : '');
    }
    add('Published', b.d); add('Publisher', b.pub); add('Added', b.ad); add('Language', b.lang);
    if (b.kind === 'audio') add('Length', b.h ? b.h + ' hours' : '');
    add('Formats', (b.f || []).join(', '));
    $('.bkdr', det).innerHTML = '<h2>' + esc(b.t) + '</h2>' + (authors(b) ? "<p class='by'>" + esc(authors(b)) + '</p>' : '') +
      (b.s ? "<p class='ser'>" + esc(b.s) + (b.si != null ? ' · book ' + esc(b.si) : '') + '</p>' : '') +
      "<div class='chips'>" + chips.join('') + '</div><dl>' + rows.join('') + '</dl>';
    var m = det.querySelector.bind(det);
    var rd = m('[data-a=read]');
    rd.textContent = b.kind === 'audio' ? '▶ Listen' : 'Read';
    rd.href = b.kind === 'audio' ? '/listen/' + b.id : '/read/' + b.id;
    m('[data-a=download]').href = '/books/file?id=' + b.id + '&n=0';
    m('[data-a=download]').hidden = b.kind === 'audio' && (b.f || []).length > 1;
    m('[data-a=page]').href = '/book/' + b.id;
    var fb = m('[data-a=finished]'); if (fb) fb.textContent = b.fin ? 'Unmark finished' : 'Mark finished';
  }
  function openDetail(k) {
    var b = byKey[k]; if (!b) return;
    detailB = b; det.hidden = false; document.body.style.overflow = 'hidden';
    info(b);
    window.Books3D.book3d(b3, b, Math.min($('.bkdl', det).clientHeight * 0.78, 500), $('.bkdl', det).clientWidth * 0.62);
    rot = window.Books3D.openAnim(b3);
    $('.bkx', det).focus({ preventScroll: true });
  }
  function closeDetail() { det.hidden = true; document.body.style.overflow = ''; var k = detailB && detailB.k; detailB = null; var el = k && document.querySelector('.bk[data-k="' + k + '"]'); if (el) el.focus({ preventScroll: true }); }
  function step(dir) { if (!detailB) return; var nb = list[list.indexOf(detailB) + dir]; if (nb) openDetail(nb.k); }

  // ---- shared by the book page: the book in 3D, and drag to turn it ----
  window.Books3D.book3d = function (el, b, maxH, maxW) {
    var ar = 0.66, H = Math.max(140, maxH), W = Math.min(H * ar, maxW); H = W / ar;
    var T = clamp((b.p || 320) / 11, 16, 70) * H / 420;
    el.style.width = W + 'px'; el.style.height = H + 'px';
    var f = function (cls, w, h, tr, inner, extra) { return "<div class='f " + cls + "' style='width:" + w + 'px;height:' + h + 'px;transform:' + tr + ';' + (extra || '') + "'>" + (inner || '') + '</div>'; };
    el.innerHTML = f('front', W, H, 'translateZ(' + T / 2 + 'px)', coverHTML(b, W, true)) +
      f('back', W, H, 'rotateY(180deg) translateZ(' + T / 2 + 'px)', '', '--c:' + colour(b)) +
      f('spine', T, H, 'rotateY(-90deg) translateZ(' + W / 2 + 'px)', spineHTML(b, T, H), 'left:' + (W - T) / 2 + 'px') +
      f('pg', T, H, 'rotateY(90deg) translateZ(' + W / 2 + 'px)', '', 'left:' + (W - T) / 2 + 'px') +
      f('pgh', W, T, 'rotateX(90deg) translateZ(' + H / 2 + 'px)', '', 'top:' + (H - T) / 2 + 'px') +
      f('pgh', W, T, 'rotateX(-90deg) translateZ(' + H / 2 + 'px)', '', 'top:' + (H - T) / 2 + 'px');
  };
  var R = { y: 26, x: -8 };
  function turn(el) { el.style.transform = 'rotateX(' + R.x + 'deg) rotateY(' + R.y + 'deg)'; }
  window.Books3D.openAnim = function (el) {
    if (spin) cancelAnimationFrame(spin);
    var t0 = performance.now();
    (function stepA(t) { var k = Math.min(1, (t - t0) / 900), e = 1 - Math.pow(1 - k, 3); R.y = 95 + (26 - 95) * e; R.x = -6 * e; turn(el); spin = k < 1 ? requestAnimationFrame(stepA) : null; })(t0);
    return R;
  };
  window.Books3D.dragTurn = function (area, getEl) {
    var dr = null;
    area.addEventListener('pointerdown', function (e) { if (e.target.closest('button,a,input')) return; dr = { x: e.clientX, y: e.clientY, ry: R.y, rx: R.x }; area.setPointerCapture(e.pointerId); if (spin) cancelAnimationFrame(spin); });
    area.addEventListener('pointermove', function (e) { if (!dr) return; R.y = dr.ry + (e.clientX - dr.x) * 0.5; R.x = clamp(dr.rx - (e.clientY - dr.y) * 0.3, -60, 60); turn(getEl()); });
    area.addEventListener('pointerup', function () { dr = null; });
    area.addEventListener('pointercancel', function () { dr = null; });
  };
  window.Books3D.coverHTML = coverHTML;

  function start(data) {
    books = (data.books || []).concat(data.finished || []);
    books.forEach(function (b) { byKey[b.k] = b; });
    bar();
    var cs = document.createElement('div'); cs.className = 'bkcase'; root.appendChild(cs);
    buildDetail();
    draw();
    cs.addEventListener('click', function (e) {
      var fb = e.target.closest('.fin, .finchk');
      var holder = e.target.closest('[data-k]');
      if (fb && holder) { e.stopPropagation(); if (fb.classList.contains('fin')) e.preventDefault(); setFinished(byKey[holder.dataset.k], fb.classList.contains('finchk') ? fb.checked : !byKey[holder.dataset.k].fin); return; }
      if (e.target.closest('label')) return;
      if (holder) openDetail(holder.dataset.k);
    });
    cs.addEventListener('keydown', function (e) { var el = e.target.closest('.bk'); if (el && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openDetail(el.dataset.k); } });
    document.addEventListener('keydown', function (e) {
      if (det.hidden) return;
      if (e.key === 'Escape') closeDetail(); else if (e.key === 'ArrowRight') step(1); else if (e.key === 'ArrowLeft') step(-1);
    });
    var rt; window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(draw, 200); });
  }
  if (root && root.dataset.mode) {
    var api = AUD ? 'audio' : MODE === 'fics' ? 'fics' : SER ? 'search' : MODE === 'search' ? 'search' : 'shelf';
    root.innerHTML = "<p class='bkload'>Loading…</p>";
    fetch('/api/books?view=' + api, { credentials: 'same-origin' }).then(function (r) { return r.json(); })
      .then(function (d) { root.innerHTML = ''; start(d); })
      .catch(function () { root.innerHTML = "<p class='bkload'>Couldn't load the library.</p>"; });
  }
})();
