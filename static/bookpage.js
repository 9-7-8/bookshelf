// bookpage.js, bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
// The book page: the book in 3D on the left (drag to turn it) with Read/Listen, the files, Finished and the cover;
// every field on the right, editable in place. Save writes only what changed; every save can be undone (newest first).
// "Fetch from Open Library" and "Look up on AO3" show what they found next to what's there before anything is applied;
// by default they fill empty fields only.
(function () {
  'use strict';
  var B = window.Books3D, esc = B.esc, post = B.post, toast = B.toast;
  var CFG = JSON.parse(document.getElementById('bpcfg').textContent);
  var root = document.getElementById('bookpage'), rec = null, hist = [], place = null;
  var CSRF = (document.querySelector('meta[name=csrf]') || {}).content || '';
  var FIELDS = [
    ['title', 'Title', 'str'], ['authors', 'Authors (one per line)', 'lines'], ['series', 'Series', 'str'], ['series_index', 'Number in series', 'num'],
    ['publisher', 'Publisher', 'str'], ['pubdate', 'Published (YYYY-MM-DD)', 'str'], ['isbn', 'ISBN', 'str'], ['language', 'Language', 'str'],
    ['tags', 'Tags (comma-separated)', 'list'], ['description', 'Description', 'text']];
  var FIC = [
    ['fandoms', 'Fandoms', 'list'], ['relationships', 'Relationships', 'list'], ['characters', 'Characters', 'list'],
    ['additional_tags', 'Additional tags', 'list'], ['rating', 'Rating', 'str'], ['warnings', 'Archive warnings', 'list'],
    ['categories', 'Category', 'list'], ['words', 'Words', 'num'], ['chapters', 'Chapters (e.g. 12/?)', 'str'],
    ['status', 'Status', 'status'], ['updated', 'Updated (YYYY-MM-DD)', 'str'], ['work_id', 'AO3 work id', 'str'], ['work_url', 'Work URL', 'str']];
  var ALL = FIELDS.concat(FIC), KIND = {};
  ALL.forEach(function (f) { KIND[f[0]] = f[2]; });

  function show(v, k) { if (v == null) return ''; return Array.isArray(v) ? v.join(KIND[k] === 'lines' ? '\n' : ', ') : String(v); }
  function input(f) {
    var k = f[0], v = show(rec[k], k), ro = CFG.owner ? '' : ' readonly';
    if (f[2] === 'text') return "<label>" + esc(f[1]) + "<textarea name='" + k + "' rows='8'" + ro + '>' + esc(v) + '</textarea></label>';
    if (f[2] === 'lines') return "<label>" + esc(f[1]) + "<textarea name='" + k + "' rows='2'" + ro + '>' + esc(v) + '</textarea></label>';
    if (f[2] === 'status') return "<label>" + esc(f[1]) + "<select name='" + k + "'" + (CFG.owner ? '' : ' disabled') + '>' +
      ['', 'Complete', 'Work in progress'].map(function (o) { return "<option" + (o === v ? ' selected' : '') + " value='" + esc(o) + "'>" + esc(o || '—') + '</option>'; }).join('') + '</select></label>';
    return "<label>" + esc(f[1]) + "<input name='" + k + "' value='" + esc(v) + "'" + (f[2] === 'num' ? " inputmode='decimal'" : '') + ro + '></label>';
  }
  function read(form) {
    var out = {};
    ALL.forEach(function (f) {
      var el = form.elements[f[0]]; if (!el) return;
      var v = el.value.trim();
      if (f[2] === 'lines') v = v.split('\n').map(function (x) { return x.trim(); }).filter(Boolean);
      else if (f[2] === 'list') v = v.split(',').map(function (x) { return x.trim(); }).filter(Boolean);
      out[f[0]] = v;
    });
    return out;
  }
  function same(a, b) { return JSON.stringify(a == null ? '' : a) === JSON.stringify(b == null ? '' : b); }
  function compactOf(r) {
    return { k: 'b' + r.id, id: r.id, t: r.title, a: r.authors || [], s: r.series, si: r.series_index, cv: !!r.cover,
      cu: r.cover ? '/books/cover?id=' + r.id + '&v=' + encodeURIComponent(r.cover) : '', p: r.words ? r.words / 300 : 0 };
  }
  function isFic() { return !!(rec.work_id || (rec.fandoms || []).length || rec.publisher === 'Archive of Our Own'); }

  function render() {
    var audio = rec.kind === 'audio';
    var files = (rec.files || []).map(function (f) {
      return "<li><a href='/books/file?id=" + rec.id + '&n=' + f.n + "'>" + esc(f.name) + '</a> <small>' + esc((f.fmt || '').toUpperCase()) + ' · ' + Math.max(1, Math.round((f.size || 0) / 1024)) + ' KB</small></li>';
    }).join('');
    var showFic = isFic();
    root.innerHTML = "<div class='bp'><div class='left'><div class='b3wrap'><div class='b3'></div></div>" +
      "<div class='acts'><a class='primary' href='" + (audio ? '/listen/' : '/read/') + rec.id + "'><button type='button' class='primary'>" + (audio ? '▶ Listen' : 'Read') + '</button></a>' +
      (CFG.owner ? "<button type='button' class='finbtn'></button>" : '') + '</div>' +
      "<p class='finline hint'></p>" +
      (CFG.owner ? "<div class='acts'><button type='button' class='cvbtn'>" + (rec.cover ? 'Replace cover' : 'Add a cover') + "</button><input type='file' class='cvfile' hidden accept='image/jpeg,image/png,image/webp,image/gif'></div>" : '') +
      '<h2>Files</h2><ul>' + files + '</ul>' + (place && audio ? "<p class='hint'>Listening: part " + (place.part + 1) + ', ' + Math.round(place.t / 60) + ' min in</p>' : '') + '</div>' +
      "<div class='right'><form class='edit' autocomplete='off'>" +
      (CFG.owner ? "<div class='bar'><button type='submit' class='primary'>Save</button><button type='button' class='undo'>Undo last edit</button>" +
        (CFG.ol ? "<button type='button' class='olbtn'>Fetch from Open Library</button>" : '') +
        (CFG.ao3 ? "<button type='button' class='ao3btn'>Look up on AO3</button>" + (rec.status === 'Work in progress' ? "<button type='button' class='ao3up'>Check for updates</button>" : '') : '') +
        "<span class='saved' aria-live='polite'></span></div>" : '') +
      "<div class='prop'></div>" +
      input(FIELDS[0]) + input(FIELDS[1]) + "<div class='two'>" + input(FIELDS[2]) + input(FIELDS[3]) + "</div><div class='three'>" + input(FIELDS[4]) + input(FIELDS[5]) + input(FIELDS[6]) + '</div>' +
      input(FIELDS[7]) + input(FIELDS[8]) + input(FIELDS[9]) +
      "<details class='ficbox'" + (showFic ? ' open' : '') + '><summary><h2 style="display:inline">Fan fiction</h2></summary>' +
      FIC.map(input).join('') + '</details></form>' +
      "<h2>Edit history</h2><ol class='hist'></ol></div></div>";
    B.book3d(root.querySelector('.b3'), compactOf(rec), 400, 300);
    B.openAnim(root.querySelector('.b3'));
    B.dragTurn(root.querySelector('.b3wrap'), function () { return root.querySelector('.b3'); });
    finLine(); paintHist();
    if (!CFG.owner) return;
    var form = root.querySelector('form.edit');
    form.onsubmit = function (e) {
      e.preventDefault();
      var now = read(form), changes = {};
      Object.keys(now).forEach(function (k) { if (!same(now[k], rec[k]) && !(now[k] === '' && rec[k] == null)) changes[k] = now[k]; });
      if (!Object.keys(changes).length) return say('Nothing changed');
      post('/api/book/' + rec.id + '/edit', { fields: changes }).then(function (r) { rec = r.book; hist = r.history; render(); say('Saved ' + Object.keys(r.changed).join(', ')); })
        .catch(function (err) { say(err.message, true); });
    };
    root.querySelector('.undo').onclick = function () {
      post('/api/book/' + rec.id + '/undo', {}).then(function (r) { rec = r.book; hist = r.history; render(); say(Object.keys(r.restored).length ? 'Undid: ' + Object.keys(r.restored).join(', ') : 'Nothing to undo'); })
        .catch(function (err) { say(err.message, true); });
    };
    root.querySelector('.finbtn').onclick = function () {
      post('/api/book/' + rec.id + '/finished', { finished: !rec.finished_at }).then(function (r) { rec.finished_at = r.finished; finLine(); toast(r.finished ? 'Marked finished' : 'Unmarked finished'); })
        .catch(function (err) { toast(err.message, true); });
    };
    var cf = root.querySelector('.cvfile');
    root.querySelector('.cvbtn').onclick = function () { cf.click(); };
    cf.onchange = function () {
      var f = cf.files[0]; if (!f) return;
      fetch('/api/book/' + rec.id + '/cover', { method: 'POST', body: f, credentials: 'same-origin', headers: { 'X-CSRF-Token': CSRF, 'Content-Type': 'application/octet-stream' } })
        .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error); return j; }); })
        .then(function (r) { rec = r.book; hist = r.history; render(); say('Cover saved'); }).catch(function (err) { say(err.message, true); });
    };
    var ol = root.querySelector('.olbtn');
    if (ol) ol.onclick = function () {
      say('Asking Open Library…');
      post('/api/book/' + rec.id + '/openlibrary', {}).then(function (r) { proposal(r.proposal || {}, 'Open Library'); }).catch(function (err) { say(err.message, true); });
    };
    var a3 = root.querySelector('.ao3btn');
    if (a3) a3.onclick = function () {
      var w = rec.work_url || rec.work_id || prompt('The AO3 work link or id:'); if (!w) return;
      say('Fetching the one work page (this waits a few seconds between requests)…');
      post('/api/book/' + rec.id + '/ao3', { work: w }).then(function (r) {
        if (r.error || r.restricted) return say(r.error || r.message, !r.restricted);
        proposal(r.proposal || {}, 'AO3');
      }).catch(function (err) { say(err.message, true); });
    };
    var up = root.querySelector('.ao3up');
    if (up) up.onclick = function () {
      say('Checking…');
      post('/api/book/' + rec.id + '/ao3-update', {}).then(function (r) {
        if (r.error || r.restricted) return say(r.error || r.message, !r.restricted);
        say(r.message);
        if (r.newer) proposal({ chapters: r.new, status: r.status, updated: r.updated, words: r.fields.words }, 'AO3', true);
      }).catch(function (err) { say(err.message, true); });
    };
  }
  function finLine() {
    var b = root.querySelector('.finbtn'), l = root.querySelector('.finline');
    if (b) b.textContent = rec.finished_at ? 'Unmark finished' : 'Mark finished';
    l.textContent = rec.finished_at ? 'Finished reading on ' + rec.finished_at : '';
  }
  function paintHist() {
    root.querySelector('.hist').innerHTML = hist.length ? hist.map(function (h) {
      return "<li class='" + (h.undone ? 'undone' : '') + "'>" + esc(h.at) + ': ' + esc(Object.keys(h.after).join(', ')) + (h.undone ? ' (undone)' : '') + '</li>';
    }).join('') : '<li>No edits yet.</li>';
  }
  function say(msg, bad) { var s = root.querySelector('.saved'); if (s) { s.textContent = msg; s.className = bad ? 'err' : 'saved'; } }

  // the look-up preview: what was found beside what's there; empty fields ticked unless "replace" is chosen
  function proposal(p, src, all) {
    var box = root.querySelector('.prop'), keys = Object.keys(p).filter(function (k) { return (k in KIND || k === 'cover_url') && !same(p[k], rec[k]); });
    if (!keys.length) { box.innerHTML = ''; return say(src + ' found nothing new'); }
    box.innerHTML = '<h2>From ' + esc(src) + "</h2><label class='chk'><input type='checkbox' class='repl'" + (all ? ' checked' : '') + "> Also replace fields that already have a value</label>" +
      '<table><tr><th></th><th>Field</th><th>Now</th><th>Found</th></tr>' + keys.map(function (k) {
        var has = k === 'cover_url' ? !!rec.cover : !(rec[k] == null || rec[k] === '' || (Array.isArray(rec[k]) && !rec[k].length));
        return "<tr data-k='" + esc(k) + "' data-has='" + (has ? 1 : 0) + "'><td><input type='checkbox'" + (!has || all ? ' checked' : '') + "></td><td>" + esc(k === 'cover_url' ? 'cover' : k) +
          "</td><td class='now'>" + (k === 'cover_url' ? (has ? 'has one' : '') : esc(show(rec[k], k)).slice(0, 300)) + '</td><td>' +
          (k === 'cover_url' ? "<img alt='' style='height:90px' referrerpolicy='no-referrer' src='" + esc(p[k]) + "'>" : esc(show(p[k], k)).slice(0, 600)) + '</td></tr>';
      }).join('') + "</table><button type='button' class='primary apply'>Apply the ticked fields</button> <button type='button' class='dismiss'>Dismiss</button>";
    var repl = box.querySelector('.repl');
    repl.onchange = function () { box.querySelectorAll('tr[data-has="1"] input').forEach(function (c) { c.checked = repl.checked; }); };
    box.querySelector('.dismiss').onclick = function () { box.innerHTML = ''; };
    box.querySelector('.apply').onclick = function () {
      var fields = {}, cover = '';
      box.querySelectorAll('tr[data-k]').forEach(function (tr) { if (tr.querySelector('input').checked) { if (tr.dataset.k === 'cover_url') cover = p.cover_url; else fields[tr.dataset.k] = p[tr.dataset.k]; } });
      var chain = Object.keys(fields).length ? post('/api/book/' + rec.id + '/edit', { fields: fields }) : Promise.resolve(null);
      chain.then(function (r) { if (r) { rec = r.book; hist = r.history; } return cover ? post('/api/book/' + rec.id + '/cover-url', { url: cover }) : null; })
        .then(function (r) { if (r) { rec = r.book; hist = r.history; } render(); say('Applied'); })
        .catch(function (err) { say(err.message, true); });
    };
    say('');
  }

  fetch('/api/book/' + CFG.id, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) {
    rec = d.book; hist = d.history || []; place = d.place; render();
  }).catch(function () { root.textContent = "Couldn't load this book."; });
})();
