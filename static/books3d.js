// Books stand on 3D shelves drawn with CSS (each book a box of faces); Spines ⇄ Covers swaps which face is out.
// Only the shelves near the screen are built (rows are filled as they come into view and emptied when far away),
// so 1,644 books stay light. A book opens the detail view: the book in 3D on the left (drag to turn it), everything
// Calibre knows on the right, ✕ top right, Preview / Add to shelf / Mark for deletion along the bottom.
// On the Bookshelf books can be dragged within and between shelves (mouse: just drag; touch: hold, then drag);
(function () {
  'use strict';
  var root = document.getElementById('books');
  var MODE = root.dataset.mode;               // 'library' | 'shelf'
  var GUEST = root.dataset.guest === '1';
  // ONE FILE FOR BOTH:
  // Books (/books/library), the Bookshelf (/books/shelf) and Audiobooks (/audio, /books/audio) are all this file.
  // Build every new feature here for all of them (test MODE only where a thing truly can't apply); the audiobook
  // view only looks different (body.bk-audio in books3d.css).
  // Audiobooks as a bookcase:
  // it behaves like the library, its covers and details come with the data, and Listen opens the radio
  var AUD = MODE === 'audio', LIB = MODE === 'library' || AUD;
  var LS = 'books3d-' + MODE;
  var pref = {};
  try { pref = JSON.parse(localStorage.getItem(LS) || '{}'); } catch (e) {}
  var view = pref.view || 'covers';   // covers by default
  var sortBy = pref.sort || 'author', filt = pref.filt || 'all', query = '';
  // "Hide sequels": hides books that are in a series and aren't #1 in it
  var hideSeq = !!pref.hseq;
  // "Hide finished" and the Finished reading shelf at the bottom; fin: {key: date} from the data
  // (book_finished.py). Mirrored in the shareable template (its PARITY.md): build changes in both.
  var hideFin = !!pref.hfin, fin = {};
  // AO3 filters: fandom, rating, status, relationship; shown only when some book is a fic (calibre_books.fic)
  var fic = pref.fic || { fandom: '', rating: '', status: '', relationship: '' };
  function isFin(b) { return fin[b.k] || b.fin || ''; }
  // Shelves / List / Series layouts
  var layout = pref.layout || 'shelf';
  // tag filters: show only books with these tags, hide books with those; any number of each
  var tagInc = pref.tinc || [], tagExc = pref.texc || [], tagAll = !!pref.tall, tagIdx = [], tagName = {};
  var preset = pref.preset || '', tagRefresh = function () {};
  // Presets: a kind of book as a group of Only and Hide tags. Each is two patterns over the
  // library's own tags (accents and case folded): every tag matching `on` becomes Only, every tag matching `off`
  // becomes Hide. The tags are read from the books each time, so new tags join a preset by themselves.
  var FIC = "(?<!non)(?<!non-)fiction|^literary$|^fantasy|^science fiction|thriller|romance|^juvenile fiction";
  var PRESETS = [
    { k: 'fantasy', n: 'Fantasy', on: '(?<!science fiction (&|and) )(?<!american science fiction and )fantas|dragon|magic(?!k)|sword|sorcery|arthurian|mythical|unicorn|krynn|pern \\(|valdemar|dragonlance|witches|wizard|fairy tales|fae',
      off: '(?<!juvenile )nonfiction|non-fiction|wicca|occult|magick|new age|spiritual|cooking|self-help|space opera|science fiction(?! (&|and) fantasy)|sci-fi|^sf$|cyberpunk|space' },
      // the shared store tag "Science Fiction & Fantasy" is neither Only nor Hide, since real fantasy carries it too
    { k: 'scifi', n: 'Sci-fi', on: 'science fiction(?! (&|and) fantasy)|sci-fi|^sf$|space opera|cyberpunk|dystopian|time travel|alien|space colon|space exploration|life on other planets|steampunk|alternative history|artificial intelligence|post-apocalyptic|high tech|technological',
      off: '(?<!juvenile )nonfiction|non-fiction|^technology|computers|engineering|ufos' },
    { k: 'romance', n: 'Romance', on: 'romanc|new adult|romantasy|love story|love &|erotic|billionaire',
      off: '(?<!juvenile )nonfiction|non-fiction|self-help|family & relationships' },
    { k: 'cozy', n: 'Cozy', on: '\\bco[sz]y\\b|small town|women sleuths|culinary|feel-?good|slice of life|hopeful|wholesome|gentle|found family|humorous',
      off: 'horror|thriller|crime|war|hard-boiled|military|dark|gothic|psychological|true crime|terroris|espionage|assassin|grimdark|(?<!juvenile )nonfiction|non-fiction' },
    { k: 'action', n: 'Action & adventure', on: 'action|adventure|military|espionage|swashbuck|assassin|war & military|wars & conflicts|special forces|techno-?thriller',
      off: '(?<!juvenile )nonfiction|non-fiction|travel|outdoor|sports|recreation|history$|biography' },
    { k: 'horror', n: 'Horror & thriller', on: 'horror|thriller|suspense|gothic|supernatural|vampire|monster|ghost|psychological|crime|hard-boiled|mystery|detective|police procedural|serial killer|murder|private investigators|noir',
      off: '\\bco[sz]y\\b|true crime|(?<!juvenile )nonfiction|non-fiction|self-help|psychology|religion' },
    { k: 'memoir', n: 'Memoir & biography', on: 'biograph|memoir|autobiograph|diaries|letters|literary figures|personal memoirs',
      off: FIC },
    { k: 'history', n: 'History', on: '\\bhistory\\b|histories|world war|civilization|^ancient$|ancient (history|civili|world|greece|rome|egypt)|ancient & classical|medieval|20th century|19th century|wars & conflicts|middle ages|military history|archaeolog',
      off: FIC + '|historical' },
    { k: 'advice', n: 'Life advice', on: 'self-help|self help|self improvement|personal growth|personal success|motivational|inspiration|success|happiness|mindfulness|meditation|emotions|family & relationships|interpersonal|self-management|mental health|spiritual|buddhis|healing|parenting|communication & social skills|decision-making|personality|applied psychology',
      off: FIC + '|cooking|recipe|poetry|classics|literature|literary|epic|drama|inspirational & religious' },
    { k: 'skills', n: 'Skills', on: 'gardening|crafts|hobbies|outdoor skills|bushcraft|survival|preserving|home & garden|house & home|the home|sustainable living|agriculture|animal husbandry|herbs|how-?to|techniques|methods|programming|computers|computer science|careers|training|camping|hunting|first aid|woodwork|sewing|knitting|reference|professional development|business communication|language arts|mathematics|green lifestyle|homestead',
      off: FIC + '|cook|recipe|beverages|courses & dishes|specific ingredients' },
    { k: 'essays', n: 'Essays & politics', on: 'essays|politic|feminis|gender studies|women\'s studies|social science|sociology|philosophy|public policy|social issues|social themes|literary criticism|cultural & social|social & cultural|anthropology|lgbt|economics|movements|civil rights|african american|radical|activism|criticism',
      off: FIC + '|cook|recipe|self-help' },
    { k: 'cookbooks', n: 'Cookbooks', on: 'cook|recipe|baking|beverages|courses & dishes|specific ingredients|food & drink|canning|natural foods|dairy|vegetarian|vegan|coffee & tea|^beer$|alcoholic|wine|cocktail|diet & nutrition|food science|culinary|baking',
      off: FIC + '|mystery|\\bco[sz]y\\b' }
  ];
  function applyPreset(k, quiet) {
    var p = PRESETS.filter(function (x) { return x.k === k; })[0];
    preset = p ? k : '';
    if (p) {
      var on = new RegExp(p.on, 'i'), off = new RegExp(p.off, 'i');
      tagExc = tagIdx.filter(function (t) { return off.test(t.k); }).map(function (t) { return t.k; });
      tagInc = tagIdx.filter(function (t) { return on.test(t.k) && !off.test(t.k); }).map(function (t) { return t.k; });
      tagAll = false;
    } else if (!quiet) { tagInc = []; tagExc = []; }
    save(); tagRefresh();
    var ps = $('.preset'); if (ps) ps.value = preset;
  }
  var books = [], on = {}, marked = {}, reported = {}, shelves = [], list = [], rows = [], byKey = {};
  var S = 1, io = null, detailB = null;
  var CLOTH = ['#6d1f4f', '#2c4a6b', '#2f5d3a', '#7a4a1d', '#4b2a6b', '#1f5b5b', '#7a1f1f', '#3d3d5c', '#5c4b2a', '#26455c'];

  function $(s, el) { return (el || document).querySelector(s); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fold(s) { return String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
  function hash(s) { var h = 2166136261; s = String(s); for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967296; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function lum(hex) {
    var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || ''); if (!m) return 0.2;
    return (0.2126 * parseInt(m[1], 16) + 0.7152 * parseInt(m[2], 16) + 0.0722 * parseInt(m[3], 16)) / 255;
  }
  function colour(b) { return b.c || CLOTH[Math.floor(hash(b.k) * CLOTH.length)]; }
  function dark(b) { return (b.c ? (b.l != null ? b.l : lum(b.c)) : lum(colour(b))) < 0.55; }
  function surname(b) {
    if (b.as) return b.as.split(/[,&|]/)[0].trim();
    var a = (b.a || [])[0] || ''; var w = a.trim().split(/\s+/); return w[w.length - 1] || '';
  }
  function cvSrc(b, big) { return b.cu || '/books/cover?id=' + b.id + (big ? '&s=l' : ''); }
  // A cover that fails (a busy drive, a restart) used to stay blank until a reload: try it again, twice, a few
  // seconds apart (2026-12-24).
  document.addEventListener('error', function (e) {
    var img = e.target;
    if (!img || img.tagName !== 'IMG' || !img.classList || !img.classList.contains('cv')) return;
    var n = +(img.dataset.retry || 0);
    if (n >= 2) return;
    img.dataset.retry = n + 1;
    setTimeout(function () {
      var s = img.src.replace(/([?&])r=\d+&?/, '$1').replace(/[?&]$/, '');
      img.src = s + (s.indexOf('?') < 0 ? '?' : '&') + 'r=' + (n + 1);
    }, 2500 * (n + 1));
  }, true);
  function authors(b) { return (b.a || []).join(', '); }
  function save() { try { localStorage.setItem(LS, JSON.stringify({ view: view, sort: sortBy, filt: filt, tinc: tagInc, texc: tagExc, tall: tagAll, preset: preset, hseq: hideSeq, hfin: hideFin, fic: fic, layout: layout })); } catch (e) {} }
  // the template's pages carry a CSRF token in <meta name='csrf'>; these pages have none, and send none
  function hdr(h) { var m = document.querySelector('meta[name=csrf]'); if (m) h['X-CSRF-Token'] = m.content; return h; }
  function post(url, data) {
    return fetch(url, { method: 'POST', headers: hdr({ 'Content-Type': 'application/json' }), body: JSON.stringify(data), credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status + ' ' + r.statusText); return r.json(); });
  }
  function toast(msg, bad) {
    var t = document.createElement('div');
    t.textContent = msg;
    t.style.cssText = 'position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:200;background:#000;border:1px solid ' +
      (bad ? 'var(--red)' : 'var(--accent)') + ';padding:8px 14px;font-size:.85rem';
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 5000 : 1800);
  }

  // ---- sizes ----
  function dims(b) {
    var H = (view === 'spines' ? 176 : 182) * S;
    var h = H * (0.84 + 0.16 * hash('h' + b.k));
    var p = b.p || (b.z ? clamp(b.z / ((b.f || [])[0] === 'PDF' ? 9000 : 1700), 90, 1100) : 300 + 200 * hash('p' + b.k));
    var T = clamp(10 + p / 15, 14, 56) * S;
    var ar = clamp(b.ar || 0.66, 0.5, 0.9);
    return { h: h, T: T, W: h * ar, w: view === 'spines' ? T : h * ar };
  }
  function rowH() { return (view === 'spines' ? 214 : 226) * S; }
  function gap() { return view === 'spines' ? 1 : 12 * S; }

  // ---- one spine ----
  function spineTitle(t) { if (t.length > 44 && t.indexOf(':') > 0) t = t.split(':')[0]; return t; }
  function outline(d, o) {
    return [[d, 0], [-d, 0], [0, d], [0, -d], [d, d], [-d, d], [d, -d], [-d, -d]].map(function (x) { return x[0] + 'px ' + x[1] + 'px 0 ' + o; }).join(',');
  }
  function spineHTML(b, T, h) {
    if (b.sp) return "<div class='sp img' style=\"background-image:url('/books/spineimg?f=" + encodeURIComponent(b.sp) + "')\"></div>";
    var dk = dark(b), o = dk ? '#000' : '#fff';
    var t = spineTitle(b.t || ''), au = surname(b);
    var aLen = au ? Math.min(h * 0.26, au.length * T * 0.3 + 10) : 0;
    var L = Math.max(20, h * 0.86 - aLen - 10);
    var n = Math.max(4, t.length);
    var fs1 = Math.min(T * 0.6, L / (n * 0.6));
    var fs2 = Math.min(T * 0.36, (2 * L) / (n * 0.6));
    // never split a word: the longest word has to fit down the spine whole
    var longest = Math.max.apply(null, t.split(/\s+/).map(function (w) { return w.length; }).concat([3]));
    fs2 = Math.min(fs2, L / (longest * 0.66));
    var two = T >= 22 && fs2 > fs1 * 1.15, fs = Math.max(6, two ? fs2 : fs1);
    var as = au ? Math.max(5.5, Math.min(clamp(T * 0.34, 6, 11), (h * 0.26) / (au.length * 0.62))) : 6;
    var d = clamp(fs * 0.085, 0.8, 2.2), da = clamp(as * 0.09, 0.6, 1.4);
    return "<div class='sp " + (dk ? 'dk' : 'lt') + "' style='--c:" + colour(b) + "'><i class='rule'></i>" +
      "<span class='t' style='font-size:" + fs.toFixed(1) + "px;max-height:" + L.toFixed(0) + "px;text-shadow:" + outline(d.toFixed(2), o) + "'>" + esc(t) + "</span>" +
      (au ? "<span class='a' style='font-size:" + as.toFixed(1) + "px;text-shadow:" + outline(da.toFixed(2), o) + "'>" + esc(au) + "</span>" : '') +
      "<i class='rule'></i></div>";
  }
  function genCover(b, W, h, big) {
    var dk = dark(b), o = dk ? '#000' : '#fff', fs = clamp(W / Math.max(5, Math.sqrt((b.t || '').length) * 2.6), 8, big ? 46 : 22);
    return "<div class='cvgen " + (dk ? 'dk' : 'lt') + "' style='--c:" + colour(b) + "'><i class='frame'></i>" +
      "<b style='font-size:" + fs.toFixed(1) + "px;text-shadow:" + outline(clamp(fs * 0.07, 0.8, 2.4).toFixed(2), o) + "'>" + esc(b.t) + "</b>" +
      "<i style='font-size:" + (fs * 0.55).toFixed(1) + "px;text-shadow:" + outline(1, o) + "'>" + esc(authors(b) || b.gd || '') + "</i></div>";
  }
  function coverHTML(b, W, h, big) {
    if (!b.own && MODE === 'shelf' || !b.cv) return genCover(b, W, h, big);
    return "<div class='cvwrap' style='--c:" + colour(b) + "'><img class='cv' alt='' loading='lazy' decoding='async' src='" + cvSrc(b, big) + "'></div>";
  }
  function bookEl(b) {
    var d = dims(b), el = document.createElement('div');
    el.className = 'bk' + (b.own === false ? ' no' : '');
    el.tabIndex = 0;
    el.dataset.k = b.k;
    el.title = b.t + (authors(b) ? ' — ' + authors(b) : '') + (b.own === false ? ' (not in your library)' : '');
    el.style.cssText = 'width:' + d.w.toFixed(1) + 'px;height:' + d.h.toFixed(1) + 'px;--T:' + d.T.toFixed(1) + 'px;--D:' + d.W.toFixed(1) + 'px;--c:' + colour(b);
    var extra = (marked[b.id] ? "<i class='mk' title='Marked for deletion'></i>" : '') +
      (MODE === 'library' && on[b.k] ? "<i class='on' title='On your Bookshelf'></i>" : '') + (b.dn ? "<i class='dn' title='Ticked on a checklist'>✓</i>" : '') +
      (GUEST || b.own === false ? '' : "<button type='button' class='finq" + (isFin(b) ? ' on' : '') + "' title='" + (isFin(b) ? 'Finished ' + esc(isFin(b)) + ' (click to unmark)' : 'Mark finished') + "' aria-label='Finished'>✓</button>");
    if (view === 'spines') {
      el.innerHTML = "<div class='f fr'>" + spineHTML(b, d.T, d.h) + extra + "</div><div class='f tp'></div><div class='f sd'></div>";
      if (b.cv && b.own !== false) el.addEventListener('pointerenter', function () {
        var sd = el.querySelector('.sd'); if (sd && !sd.style.backgroundImage) sd.style.backgroundImage = "url('" + cvSrc(b) + "')";
      }, { once: true });
    } else {
      el.innerHTML = "<div class='f fr'>" + coverHTML(b, d.W, d.h) + extra + "</div><div class='f tp'></div><div class='f sd'>" + spineHTML(b, d.T, d.h) + "</div>";
    }
    return el;
  }

  // ---- what's shown, in what order ----
  var SORTS = {
    // author, then oldest published first, so a series reads in order; undated books go last
    author: function (a, b) { return cmp(fold(a.as || surname(a)), fold(b.as || surname(b))) || (!a.d) - (!b.d) || cmp(a.d || '', b.d || '') || cmp(fold(a.s), fold(b.s)) || (a.si || 0) - (b.si || 0) || cmp(tkey(a), tkey(b)); },
    title: function (a, b) { return cmp(tkey(a), tkey(b)); },
    series: function (a, b) { return (!a.s) - (!b.s) || cmp(fold(a.s), fold(b.s)) || (a.si || 0) - (b.si || 0) || SORTS.author(a, b); },
    added: function (a, b) { return cmp(b.ad || '', a.ad || '') || SORTS.author(a, b); },
    date: function (a, b) { return cmp(b.d || '', a.d || '') || SORTS.author(a, b); },
    rating: function (a, b) { return (b.r || 0) - (a.r || 0) || SORTS.author(a, b); },
    pages: function (a, b) { return (b.p || 0) - (a.p || 0) || SORTS.author(a, b); },
    shelves: function (a, b) { return SORTS.author(a, b); },   // Author by shelf: draw() splits it into shelves
    // Random: a fresh shuffle each time it's picked or the page opens, steady while you search
    random: function (a, b) { return hash(shuffleSeed + a.k) - hash(shuffleSeed + b.k); }
  };
  var shuffleSeed = String(Math.random());
  // Author by shelf: every author with more than 3 books gets a shelf of their own
  var AUTHOR_MIN = 4;
  function firstAuthor(b) { return (b.a || [])[0] || 'Unknown'; }
  function cmp(a, b) { return a < b ? -1 : a > b ? 1 : 0; }
  function tkey(b) { return fold(b.t).replace(/^(the|a|an) /, ''); }
  function label(b) {
    switch (sortBy) {
      case 'title': return (tkey(b)[0] || '').toUpperCase();
      case 'series': return b.s || 'No series';
      case 'added': return b.ad || '';
      case 'date': return (b.d || '').slice(0, 4) || 'Undated';
      case 'rating': return b.r ? '★' + b.r : 'Unrated';
      case 'pages': return AUD ? (b.h ? b.h + ' h' : '') : b.p ? b.p + ' pages' : '';
      case 'random': return '';
      default: return surname(b);
    }
  }
  var descHits = {}, descSeq = 0;
  function descSearch(qq) {   // Calibre descriptions live on the server; ask it, then redraw with its hits
    if (AUD || !qq) return;
    var my = ++descSeq;
    fetch('/books/descsearch?q=' + encodeURIComponent(qq), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (ks) {
        if (my !== descSeq || qq !== query) return;
        var add = ks.filter(function (k) { return byKey[k] && !descHits[k]; });
        if (!add.length) return;
        add.forEach(function (k) { descHits[k] = 1; });
        draw();
      }).catch(function () {});
  }
  function cols() { var seen = {}; books.forEach(function (b) { if (b.col) seen[b.col] = 1; }); return Object.keys(seen).sort(); }
  function matches(b) {
    if (hideFin && isFin(b)) return false;
    var fx = b.fic;
    if (fic.fandom && !(fx && fx.fd.some(function (v) { return fold(v) === fold(fic.fandom); }))) return false;
    if (fic.relationship && !(fx && fx.rel.some(function (v) { return fold(v) === fold(fic.relationship); }))) return false;
    if (fic.rating && !(fx && fold(fx.rt) === fold(fic.rating))) return false;
    if (fic.status && !(fx && fold(fx.st) === fold(fic.status))) return false;
    if (hideSeq && b.s && b.si != null && b.si !== '' && +b.si !== 1) return false;
    if (query) {
      // books the server searches them (/books/descsearch) and its hits count as matches too
      var hay = b._hay || (b._hay = fold([b.t, authors(b), b.s, (b.g || []).join(' '), b.gd || '', b.nar || '', b.col || '',
        (b.desc || '').replace(/<[^>]+>/g, ' ')].join(' ')));
      var words = query.split(/\s+/), ok = true;
      for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) { ok = false; break; }
      if (!ok && !descHits[b.k]) return false;
    }
    if (tagInc.length || tagExc.length) {
      var tg = b._tg || (b._tg = (b.g || []).map(function (t) { return fold(t).trim(); }));
      for (var j = 0; j < tagExc.length; j++) if (tg.indexOf(tagExc[j]) >= 0) return false;
      if (tagInc.length) {
        var hit = 0;
        for (var k = 0; k < tagInc.length; k++) if (tg.indexOf(tagInc[k]) >= 0) hit++;
        if (tagAll ? hit < tagInc.length : !hit) return false;
      }
    }
    switch (filt) {
      case 'shelf': return !!on[b.k];
      case 'notshelf': return !on[b.k];
      case 'marked': return !!marked[b.id];
      case 'epub': return (b.f || []).indexOf('EPUB') >= 0;
      case 'pdf': return (b.f || []).indexOf('PDF') >= 0;
      case 'series': return !!b.s;
      case 'fics': return !!b.fic;
      case 'reported': return !!reported[b.id];
      case 'owned': return b.own !== false;
      case 'missing': return b.own === false;
      case 'read': return !!b.dn;
      case (filt.slice(0, 2) === 'c:' ? filt : '\u0000'): return b.col === filt.slice(2);
      default: return true;
    }
  }

  // ---- shelves: pack books into rows, fill the rows near the screen ----
  function pack(items, width) {
    var out = [], cur = [], x = 0, g = gap();
    items.forEach(function (b) {
      var w = dims(b).w + g;
      if (cur.length && x + w > width) { out.push(cur); cur = []; x = 0; }
      cur.push(b); x += w;
    });
    if (cur.length) out.push(cur);
    return out;
  }
  function rowEl(items, sec) {
    var r = document.createElement('div');
    r.className = 'row';
    r.style.height = rowH() + 'px';
    r._items = items;
    r._sec = sec;
    r.innerHTML = "<div class='books'></div><div class='plank'></div>" +
      (LIB && items.length && (!sec || sec === 'rest') ? "<div class='lbl'>" + esc(label(items[0]) + (label(items[items.length - 1]) !== label(items[0]) ? ' – ' + label(items[items.length - 1]) : '')) + '</div>' : '');
    rows.push(r);
    io.observe(r);
    return r;
  }
  function fill(r) {
    if (r._full) return;
    r._full = true;
    var box = r.firstChild, frag = document.createDocumentFragment();
    r._items.forEach(function (b) { frag.appendChild(bookEl(b)); });
    box.appendChild(frag);
  }
  function empty(r) { if (!r._full) return; r._full = false; r.firstChild.innerHTML = ''; }
  function caseWidth() { return Math.max(200, $('.bkcase').clientWidth - parseFloat(getComputedStyle($('.bkcase')).paddingLeft) * 2 - 20 - 28); }

  function draw() {
    var cs = $('.bkcase'), keepY = window.scrollY;
    if (io) io.disconnect();
    io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) fill(e.target); else empty(e.target); });
    }, { rootMargin: '900px 0px' });
    rows = [];
    cs.className = 'bkcase ' + view;
    cs.innerHTML = '';
    var width = caseWidth(), shown = 0, total = 0;
    if (layout === 'list' || layout === 'series') { drawAlt(cs, width); window.scrollTo(0, keepY); return; }
    if (LIB) {
      list = books.filter(matches).sort(SORTS[sortBy]);
      shown = list.length; total = books.length;
      var finL = list.filter(isFin).sort(byFin);
      list = list.filter(function (b) { return !isFin(b); });
      var frag = document.createDocumentFragment();
      if (sortBy === 'shelves') {
        var groups = {}, order = [], rest = [];
        // by the first author's own surname: Calibre's author-sort field is unreliable in this library
        var lastName = function (name) {
          var w = fold(name).replace(/[,.]/g, ' ').trim().split(/\s+/).filter(function (x) { return !/^(jr|sr|ii|iii|phd|md)$/.test(x); });
          var l = (w[w.length - 1] || '').replace(/[^a-z0-9]/g, '');
          return /^[a-z]/.test(l) ? l : '~' + l;   // names without a letter go last, on "#, misc"
        };
        list.forEach(function (b) { var a = fold(firstAuthor(b)); if (!groups[a]) { groups[a] = []; order.push(a); } groups[a].push(b); });
        order.sort(function (x, y) { return cmp(lastName(x) + ' ' + x, lastName(y) + ' ' + y); });
        var shelfSec = function (key, name, items, note) {
          var sec = document.createElement('section');
          sec.className = 'bksec';
          sec.innerHTML = '<h2>' + esc(name) + ' <small>' + items.length + ' ' + note + '</small></h2>';
          pack(items, width).forEach(function (r) { sec.appendChild(rowEl(r, key)); });
          frag.appendChild(sec);
        };
        // authors with 3 or fewer books share a "<letter>, misc" shelf after that letter's own shelves
        var letter = null;
        var flush = function () { if (rest.length) shelfSec('rest', letter + ', misc', rest, 'books by authors with 3 or fewer'); rest = []; };
        order.forEach(function (a) {
          var g = groups[a], L = /^[a-z]/.test(lastName(a)) ? lastName(a)[0].toUpperCase() : '#';
          if (L !== letter) { flush(); letter = L; }
          if (g.length >= AUTHOR_MIN) shelfSec('a', firstAuthor(g[0]), g, 'books');
          else rest = rest.concat(g);   // (misc shelves keep this author order too)
        });
        flush();
      } else pack(list, width).forEach(function (items) { frag.appendChild(rowEl(items, null)); });
      if (finL.length) frag.appendChild(finShelf(finL, width));
      list = list.concat(finL);
      if (!list.length) cs.innerHTML = "<p class='bkload'>No books match.</p>";
      cs.appendChild(frag);
    } else {
      list = [];
      var finS = [];
      shelves.forEach(function (sh) {
        total += sh.books.length;
        var vis = sh.books.filter(matches);
        finS = finS.concat(vis.filter(isFin));
        vis = vis.filter(function (b) { return !isFin(b); });
        if (!vis.length && (query || filt !== 'all' || hideSeq || tagInc.length || tagExc.length)) return;
        shown += vis.length;
        list = list.concat(vis);
        var sec = document.createElement('section');
        sec.className = 'bksec';
        sec.dataset.key = sh.key;
        var own = sh.books.filter(function (b) { return b.own !== false; }).length;
        sec.innerHTML = '<h2>' + esc(sh.name) + ' <small>' + sh.books.length + (sh.garden ? ' from a list · ' + own + ' in your library' : '') + '</small></h2>';
        var rs = pack(vis, width);
        if (!rs.length) rs = [[]];
        rs.forEach(function (items) { sec.appendChild(rowEl(items, sh.key)); });
        if (!vis.length) sec.insertAdjacentHTML('beforeend', "<p class='empty'>" + (sh.key === 'added' ? 'Nothing here yet. Open a book on the Books tab and press Add to shelf.' : 'Empty.') + '</p>');
        cs.appendChild(sec);
      });
      if (finS.length) { finS.sort(byFin); list = list.concat(finS); shown += finS.length; cs.appendChild(finShelf(finS, width)); }
    }
    $('.count').textContent = (shown === total ? total : shown + ' of ' + total) + ' books';
    window.scrollTo(0, keepY);
  }

  // ---- List and Series layouts ----
  function allBooks() {
    if (LIB) return books;
    var seen = {}, out = [];
    shelves.forEach(function (sh) { sh.books.forEach(function (b) { if (!seen[b.k]) { seen[b.k] = 1; out.push(b); } }); });
    return out;
  }
  function drawAlt(cs, width) {
    var all = allBooks(), vis = all.filter(matches).sort(LIB && SORTS[sortBy] && sortBy !== 'shelves' ? SORTS[sortBy] : SORTS.author);
    var finL = vis.filter(isFin).sort(byFin), rest = vis.filter(function (b) { return !isFin(b); });
    var frag = document.createDocumentFragment(), n = vis.length;
    if (layout === 'list') {
      list = rest.concat(finL);
      if (rest.length) frag.appendChild(listTable(rest, AUD ? 'Audiobooks' : 'Books'));
      if (finL.length) frag.appendChild(listTable(finL, 'Finished reading'));
    } else {
      var groups = {}, order = [];
      rest.forEach(function (b) { if (!b.s) return; if (!groups[b.s]) { groups[b.s] = []; order.push(b.s); } groups[b.s].push(b); });
      order.sort(function (x, y) { return cmp(fold(x).replace(/^(the|a|an) /, ''), fold(y).replace(/^(the|a|an) /, '')); });
      list = [];
      order.forEach(function (sname) {
        var g = groups[sname].sort(function (a, c) { return (a.si || 0) - (c.si || 0) || SORTS.title(a, c); });
        list = list.concat(g);
        var sec = document.createElement('section');
        sec.className = 'bksec';
        sec.innerHTML = '<h2>' + esc(sname) + ' <small>' + g.length + (g.length === 1 ? ' book' : ' books') + (authors(g[0]) ? ' · ' + esc(firstAuthor(g[0])) : '') + '</small></h2>';
        pack(g, width).forEach(function (r) { sec.appendChild(rowEl(r, 's')); });
        frag.appendChild(sec);
      });
      var finSer = finL.filter(function (b) { return b.s; });
      if (finSer.length) frag.appendChild(finShelf(finSer, width));
      list = list.concat(finSer);
      n = list.length;
    }
    if (!list.length) cs.innerHTML = "<p class='bkload'>" + (layout === 'series' ? 'No series match.' : 'No books match.') + '</p>';
    cs.appendChild(frag);
    $('.count').textContent = (n === all.length ? all.length : n + ' of ' + all.length) + (layout === 'series' ? ' books in a series' : ' books');
  }
  function listTable(items, title) {
    var sec = document.createElement('section'), fics = items.some(function (b) { return b.fic; });
    sec.className = 'bksec bklist';
    var num = function (v) { return v == null || v === '' ? '' : (+v % 1 ? v : Math.round(v)); };
    sec.innerHTML = '<h2>' + esc(title) + ' <small>' + items.length + '</small></h2><div class="bklwrap"><table><thead><tr><th>Title</th><th>Author</th><th>Series</th><th>' +
      (AUD ? 'Hours' : 'Published') + '</th>' + (fics ? '<th>Fandom</th><th>Status</th>' : '') + '<th>Finished</th></tr></thead><tbody>' +
      items.map(function (b) {
        var f = b.fic || {};
        return "<tr tabindex='0' data-k='" + esc(b.k) + "'><td>" + esc(b.t) + '</td><td>' + esc(authors(b)) + '</td><td>' +
          esc(b.s ? b.s + (b.si != null ? ' #' + num(b.si) : '') : '') + '</td><td>' + esc(AUD ? (b.h || '') : (b.d || '')) + '</td>' +
          (fics ? '<td>' + esc((f.fd || []).join(', ')) + '</td><td>' + esc(f.st || '') + '</td>' : '') + '<td>' + esc(isFin(b)) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    var open = function (e) { var tr = e.target.closest('tr[data-k]'); if (tr) openDetail(tr.dataset.k); };
    sec.addEventListener('click', open);
    sec.addEventListener('keydown', function (e) { if (e.key === 'Enter') open(e); });
    return sec;
  }
  // the Finished reading shelf: last, newest finished first
  function byFin(a, b) { return cmp(isFin(b), isFin(a)) || SORTS.author(a, b); }
  function finShelf(items, width) {
    var sec = document.createElement('section');
    sec.className = 'bksec bkfin';
    sec.innerHTML = '<h2>Finished reading <small>' + items.length + ' finished, newest first</small></h2>';
    pack(items, width).forEach(function (r) { sec.appendChild(rowEl(r, '__fin')); });
    return sec;
  }
  function setFinished(b, want) {
    return post('/books/finished', { k: b.k, on: want, title: b.t }).then(function (r) {
      if (r.finished) fin[b.k] = r.finished; else delete fin[b.k];
      b.fin = r.finished || '';
      toast(want ? 'Finished: on the Finished reading shelf now' : 'Unmarked finished');
      if (detailB === b) { menu(b); info(b, AUD ? null : undefined); if (b.id && !AUD) fetch('/books/info?id=' + b.id).then(function (x) { return x.json(); }).then(function (x) { if (detailB === b) info(b, x); }); }
      draw();
    }).catch(function (e) { toast('Not saved: ' + e.message, true); });
  }
  function refreshBook(k) {   // redraw one book where it stands (a mark or a shelf dot changed)
    rows.forEach(function (r) {
      if (!r._full) return;
      var el = r.querySelector('.bk[data-k="' + k + '"]');
      if (el) el.replaceWith(bookEl(byKey[k]));
    });
  }

  function addBooks(btn, input) {
    btn.onclick = function () { input.click(); };
    input.onchange = function () {
      var files = [].slice.call(input.files), i = 0, ok = 0, dups = [];
      if (!files.length) return;
      btn.disabled = true;
      btn.textContent = 'Checking ' + files.length + ' names…';
      // duplicates go no further, by file name alone
      post('/books/dupcheck', { names: files.map(function (f) { return f.name; }) }).catch(function () { return {}; }).then(function (d) {
        files = files.filter(function (f) { if (d && d[f.name]) { dups.push(f.name + ' = ' + d[f.name]); return false; } return true; });
        if (dups.length) toast('Skipped ' + dups.length + ' already in your library: ' + dups.slice(0, 6).join('; ') + (dups.length > 6 ? '; …' : ''));
        next();
      });
      function next() {
        if (i >= files.length) {
          input.value = ''; btn.disabled = false; btn.textContent = 'Add books';
          if (!ok) return toast(dups.length ? 'Nothing new: all ' + dups.length + ' were already in your library' : 'Nothing uploaded', !dups.length);
          return post('/books/import', {}).then(function () {
            toast(ok + ' uploaded. Importing into Calibre: they appear here in a few minutes (log: Book-Imports).');
          }).catch(function (e) { toast('Uploaded, but the import did not start: ' + e.message, true); });
        }
        var f = files[i++];
        btn.textContent = 'Uploading ' + i + ' of ' + files.length + '…';
        fetch('/books/upload', { method: 'POST', credentials: 'same-origin', body: f,
          headers: hdr({ 'X-Filename': encodeURIComponent(f.name), 'Content-Type': 'application/octet-stream' }) })
          .then(function (r) { if (!r.ok) return r.text().then(function (t) { throw new Error(t || r.status); }); ok++; })
          .catch(function (e) { toast(f.name + ': ' + e.message, true); })
          .then(next);
      }
    };
  }

  // ---- the toolbar ----
  function bar() {
    var b = document.createElement('div');
    b.className = 'bkbar';
    var lib = LIB;
    b.innerHTML = '<h1>' + (AUD ? 'Audiobooks' : lib ? 'Books' : 'Bookshelf') + "</h1><span class='count'></span>" +
      "<input type='search' placeholder='Search title, author, series, tag, description' aria-label='Search'>" +
      (lib ? "<select class='sort' aria-label='Sort'><option value='author'>By author, oldest first</option><option value='title'>By title</option>" +
        "<option value='series'>By series</option><option value='added'>Recently added</option><option value='date'>Newest published</option>" +
        "<option value='rating'>Highest rated</option><option value='pages'>Longest</option><option value='shelves'>Author by shelf</option><option value='random'>Random</option></select>" : '') +
      "<select class='filt' aria-label='Show'>" + (AUD
        ? "<option value='all'>All audiobooks</option>" + cols().map(function (c) { return "<option value='c:" + esc(c) + "'>" + esc(c) + '</option>'; }).join('')
        : lib
        ? "<option value='all'>All books</option>" + (GUEST ? '' : "<option value='shelf'>On my Bookshelf</option><option value='notshelf'>Not on my Bookshelf</option>" +
          "<option value='marked'>Marked for deletion</option>") + "<option value='series'>In a series</option><option value='fics'>Fan fiction (AO3)</option><option value='reported'>Issue reported</option><option value='epub'>EPUB</option><option value='pdf'>PDF</option>"
        : "<option value='all'>Every book</option><option value='owned'>In my library</option><option value='missing'>Not in my library</option>" +
          "<option value='read'>Ticked on a checklist</option><option value='fics'>Fan fiction (AO3)</option><option value='marked'>Marked for deletion</option>") + '</select>' +
      "<select class='preset' aria-label='Kind of book'><option value=''>Every kind</option>" +
        PRESETS.map(function (p) { return "<option value='" + p.k + "'>" + esc(p.n) + '</option>'; }).join('') + '</select>' +
      "<span class='tagdd'><button type='button' class='tagbtn' aria-haspopup='true' aria-expanded='false'>Tags</button></span>" +
      ficSelects() +
      "<button type='button' class='hseq' aria-pressed='false' title='Hide books in a series that are not #1'>Hide sequels</button>" +
      "<button type='button' class='hfin' aria-pressed='false' title='Hide books marked finished'>Hide finished</button>" +
      "<span class='seg' role='group' aria-label='View'><button type='button' data-v='spines'>Spines</button><button type='button' data-v='covers'>Covers</button></span>" +
      "<span class='seg lseg' role='group' aria-label='Layout'><button type='button' data-l='shelf'>Shelves</button><button type='button' data-l='list'>List</button><button type='button' data-l='series'>Series</button></span>" +
      (MODE === 'library' && !GUEST ? "<button type='button' class='addbk' title='Upload ebooks into Calibre (metadata is fetched for them)'>Add books</button><input type='file' class='addfile' multiple hidden accept='.epub,.pdf,.mobi,.azw3,.azw,.fb2,.cbz,.djvu,.kepub'>" : '');
    root.appendChild(b);
    var ab = $('.addbk', b); if (ab) addBooks(ab, $('.addfile', b));
    var s = $('.sort', b); if (s) { s.value = sortBy; s.onchange = function () { sortBy = s.value; if (sortBy === 'random') shuffleSeed = String(Math.random()); save(); draw(); }; }
    var hs = $('.hseq', b); hs.setAttribute('aria-pressed', hideSeq ? 'true' : 'false');
    hs.onclick = function () { hideSeq = !hideSeq; hs.setAttribute('aria-pressed', hideSeq ? 'true' : 'false'); save(); draw(); };
    var hf = $('.hfin', b); hf.setAttribute('aria-pressed', hideFin ? 'true' : 'false');
    hf.onclick = function () { hideFin = !hideFin; hf.setAttribute('aria-pressed', hideFin ? 'true' : 'false'); save(); draw(); };
    b.querySelectorAll('.ficf select').forEach(function (x) { x.onchange = function () { fic[x.dataset.f] = x.value; save(); window.scrollTo(0, 0); draw(); }; });
    var f = $('.filt', b); f.value = filt; if (f.value !== filt) { filt = 'all'; f.value = 'all'; }
    f.onchange = function () { filt = f.value; save(); draw(); };
    tagUI($('.tagdd', b));
    var ps = $('.preset', b); ps.value = preset;
    ps.onchange = function () { applyPreset(ps.value); window.scrollTo(0, 0); draw(); };
    var q = $('input', b), qt;
    q.oninput = function () { clearTimeout(qt); qt = setTimeout(function () { query = fold(q.value.trim()); descHits = {}; window.scrollTo(0, 0); draw(); descSearch(query); }, 180); };
    function seg() { b.querySelectorAll('.seg:not(.tseg):not(.lseg) button').forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.v === view ? 'true' : 'false'); }); }
    b.querySelectorAll('.seg:not(.tseg):not(.lseg) button').forEach(function (x) { x.onclick = function () { view = x.dataset.v; save(); seg(); draw(); }; });
    seg();
    function lseg() { b.querySelectorAll('.lseg button').forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.l === layout ? 'true' : 'false'); }); }
    b.querySelectorAll('.lseg button').forEach(function (x) { x.onclick = function () { layout = x.dataset.l; save(); lseg(); window.scrollTo(0, 0); draw(); }; });
    lseg();
    if (!lib) root.insertAdjacentHTML('beforeend', "<p class='bkhint'>Drag a book to move it, within a shelf or to another one (on a phone, hold it a moment first). Dashed books aren't in your library yet.</p>");
  }

  // the AO3 filters, only when the shelf holds fics
  function ficSelects() {
    var all = LIB ? books : [].concat.apply([], shelves.map(function (sh) { return sh.books; }));
    var fics = all.filter(function (x) { return x.fic; });
    if (!fics.length) { fic = { fandom: '', rating: '', status: '', relationship: '' }; return ''; }
    var uniq = function (f) { var seen = {}; fics.forEach(function (x) { [].concat(f(x.fic) || []).forEach(function (v) { if (v) seen[v] = 1; }); }); return Object.keys(seen).sort(); };
    var sel = function (k, label, vals) {
      return "<select data-f='" + k + "' aria-label='" + label + "'><option value=''>" + esc(label) + '</option>' +
        vals.map(function (v) { return "<option value='" + esc(v) + "'" + (v === fic[k] ? ' selected' : '') + '>' + esc(v) + '</option>'; }).join('') + '</select>';
    };
    return "<span class='ficf'>" + sel('fandom', 'Every fandom', uniq(function (f) { return f.fd; })) + sel('rating', 'Any rating', uniq(function (f) { return f.rt; })) +
      sel('status', 'Complete or not', uniq(function (f) { return f.st; })) + sel('relationship', 'Any relationship', uniq(function (f) { return f.rel; })) + '</span>';
  }

  // ---- the Tags dropdown: per tag, Only (show only books with it) or Hide (hide books with it) ----
  function buildTags(all) {
    var n = {}, spell = {};
    all.forEach(function (b) {
      (b.g || []).forEach(function (t) {
        var k = fold(t).trim(); if (!k) return;
        n[k] = (n[k] || 0) + 1;
        (spell[k] = spell[k] || {})[t] = (spell[k][t] || 0) + 1;
      });
    });
    tagIdx = Object.keys(n).map(function (k) {
      var sp = spell[k], best = Object.keys(sp).sort(function (a, c) { return sp[c] - sp[a]; })[0];
      tagName[k] = best;
      return { k: k, n: n[k] };
    }).sort(function (a, c) { return c.n - a.n || cmp(a.k, c.k); });
    tagInc = tagInc.filter(function (k) { return n[k]; });
    tagExc = tagExc.filter(function (k) { return n[k]; });
    if (preset) applyPreset(preset, true);   // the books' tags may have changed since it was picked
  }
  function tagUI(wrap) {
    var btn = $('.tagbtn', wrap), pan = document.createElement('div'), tq = '';
    pan.className = 'tagpan'; pan.hidden = true;
    pan.innerHTML = "<div class='tagtop'><input type='search' placeholder='Find a tag' aria-label='Find a tag'>" +
      "<button type='button' class='tagclear'>Clear</button></div>" +
      "<div class='tagmode'>Show books with <span class='seg tseg'><button type='button' data-m='any'>any</button><button type='button' data-m='all'>all</button></span> of the Only tags</div>" +
      "<div class='tagon'></div><div class='taglist' role='list'></div>";
    wrap.appendChild(pan);
    var tin = $('input', pan), list = $('.taglist', pan), onEl = $('.tagon', pan);
    function btnLabel() {
      var bits = [];
      if (tagInc.length) bits.push(tagInc.length + ' only');
      if (tagExc.length) bits.push(tagExc.length + ' hidden');
      btn.textContent = 'Tags' + (bits.length ? ' · ' + bits.join(', ') : '') + ' ▾';
      btn.classList.toggle('active', !!bits.length);
    }
    function state(k) { return tagInc.indexOf(k) >= 0 ? 'inc' : tagExc.indexOf(k) >= 0 ? 'exc' : ''; }
    function set(k, st) {
      tagInc = tagInc.filter(function (x) { return x !== k; });
      tagExc = tagExc.filter(function (x) { return x !== k; });
      if (st === 'inc') tagInc.push(k); else if (st === 'exc') tagExc.push(k);
      unPreset(); save(); btnLabel(); paint(); window.scrollTo(0, 0); draw();
    }
    function row(t) {
      var st = state(t.k);
      return "<div class='tagrow " + st + "' role='listitem' data-k='" + esc(t.k) + "'><span class='tn'>" + esc(tagName[t.k]) +
        " <small>" + t.n + "</small></span><button type='button' data-s='inc' aria-pressed='" + (st === 'inc') + "'>Only</button>" +
        "<button type='button' data-s='exc' aria-pressed='" + (st === 'exc') + "'>Hide</button></div>";
    }
    function paint() {
      pan.querySelectorAll('.tagmode button').forEach(function (x) { x.setAttribute('aria-pressed', (x.dataset.m === 'all') === tagAll ? 'true' : 'false'); });
      $('.tagmode', pan).style.display = tagInc.length > 1 ? '' : 'none';
      var act = tagInc.concat(tagExc);
      onEl.innerHTML = act.map(function (k) {
        return "<button type='button' class='chip " + state(k) + "' data-k='" + esc(k) + "' title='Remove'>" +
          (state(k) === 'inc' ? 'Only: ' : 'Hide: ') + esc(tagName[k] || k) + ' ✕</button>';
      }).join('');
      var m = tq ? tagIdx.filter(function (t) { return t.k.indexOf(tq) >= 0; }) : tagIdx;
      list.innerHTML = m.slice(0, 250).map(row).join('') +
        (m.length > 250 ? "<p class='tagmore'>" + (m.length - 250) + ' more: type to find them</p>' : '') +
        (!m.length ? "<p class='tagmore'>No tag matches.</p>" : '');
    }
    list.addEventListener('click', function (e) {
      var x = e.target.closest('button'); if (!x) return;
      var k = x.closest('.tagrow').dataset.k;
      set(k, state(k) === x.dataset.s ? '' : x.dataset.s);
    });
    onEl.addEventListener('click', function (e) { var x = e.target.closest('.chip'); if (x) set(x.dataset.k, ''); });
    pan.querySelectorAll('.tagmode button').forEach(function (x) {
      x.onclick = function () { tagAll = x.dataset.m === 'all'; save(); paint(); draw(); };
    });
    function unPreset() { preset = ''; var ps = $('.preset'); if (ps) ps.value = ''; }
    tagRefresh = function () { btnLabel(); if (!pan.hidden) paint(); };
    $('.tagclear', pan).onclick = function () { tagInc = []; tagExc = []; unPreset(); save(); btnLabel(); paint(); draw(); };
    var tt; tin.oninput = function () { clearTimeout(tt); tt = setTimeout(function () { tq = fold(tin.value.trim()); paint(); }, 120); };
    function open(v) { pan.hidden = !v; btn.setAttribute('aria-expanded', v ? 'true' : 'false'); if (v) { paint(); tin.focus(); } }
    btn.onclick = function () { open(pan.hidden); };
    document.addEventListener('pointerdown', function (e) { if (!pan.hidden && !wrap.contains(e.target)) open(false); });
    pan.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.stopPropagation(); open(false); btn.focus(); } });
    btnLabel();
  }

  // ---- the open book ----
  var det, b3, rot = { y: 26, x: -8 }, spin = null;
  function buildDetail() {
    det = document.createElement('div');
    det.className = 'bkdet';
    det.hidden = true;
    det.setAttribute('role', 'dialog');
    det.setAttribute('aria-modal', 'true');
    det.innerHTML = "<button type='button' class='bkx' aria-label='Close'>✕</button><div class='bkdl'><div class='b3'></div><div class='hint'>Drag to turn the book</div></div>" +
      "<div class='bkdr'></div><div class='bkmenu'><button type='button' class='primary' data-a='preview'>Preview</button>" +
      "<button type='button' data-a='shelf'>Add to shelf</button><button type='button' data-a='openshelf' hidden>Open in shelf</button><button type='button' class='danger' data-a='mark'>Mark for deletion</button><button type='button' data-a='finished'>Mark finished</button><button type='button' data-a='edit'>Edit</button><button type='button' data-a='report'>Report issue</button><button type='button' class='dlbig' data-a='download'>⬇ Download</button></div>";
    document.body.appendChild(det);
    b3 = $('.b3', det);
    $('.bkx', det).onclick = closeDetail;
    det.querySelectorAll('.bkmenu button').forEach(function (x) { x.onclick = function () { act(x.dataset.a); }; });
    $('.bkdr', det).addEventListener('click', function (e) {
      var x = e.target.closest('.bkreps button'), b = detailB; if (!x || !b) return;
      post('/books/report', { id: b.id, resolve: +x.dataset.n }).then(function (list) { toast('Marked resolved'); afterReports(b, list || []); })
        .catch(function (err) { toast('Not saved: ' + err.message, true); });
    });
    // drag to turn
    var dl = $('.bkdl', det), dragging = null;
    dl.addEventListener('pointerdown', function (e) { dragging = { x: e.clientX, y: e.clientY, ry: rot.y, rx: rot.x }; dl.setPointerCapture(e.pointerId); stopSpin(); });
    dl.addEventListener('pointermove', function (e) {
      if (!dragging) return;
      rot.y = dragging.ry + (e.clientX - dragging.x) * 0.5;
      rot.x = clamp(dragging.rx - (e.clientY - dragging.y) * 0.3, -60, 60);
      turn();
    });
    dl.addEventListener('pointerup', function () { dragging = null; });
    dl.addEventListener('pointercancel', function () { dragging = null; });
  }
  function turn() { b3.style.transform = 'rotateX(' + rot.x + 'deg) rotateY(' + rot.y + 'deg)'; }
  function stopSpin() { if (spin) cancelAnimationFrame(spin); spin = null; }
  function openAnim() {   // off the shelf spine-first, then round to the cover
    stopSpin();
    var t0 = performance.now(), from = 95, to = 26;
    function step(t) {
      var k = Math.min(1, (t - t0) / 900), e = 1 - Math.pow(1 - k, 3);
      rot.y = from + (to - from) * e; rot.x = -6 * e; turn();
      if (k < 1) spin = requestAnimationFrame(step); else spin = null;
    }
    spin = requestAnimationFrame(step);
  }
  function book3d(b) {
    var dl = $('.bkdl', det), maxH = Math.min(dl.clientHeight * 0.78, 500), ar = clamp(b.ar || 0.66, 0.5, 0.9);
    var H = Math.max(140, maxH), W = Math.min(H * ar, dl.clientWidth * 0.62);
    H = W / ar;
    var p = b.p || 320, T = clamp(p / 11, 16, 70) * H / 420;
    b3.style.width = W + 'px'; b3.style.height = H + 'px';
    var f = function (cls, w, h, tr, inner, extra) {
      return "<div class='f " + cls + "' style='width:" + w + 'px;height:' + h + 'px;transform:' + tr + ';' + (extra || '') + "'>" + (inner || '') + '</div>';
    };
    var spineOnly = Object.assign({}, b);
    b3.innerHTML =
      f('front', W, H, 'translateZ(' + T / 2 + 'px)', coverHTML(b, W, H, true)) +
      f('back', W, H, 'rotateY(180deg) translateZ(' + T / 2 + 'px)', '', '--c:' + colour(b)) +
      f('spine', T, H, 'rotateY(-90deg) translateZ(' + W / 2 + 'px)', spineHTML(spineOnly, T, H), 'left:' + (W - T) / 2 + 'px') +
      f('pg', T, H, 'rotateY(90deg) translateZ(' + W / 2 + 'px)', '', 'left:' + (W - T) / 2 + 'px') +
      f('pgh', W, T, 'rotateX(90deg) translateZ(' + H / 2 + 'px)', '', 'top:' + (H - T) / 2 + 'px') +
      f('pgh', W, T, 'rotateX(-90deg) translateZ(' + H / 2 + 'px)', '', 'top:' + (H - T) / 2 + 'px');
    // the big cover appears once loaded; until then the shelf's small copy stands in
    var img = $('.front img', b3);
    if (img) { var lo = cvSrc(b); var hi = img.src; img.src = lo; var pre = new Image(); pre.onload = function () { img.src = hi; }; pre.src = hi; }
  }
  function size(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }
  function stars(r) { var s = ''; for (var i = 1; i <= 5; i++) s += r >= i ? '★' : r >= i - 0.5 ? '⯪' : '☆'; return s; }
  function idLink(t, v) {
    var u = { isbn: 'https://openlibrary.org/isbn/' + v, goodreads: 'https://www.goodreads.com/book/show/' + v, amazon: 'https://www.amazon.com/dp/' + v,
      asin: 'https://www.amazon.com/dp/' + v, google: 'https://books.google.com/books?id=' + v, openlibrary: 'https://openlibrary.org/works/' + v }[t];
    return u ? "<a href='" + esc(u) + "' target='_blank' rel='noopener noreferrer'>" + esc(v) + '</a>' : esc(v);
  }
  function info(b, full) {
    if (edK && edK === b.k) return;   // the editor is open: don't draw over it
    if (AUD) full = { tags: b.g, pub: b.pub, comments: b.desc };
    var x = full || {}, rows = [];
    var add = function (k, v) { if (v) rows.push('<dt>' + k + '</dt><dd>' + v + '</dd>'); };
    var chips = [];
    if (b.own === false) chips.push("<span class='no'>Not in your library</span>");
    if (marked[b.id]) chips.push("<span class='mk'>Marked for deletion</span>");
    if (reported[b.id]) chips.push("<span class='rp'>Issue reported</span>");
    if (b.gd) chips.push("<span class='g'>List: " + esc(b.gd) + '</span>');
    if (b.dn) chips.push("<span class='g'>✓ ticked on the checklist</span>");
    if (isFin(b)) chips.push("<span class='g'>Finished " + esc(isFin(b)) + '</span>');
    if (MODE === 'library' && on[b.k]) chips.push("<span class='g'>On your Bookshelf</span>");
    (x.tags || b.g || []).forEach(function (t) { chips.push('<span>' + esc(t) + '</span>'); });
    var fx = x.fic || null, fs = b.fic || {};   // AO3 fields (calibre_books.fic, 2026-12-24)
    if (fx || b.fic) {
      fx = fx || { fandoms: fs.fd, relationships: fs.rel, rating: fs.rt, status: fs.st, chapters: fs.chs, words: fs.w, work_id: fs.wid };
      add('Fandom', esc((fx.fandoms || []).join(', '))); add('AO3 rating', esc(fx.rating || ''));
      add('Warnings', esc((fx.warnings || []).join(', '))); add('Category', esc((fx.categories || []).join(', ')));
      add('Relationships', esc((fx.relationships || []).join(', '))); add('Characters', esc((fx.characters || []).join(', ')));
      add('Additional tags', esc((fx.additional_tags || []).join(', '))); add('Status', esc(fx.status || ''));
      add('Chapters', esc(fx.chapters || '')); add('Words', fx.words ? esc(Number(fx.words).toLocaleString()) : '');
      add('Updated', esc(fx.updated || ''));
      if (fx.work_id) add('AO3', "<a href='https://archiveofourown.org/works/" + esc(fx.work_id) + "' target='_blank' rel='noopener noreferrer'>work " + esc(fx.work_id) + '</a>');
    }
    add('Rating', b.r ? "<span class='stars' title='" + b.r + " of 5'>" + stars(b.r) + '</span>' : '');
    add('Publisher', esc(x.pub || ''));
    add('Published', esc(b.d || ''));
    if (b.ty) add('Type', esc(b.ty));
    add('Added', esc(b.ad || ''));
    if (AUD) { add('Length', b.h ? b.h + ' hours' : ''); add('Narrator', esc(b.nar || '')); add('Shelf', esc(b.col || '')); }
    else add('Pages', b.p ? String(b.p) : '');
    // where you are, and where the read-aloud voice paused (book_voice.py, 2026-12-22)
    var pc = function (p) { return esc((p.chapter ? p.chapter + ' · ' : '') + Math.round((p.fraction || 0) * 100) + '%'); };
    if (x.reading) add('Reading', pc(x.reading));
    if (x.voice) add('Read aloud', 'paused at ' + pc(x.voice) + " <button type='button' class='resumevoice' data-id='" + b.id + "'>▶ Resume listening</button>");
    add('Languages', esc((x.langs || []).join(', ')));
    Object.keys(x.ids || {}).forEach(function (t) { add(t === 'isbn' ? 'ISBN' : t[0].toUpperCase() + t.slice(1), idLink(t, x.ids[t])); });
    if (x.files) add('Formats', x.files.map(function (f) { return '<b>' + esc(f.fmt) + '</b> ' + size(f.size) + " <a href='/books/file?id=" + b.id + '&fmt=' + f.fmt + "' download='" + esc(f.name) + "'>download</a>"; }).join('<br>'));
    else if (b.f && b.f.length) add('Formats', esc(b.f.join(', ')));
    if (x.folder) add('Path', '<code>' + esc(x.folder) + '</code>');
    add('Book id', b.id ? String(b.id) : '');
    $('.bkdr', det).innerHTML = '<h2>' + esc(b.t) + '</h2>' + (authors(b) ? "<p class='by'>" + esc(authors(b)) + '</p>' : '') +
      (b.s ? "<p class='ser'>" + esc(b.s) + (b.si != null ? ' · book ' + (+b.si % 1 ? b.si : Math.round(b.si)) : '') + '</p>' : '') +
      "<div class='chips'>" + chips.join('') + '</div><dl>' + rows.join('') + '</dl>' +
      reportsHtml(b, x.reports) +
      (x.comments ? "<div class='desc'>" + (AUD ? x.comments.replace(/<(?!\/?(p|br|b|i|em|strong|ul|ol|li)\b)[^>]*>/gi, '') : x.comments) + '</div>' : (full === undefined && b.id ? "<p class='bkload'>Loading…</p>" : ''));
  }

  // ---- Edit in place, with undo ----
  // books are written with calibredb through a queue that waits while anything else uses Calibre; the
  // Look-ups (Open Library, AO3) are off until ticked below, and only propose: nothing changes until Apply.
  var EDF = [['title', 'Title'], ['authors', 'Authors', 'one per line'], ['series', 'Series'], ['series_index', 'Number in the series'],
    ['pubdate', 'Published'], ['publisher', 'Publisher'], ['isbn', 'ISBN'], ['language', 'Language'], ['tags', 'Tags', 'comma between'],
    ['description', 'Description']];
  var FICF = [['fandoms', 'Fandoms', 'one per line'], ['relationships', 'Relationships', 'one per line'], ['characters', 'Characters', 'one per line'],
    ['additional_tags', 'Additional tags', 'one per line'], ['rating', 'AO3 rating'], ['warnings', 'Warnings', 'one per line'],
    ['categories', 'Category', 'one per line'], ['status', 'Status'], ['chapters', 'Chapters'], ['words', 'Words'], ['updated', 'Updated'],
    ['work_id', 'AO3 work id or link']];
  var LISTF = { authors: '\n', tags: ', ', fandoms: '\n', relationships: '\n', characters: '\n', additional_tags: '\n', warnings: '\n', categories: '\n' };
  function edVal(f, v) { return Array.isArray(v) ? v.join(LISTF[f] || ', ') : v == null ? '' : String(v); }
  function edApply(b, rec) {   // the shelf's short record from the edited one
    b.t = rec.title; b.a = rec.authors; b.s = rec.series; b.si = rec.series_index; b.g = rec.tags; b.d = rec.pubdate;
    if (AUD) { b.desc = rec.description; b.pub = rec.publisher; }
    if (rec.work_id || (rec.fandoms || []).length || b.fic)
      b.fic = { fd: rec.fandoms || [], rel: rec.relationships || [], rt: rec.rating || '', st: rec.status || '', w: rec.words || 0, chs: rec.chapters || '', wid: rec.work_id || '' };
    delete b._hay; delete b._tg;
    if (layout !== 'shelf') draw(); else refreshBook(b.k);
  }
  function edPost(b, url, data) { return post(url, data).then(function (r) { if (r && r.book) edApply(b, r.book); return r; }); }
  function shrink(file) {   // a cover picture, made small enough to send
    return new Promise(function (ok, bad) {
      var rd = new FileReader();
      rd.onerror = function () { bad(new Error('Could not read the picture')); };
      rd.onload = function () {
        var img = new Image();
        img.onerror = function () { bad(new Error('Not a picture')); };
        img.onload = function () {
          var k = Math.min(1, 1400 / Math.max(img.width, img.height)), c = document.createElement('canvas');
          c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
          c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
          var q = 0.88, d = c.toDataURL('image/jpeg', q);
          while (d.length > 900000 && q > 0.4) { q -= 0.12; d = c.toDataURL('image/jpeg', q); }
          ok(d);
        };
        img.src = rd.result;
      };
      rd.readAsDataURL(file);
    });
  }
  var edK = null;
  function editor(b) {
    var dr = $('.bkdr', det);
    edK = b.k;
    dr.innerHTML = "<p class='bkload'>Opening the editor…</p>";
    fetch('/books/edit?k=' + encodeURIComponent(b.k)).then(function (r) { if (!r.ok) throw new Error(r.status + ' ' + r.statusText); return r.json(); })
      .then(function (d) { if (detailB === b) edForm(b, d); })
      .catch(function (e) { toast('Could not open the editor: ' + e.message, true); });
  }
  function edBack(b) {
    edK = null;
    menu(b); info(b, AUD ? null : undefined);
    if (b.id && !AUD) fetch('/books/info?id=' + b.id).then(function (r) { return r.json(); }).then(function (i) { if (detailB === b) info(b, i); }).catch(function () {});
  }
  function edForm(b, d) {
    var dr = $('.bkdr', det), x = d.book, s = d.settings || {}, cal = d.calibre || {};
    var isFic = !!(b.fic || x.work_id || (x.fandoms || []).length);
    var fld = function (f) {
      var big = f[0] === 'description' || LISTF[f[0]] === '\n', v = esc(edVal(f[0], x[f[0]]));
      return '<label><span>' + f[1] + (f[2] ? ' <small>(' + f[2] + ')</small>' : '') + '</span>' +
        (big ? "<textarea name='" + f[0] + "' rows='" + (f[0] === 'description' ? 8 : 2) + "'>" + v + '</textarea>' : "<input name='" + f[0] + "' value='" + v + "'>") + '</label>';
    };
    var hist = (d.history || []).slice(0, 10).map(function (h) {
      return '<li' + (h.undone ? " class='undone'" : '') + '>' + esc(h.at) + ': ' + esc(Object.keys(h.after || {}).join(', ')) + (h.undone ? ' (undone)' : '') + '</li>';
    }).join('');
    var canUndo = (d.history || []).some(function (h) { return !h.undone; });
    dr.innerHTML = '<h2>Edit: ' + esc(x.title) + '</h2>' +
      (d.pending ? "<p class='bknote'>Waiting to be written to Calibre" + (cal.waiting_for ? ' (it is busy: ' + esc(cal.waiting_for) + ')' : '') + '. The shelves already show the change.</p>' : '') +
      (cal.last_error ? "<p class='bknote bad'>" + esc(cal.last_error) + '</p>' : '') +
      "<form class='bked'>" + EDF.filter(function (f) { return !AUD || ['isbn', 'language'].indexOf(f[0]) < 0; }).map(fld).join('') +
      (isFic ? '<h3>Fan fiction</h3>' + FICF.map(fld).join('') : '<details><summary>Fan-fiction fields</summary>' + FICF.map(fld).join('') + '</details>') +
      (AUD ? '' : "<label><span>New cover <small>(JPEG, PNG or WebP)</small></span><input type='file' name='cover' accept='image/jpeg,image/png,image/webp'></label>") +
      "<div class='bkedb'><button type='submit' class='primary'>Save</button><button type='button' class='undo'" + (canUndo ? '' : ' disabled') + '>Undo last edit</button>' +
      (AUD ? '' : "<button type='button' class='ol'" + (s.openlibrary_enabled ? '' : " disabled title='Turn Open Library look-ups on below'") + '>Look up on Open Library</button>') +
      "<button type='button' class='ao3'" + (s.ao3_enabled ? '' : " disabled title='Turn AO3 look-ups on below'") + '>Look up on AO3</button>' +
      (/progress/i.test(x.status || '') ? "<button type='button' class='ao3u'" + (s.ao3_enabled ? '' : ' disabled') + '>Check AO3 for new chapters</button>' : '') +
      "<button type='button' class='done'>Done</button></div></form><div class='bkprop'></div>" +
      "<details class='bkset'><summary>Look-up settings</summary>" +
      "<label><input type='checkbox' name='openlibrary_enabled'" + (s.openlibrary_enabled ? ' checked' : '') + '> Open Library: titles, authors, descriptions, covers (one request each time you press the button)</label>' +
      "<label><input type='checkbox' name='ao3_enabled'" + (s.ao3_enabled ? ' checked' : '') + "> AO3: one public work page each press; robots.txt obeyed, no login or cookies; restricted works can't be read</label></details>" +
      (hist ? "<div class='bkhist'><h3>Edit history</h3><ul>" + hist + '</ul></div>' : '');
    var form = $('.bked', dr), pr = $('.bkprop', dr);
    dr.onkeydown = function (e) { if (e.key !== 'Escape') e.stopPropagation(); };
    form.onsubmit = function (e) {
      e.preventDefault();
      var fields = {};
      EDF.concat(FICF).forEach(function (f) { var el = form.elements[f[0]]; if (el && el.value !== edVal(f[0], x[f[0]])) fields[f[0]] = el.value; });
      var file = form.elements.cover && form.elements.cover.files[0], any = Object.keys(fields).length;
      if (!any && !file) return toast('Nothing changed');
      (any ? edPost(b, '/books/edit', { k: b.k, fields: fields }) : Promise.resolve(null))
        .then(function () { return file ? shrink(file).then(function (u) { return edPost(b, '/books/coverset', { k: b.k, data: u }); }) : null; })
        .then(function () { toast('Saved'); editor(b); })
        .catch(function (err) { toast('Not saved: ' + err.message, true); });
    };
    $('.undo', form).onclick = function () {
      edPost(b, '/books/undo', { k: b.k }).then(function () { toast('Undone'); editor(b); }).catch(function (err) { toast('Not undone: ' + err.message, true); });
    };
    $('.done', form).onclick = function () { edBack(b); };
    var look = function (src) {
      var work = form.elements.work_id ? form.elements.work_id.value.trim() : '';
      if (src !== 'openlibrary' && !work) return toast('Type the AO3 work link or number into "AO3 work id" first', true);
      pr.innerHTML = "<p class='bkload'>Asking " + (src === 'openlibrary' ? 'Open Library' : 'AO3') + '…</p>';
      post('/books/lookup', { k: b.k, source: src, work: work }).then(function (r) {
        if (r.error || r.restricted) { pr.innerHTML = "<p class='bknote'>" + esc(r.error || r.message) + '</p>'; return; }
        var head = '';
        if (src === 'ao3-update') { head = "<p class='bknote'>" + esc(r.message) + '</p>'; if (!r.newer) { pr.innerHTML = head; return; } r = { proposal: r.fields }; }
        var p = r.proposal || {};
        var keys = Object.keys(p).filter(function (f) { return form.elements[f] && f !== 'cover' && edVal(f, p[f]) !== edVal(f, x[f]); });
        var cov = p.cover_url && !AUD;
        if (!keys.length && !cov) { pr.innerHTML = head + "<p class='bknote'>Nothing new found.</p>"; return; }
        pr.innerHTML = head + "<h3>Found (tick what to use)</h3><form class='bkpf'>" + keys.map(function (f) {
          return "<label class='pp'><input type='checkbox' name='" + f + "'" + (edVal(f, x[f]) ? '' : ' checked') + '> <b>' + esc(f.replace('_', ' ')) + '</b>: <s>' +
            esc(edVal(f, x[f]).slice(0, 160) || '(empty)') + '</s> → ' + esc(edVal(f, p[f]).slice(0, 300)) + '</label>';
        }).join('') + (cov ? "<label class='pp'><input type='checkbox' name='__cover'> <b>cover</b>: Open Library's cover picture</label>" : '') +
          "<div class='bkedb'><button type='submit' class='primary'>Apply ticked</button><button type='button' class='nope'>Ignore</button></div></form>";
        var pf = $('.bkpf', pr);
        $('.nope', pf).onclick = function () { pr.innerHTML = ''; };
        pf.onsubmit = function (e) {
          e.preventDefault();
          var ch = {};
          keys.forEach(function (f) { if (pf.elements[f].checked) ch[f] = p[f]; });
          var wantCv = cov && pf.elements.__cover.checked;
          (Object.keys(ch).length ? edPost(b, '/books/edit', { k: b.k, fields: ch }) : Promise.resolve(null))
            .then(function () { return wantCv ? edPost(b, '/books/coverset', { k: b.k, url: p.cover_url }) : null; })
            .then(function () { toast('Applied'); editor(b); })
            .catch(function (err) { toast('Not applied: ' + err.message, true); });
        };
      }).catch(function (err) { pr.innerHTML = "<p class='bknote bad'>" + esc(err.message) + '</p>'; });
    };
    var bo = $('.ol', form); if (bo) bo.onclick = function () { look('openlibrary'); };
    $('.ao3', form).onclick = function () { look('ao3'); };
    var bu = $('.ao3u', form); if (bu) bu.onclick = function () { look('ao3-update'); };
    dr.querySelectorAll('.bkset input').forEach(function (c) {
      c.onchange = function () { var o = {}; o[c.name] = c.checked; post('/books/settings', o).then(function () { editor(b); }).catch(function (err) { toast('Not saved: ' + err.message, true); }); };
    });
  }
  function reportsHtml(b, list) {
    if (!list || !list.length) return '';
    return "<div class='bkreps'><h3>Reported issues</h3>" + list.map(function (r) {
      var K = { cover: 'Bad/missing cover', missing: 'Missing metadata', mismatch: 'Mismatched metadata', other: 'Other' };
      return "<p><span>" + (K[r.kind] ? '<b>' + K[r.kind] + '</b>' + (r.text ? ': ' : '') : '') + esc(r.text) + "</span><small>" + esc(r.by) + ' · ' + esc(r.at) + '</small>' +
        (GUEST ? '' : "<button type='button' data-n='" + r.n + "'>Resolved</button>") + '</p>';
    }).join('') + '</div>';
  }
  function afterReports(b, list) {
    if (list.length) reported[b.id] = 1; else delete reported[b.id];
    if (filt === 'reported') draw();
    if (detailB === b) fetch('/books/info?id=' + b.id).then(function (r) { return r.json(); }).then(function (x) { if (detailB === b) info(b, x); });
  }
  function reportForm(b) {
    var dr = $('.bkdr', det), old = $('.bkrepform', dr);
    if (old) { $('.kinds button', old).focus(); return; }
    // pick a kind, then say more if you like
    dr.insertAdjacentHTML('afterbegin', "<form class='bkrepform'><p>What's wrong with this book?</p><div class='kinds' role='group' aria-label='Kind of issue'>" +
      "<button type='button' data-k='cover' aria-pressed='false'>Bad/missing cover</button><button type='button' data-k='missing' aria-pressed='false'>Missing metadata</button>" +
      "<button type='button' data-k='mismatch' aria-pressed='false'>Mismatched metadata</button><button type='button' data-k='other' aria-pressed='false'>Other</button></div>" +
      "<label><small>Say more (optional)</small><textarea rows='3' maxlength='1000'></textarea></label><div><button type='submit' class='primary' disabled>Send</button>" +
      "<button type='button' class='cancel'>Cancel</button></div></form>");
    var f = $('.bkrepform', dr), ta = $('textarea', f), kind = '';
    f.querySelectorAll('.kinds button').forEach(function (k) {
      k.onclick = function () {
        kind = k.getAttribute('aria-pressed') === 'true' ? '' : k.dataset.k;
        f.querySelectorAll('.kinds button').forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.k === kind ? 'true' : 'false'); });
        $('button[type=submit]', f).disabled = !kind;
      };
    });
    $('.kinds button', f).focus();
    ta.addEventListener('keydown', function (e) { e.stopPropagation(); if (e.key === 'Escape') f.remove(); });
    $('.cancel', f).onclick = function () { f.remove(); };
    f.onsubmit = function (e) {
      e.preventDefault();
      var text = ta.value.trim(); if (!kind) return;
      $('button[type=submit]', f).disabled = true;
      post('/books/report', { id: b.id, kind: kind, text: text }).then(function (list) {
        f.remove(); toast('Reported. Thank you!'); afterReports(b, list || []); refreshBook(b.k);
      }).catch(function (err) { $('button[type=submit]', f).disabled = false; toast('Not sent: ' + err.message, true); });
    };
  }
  function menu(b) {
    var m = {}, all = det.querySelectorAll('.bkmenu button');
    all.forEach(function (x) { m[x.dataset.a] = x; });
    m.finished.hidden = GUEST;
    m.finished.textContent = isFin(b) ? 'Unmark finished' : 'Mark finished';
    m.finished.classList.toggle('on', !!isFin(b));
    if (AUD) {
      all.forEach(function (x) { x.hidden = x !== m.preview && ((x !== m.finished && x !== m.edit) || GUEST); });
      m.preview.disabled = false; m.preview.title = ''; m.preview.textContent = 'Listen';
      return;
    }
    var owned = b.own !== false && b.id;
    m.preview.disabled = !owned || !(b.f || []).length;
    m.preview.title = owned ? '' : 'Not in your library';
    // on the Bookshelf the book is yours to read: "Open", not "Preview"
    m.preview.textContent = MODE === 'shelf' ? 'Open' : 'Preview';
    // the big Download button at the end of the row: the best format, EPUB first
    var dlf = bestFmt(b.f || []);
    m.download.disabled = !owned || !dlf;
    m.download.title = dlf ? 'Download the ' + dlf + ' file' : 'No file to download';
    var onIt = MODE === 'shelf' ? true : !!on[b.k];
    m.shelf.textContent = onIt ? 'Remove from shelf' : 'Add to shelf';
    // "Open in shelf" beside it: a book on the Bookshelf opens there
    m.openshelf.hidden = MODE !== 'library' || !onIt;
    m.mark.disabled = !owned;
    m.mark.textContent = marked[b.id] ? 'Unmark for deletion' : 'Mark for deletion';
    m.mark.classList.toggle('on', !!marked[b.id]);
    m.report.disabled = !owned;
    m.edit.hidden = GUEST || !owned;
  }
  function openDetail(k) {
    var b = byKey[k];
    if (!b) return;
    detailB = b;
    edK = null;
    det.hidden = false;
    document.body.style.overflow = 'hidden';
    menu(b);
    info(b, b.own === false || !b.id ? null : undefined);
    book3d(b);
    openAnim();
    $('.bkx', det).focus({ preventScroll: true });
    if (b.id && b.own !== false) fetch('/books/info?id=' + b.id).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (x) { if (x && detailB === b) info(b, x); }).catch(function () {});
  }
  function closeDetail() {
    stopSpin();
    det.hidden = true;
    document.body.style.overflow = '';
    var k = detailB && detailB.k;
    detailB = null; edK = null;
    var el = k && document.querySelector('.bk[data-k="' + k + '"]');
    if (el) el.focus({ preventScroll: true });
  }
  function step(dir) {   // ← → in the open book: its neighbour in the order shown
    if (!detailB) return;
    var i = list.indexOf(detailB);
    var nb = list[i + dir];
    if (nb) openDetail(nb.k);
  }
  function bestFmt(fs) {
    var order = ['EPUB', 'KEPUB', 'AZW3', 'MOBI', 'PDF'], up = fs.map(function (f) { return String(f).toUpperCase(); });
    for (var i = 0; i < order.length; i++) if (up.indexOf(order[i]) >= 0) return order[i];
    return up[0] || '';
  }
  function act(a) {
    var b = detailB;
    if (!b) return;
    if (a === 'download') {
      var f = bestFmt(b.f || []); if (!f || !b.id) return;
      var l = document.createElement('a'); l.href = '/books/file?id=' + b.id + '&fmt=' + encodeURIComponent(f); l.download = '';
      document.body.appendChild(l); l.click(); l.remove(); return toast('Downloading the ' + f);
    }
    if (a === 'preview') return preview(b);
    if (a === 'finished') return setFinished(b, !isFin(b));
    if (a === 'openshelf') { location.href = '/books/shelf#open=' + encodeURIComponent(b.k); return; }
    if (a === 'report') return reportForm(b);
    if (a === 'edit') return editor(b);
    if (a === 'mark') {
      var want = !marked[b.id];
      return post('/books/mark', { id: b.id, on: want }).then(function () {
        if (want) marked[b.id] = 1; else delete marked[b.id];
        menu(b); info(b, null); refreshBook(b.k);
        if (b.id) fetch('/books/info?id=' + b.id).then(function (r) { return r.json(); }).then(function (x) { if (detailB === b) info(b, x); });
        toast(want ? 'Marked for deletion (nothing is deleted)' : 'Mark taken off');
      }).catch(function (e) { toast('Not saved: ' + e.message, true); });
    }
    if (a === 'shelf') {
      var adding = MODE === 'library' && !on[b.k];
      return post('/books/shelf', { op: adding ? 'add' : 'remove', k: b.k }).then(function () {
        if (MODE === 'library') {
          if (adding) on[b.k] = 1; else delete on[b.k];
          menu(b); refreshBook(b.k);
          toast(adding ? 'Added to your Bookshelf' : 'Taken off your Bookshelf');
          if (filt === 'shelf' || filt === 'notshelf') draw();
        } else {
          shelves.forEach(function (sh) { sh.books = sh.books.filter(function (x) { return x.k !== b.k; }); });
          closeDetail(); draw();
          toast('Taken off your Bookshelf');
        }
      }).catch(function (e) { toast('Not saved: ' + e.message, true); });
    }
  }

  // ---- preview: the reader page over everything ----
  var prev;
  document.addEventListener('click', function (e) {
    var r = e.target.closest && e.target.closest('.resumevoice');
    if (r && byKey['c' + r.dataset.id]) preview(byKey['c' + r.dataset.id], true);
  });
  function preview(b, listen) {
    if (!prev) {
      prev = document.createElement('div');
      prev.className = 'bkprev';
      document.body.appendChild(prev);
      window.addEventListener('message', function (e) { if (e.origin === location.origin && e.data === 'books-close') closePreview(); });
    }
    prev.hidden = false;
    prev.innerHTML = AUD ? "<iframe title='Listen' src='/audio/listen?f=" + encodeURIComponent(b.af) + '&n=' + b.an + "' allow='autoplay; fullscreen'></iframe>"
      : "<iframe title='Preview' src='/books/read?id=" + b.id + (listen ? '&listen=1' : '') + "' allow='autoplay; fullscreen'></iframe>";
  }
  function closePreview() { if (prev) { prev.hidden = true; prev.innerHTML = ''; } }

  // ---- drag to reorder (Bookshelf) ----
  function dragging() {
    var st = null, LONG = 380;
    var cs = $('.bkcase');
    cs.addEventListener('pointerdown', function (e) {
      var el = e.target.closest('.bk');
      if (!el || e.button > 0 || layout !== 'shelf') return;
      st = { el: el, k: el.dataset.k, x: e.clientX, y: e.clientY, id: e.pointerId, touch: e.pointerType !== 'mouse', on: false, t: 0 };
      if (st.touch) st.t = setTimeout(function () { if (st && !st.on) begin(e.clientX, e.clientY); }, LONG);
    });
    window.addEventListener('pointermove', function (e) {
      if (!st || e.pointerId !== st.id) return;
      var dx = e.clientX - st.x, dy = e.clientY - st.y, far = dx * dx + dy * dy > 64;
      if (!st.on) {
        if (st.touch) { if (far) { clearTimeout(st.t); st = null; } return; }   // a finger that moves first is scrolling
        if (far) begin(e.clientX, e.clientY); else return;
      }
      move(e.clientX, e.clientY);
    });
    function end(e) {
      if (!st || (e && e.pointerId !== st.id)) return;
      clearTimeout(st.t);
      var was = st; st = null;
      if (was.on) { finish(was, e && e.type === 'pointerup'); }
    }
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    // once a drag is on, a finger must not scroll the page
    document.addEventListener('touchmove', function (e) { if (st && st.on) e.preventDefault(); }, { passive: false });
    cs.addEventListener('contextmenu', function (e) { if (e.target.closest('.bk')) e.preventDefault(); });
    cs.addEventListener('click', function (e) { if (cs._noclick) { e.stopPropagation(); e.preventDefault(); cs._noclick = false; } }, true);

    var ghost, bar, target, scrollV = 0, raf;
    function begin(x, y) {
      st.on = true;
      cs.classList.add('dragging');
      st.el.classList.add('drag-src');
      var r = st.el.getBoundingClientRect();
      ghost = st.el.querySelector('.fr').cloneNode(true);
      ghost.className = 'ghost';
      ghost.style.width = r.width + 'px'; ghost.style.height = r.height + 'px';
      st.ox = x - r.left; st.oy = y - r.top;
      document.body.appendChild(ghost);
      bar = document.createElement('div'); bar.className = 'dropbar';
      if (navigator.vibrate) try { navigator.vibrate(15); } catch (e) {}
      move(x, y);
      raf = requestAnimationFrame(scroller);
    }
    function scroller() {
      if (scrollV) window.scrollBy(0, scrollV);
      raf = requestAnimationFrame(scroller);
    }
    function move(x, y) {
      ghost.style.left = (x - st.ox) + 'px'; ghost.style.top = (y - st.oy) + 'px';
      var edge = 70, hgt = window.innerHeight;
      scrollV = y < edge ? -Math.ceil((edge - y) / 5) : y > hgt - edge ? Math.ceil((y - hgt + edge) / 5) : 0;
      var under = document.elementFromPoint(x, y);
      document.querySelectorAll('.drop-on').forEach(function (n) { n.classList.remove('drop-on'); });
      target = null;
      if (!under) { bar.remove(); return; }
      var bk = under.closest('.bk'), row = under.closest('.row'), sec = under.closest('.bksec');
      if (!sec) { bar.remove(); return; }
      if (bk && bk !== st.el) {
        var r = bk.getBoundingClientRect(), after = x > r.left + r.width / 2;
        target = { sec: sec.dataset.key, ref: bk.dataset.k, after: after };
        place(bk.closest('.row'), after ? r.right : r.left, r);
      } else if (row) {
        var bs = row.querySelectorAll('.bk'), last = bs[bs.length - 1];
        if (last && last !== st.el) {
          var lr = last.getBoundingClientRect();
          if (x > lr.right) { target = { sec: sec.dataset.key, ref: last.dataset.k, after: true }; place(row, lr.right, lr); }
          else if (bk === st.el) { target = null; bar.remove(); }
          else { var fr = bs[0].getBoundingClientRect(); target = { sec: sec.dataset.key, ref: bs[0].dataset.k, after: false }; place(row, fr.left, fr); }
        } else if (!last || last === st.el && bs.length === 1) {
          target = { sec: sec.dataset.key, ref: null }; row.classList.add('drop-on'); bar.remove();
        }
      } else {
        target = { sec: sec.dataset.key, ref: null }; sec.classList.add('drop-on'); bar.remove();
      }
    }
    function place(row, x, r) {
      var rr = row.getBoundingClientRect();
      bar.style.left = (x - rr.left - 2) + 'px';
      bar.style.top = (r.top - rr.top) + 'px';
      bar.style.height = r.height + 'px';
      if (bar.parentNode !== row) row.appendChild(bar);
    }
    function finish(was, dropped) {
      cancelAnimationFrame(raf); scrollV = 0;
      cs.classList.remove('dragging');
      was.el.classList.remove('drag-src');
      if (ghost) ghost.remove();
      if (bar) bar.remove();
      document.querySelectorAll('.drop-on').forEach(function (n) { n.classList.remove('drop-on'); });
      cs._noclick = true;
      setTimeout(function () { cs._noclick = false; }, 50);
      if (!dropped || !target || target.sec === '__fin') return;   // the Finished reading shelf isn't a place to drop
      var item = byKey[was.k], from = null;
      shelves.forEach(function (sh) { var i = sh.books.indexOf(item); if (i >= 0) { from = sh; sh.books.splice(i, 1); } });
      var to = shelves.filter(function (sh) { return sh.key === target.sec; })[0];
      if (!to || !from) { if (from) from.books.push(item); return; }
      var at = to.books.length;
      if (target.ref) { var j = to.books.indexOf(byKey[target.ref]); if (j >= 0) at = j + (target.after ? 1 : 0); }
      to.books.splice(at, 0, item);
      draw();
      var lay = {};
      shelves.forEach(function (sh) { lay[sh.key] = sh.books.map(function (b) { return b.k; }); });
      post('/books/shelf', { op: 'layout', shelves: lay }).catch(function (e) { toast('Order not saved: ' + e.message, true); });
    }
  }

  // ---- start ----
  function start(data) {
    root.innerHTML = '';
    S = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--S')) || 1;
    (data.marked || []).forEach(function (id) { marked[id] = 1; });
    (data.reported || []).forEach(function (id) { reported[id] = 1; });
    fin = data.finished || {};
    if (LIB) {
      books = data.books;
      (data.on || []).forEach(function (k) { on[k] = 1; });
      books.forEach(function (b) { byKey[b.k] = b; });
    } else {
      shelves = data.shelves;
      shelves.forEach(function (sh) { sh.books.forEach(function (b) { byKey[b.k] = b; }); });
    }
    buildTags(LIB ? books : [].concat.apply([], shelves.map(function (sh) { return sh.books; })));
    bar();
    var cs = document.createElement('div');
    cs.className = 'bkcase';
    root.appendChild(cs);
    buildDetail();
    cs.addEventListener('click', function (e) {
      var el = e.target.closest('.bk'); if (!el) return;
      if (e.target.closest('.finq')) { e.stopPropagation(); return setFinished(byKey[el.dataset.k], !isFin(byKey[el.dataset.k])); }
      openDetail(el.dataset.k);
    });
    cs.addEventListener('keydown', function (e) { var el = e.target.closest('.bk'); if (el && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openDetail(el.dataset.k); } });
    if (MODE === 'shelf') dragging();
    document.addEventListener('keydown', function (e) {
      if (prev && !prev.hidden) { if (e.key === 'Escape') closePreview(); return; }
      if (det.hidden) return;
      if (e.key === 'Escape') closeDetail();
      else if (e.key === 'ArrowRight') step(1);
      else if (e.key === 'ArrowLeft') step(-1);
    });
    var rt, lastW = innerWidth;
    window.addEventListener('resize', function () {
      clearTimeout(rt);
      rt = setTimeout(function () {
        S = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--S')) || 1;
        if (Math.abs(innerWidth - lastW) > 30) { lastW = innerWidth; draw(); }
        if (detailB) book3d(detailB);
      }, 200);
    });
    draw();
    var oh = /^#open=(.+)$/.exec(location.hash);   // from "Open in shelf" on the Books tab
    if (oh && byKey[decodeURIComponent(oh[1])]) { history.replaceState(null, '', location.pathname + location.search); openDetail(decodeURIComponent(oh[1])); }
  }
  fetch(AUD ? '/audio/data' : MODE === 'library' ? '/books/data' : '/books/shelfdata', { credentials: 'same-origin' })
    .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); })
    .then(start)
    .catch(function (e) { root.innerHTML = "<p class='bkload'>Couldn't load the books: " + esc(e.message) + '</p>'; });
})();
