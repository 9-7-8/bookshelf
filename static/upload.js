// upload.js, bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
// Drag and drop (files or folders) or pick them. Each file is sent alone; a folder of audio files is sent as one
// group and becomes one audiobook. The server reads each file's metadata and says which ones it skipped as duplicates.
(function () {
  'use strict';
  var CSRF = (document.querySelector('meta[name=csrf]') || {}).content || '';
  var zone = document.querySelector('.dropzone'), log = document.querySelector('.log');
  var pick = document.querySelector('.files'), pickDir = document.querySelector('.dir');
  var AUDIO = /\.(mp3|m4a|m4b)$/i, queue = [], busy = false;

  function line(text, cls) { var li = document.createElement('li'); li.textContent = text; li.className = cls || ''; log.appendChild(li); return li; }
  function hex() { var a = new Uint8Array(12); crypto.getRandomValues(a); return Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join(''); }
  function send(file, group) {
    return fetch('/api/upload', { method: 'POST', body: file, credentials: 'same-origin',
      headers: { 'X-CSRF-Token': CSRF, 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream', 'X-Group': group || '' } })
      .then(function (r) { return r.json().catch(function () { return { error: 'HTTP ' + r.status }; }).then(function (j) { j.status = r.status; return j; }); });
  }
  function report(name, j) {
    if (j.ok && j.book) line('Added: ' + j.book.title + (j.book.authors && j.book.authors.length ? ' by ' + j.book.authors.join(', ') : ''), 'ok');
    else if (j.status === 409) line(j.error, 'skip');
    else line(name + ': ' + (j.error || 'failed'), 'bad');
  }
  function run() {
    if (busy || !queue.length) return;
    busy = true;
    var job = queue.shift();
    var done = function () { busy = false; run(); };
    if (job.group) {
      var gid = hex(), li = line('Uploading ' + job.name + ' (' + job.files.length + ' parts)…'), i = 0;
      (function next() {
        if (i >= job.files.length) {
          return fetch('/api/upload/finish', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
            body: JSON.stringify({ group: gid, name: job.name }) }).then(function (r) { return r.json().then(function (j) { j.status = r.status; return j; }); })
            .then(function (j) { li.remove(); report(job.name, j); }).catch(function (e) { line(job.name + ': ' + e.message, 'bad'); }).then(done);
        }
        li.textContent = 'Uploading ' + job.name + ': part ' + (i + 1) + ' of ' + job.files.length + '…';
        send(job.files[i++], gid).then(function (j) { if (!j.ok) { li.remove(); report(job.name, j); done(); } else next(); })
          .catch(function (e) { line(job.name + ': ' + e.message, 'bad'); done(); });
      })();
      return;
    }
    var l = line('Uploading ' + job.file.name + '…');
    send(job.file).then(function (j) { l.remove(); report(job.file.name, j); }).catch(function (e) { l.remove(); line(job.file.name + ': ' + e.message, 'bad'); }).then(done);
  }
  function addFiles(files, folder) {
    var audio = files.filter(function (f) { return AUDIO.test(f.name); }), rest = files.filter(function (f) { return !AUDIO.test(f.name); });
    if (folder && audio.length > 1) {
      audio.sort(function (a, b) { return a.name.localeCompare(b.name, undefined, { numeric: true }); });
      queue.push({ group: true, name: folder, files: audio });
    } else rest = files;
    rest.forEach(function (f) { if (!/^\./.test(f.name) && !/\.(jpe?g|png|txt|nfo|cue|db)$/i.test(f.name)) queue.push({ file: f }); });
    run();
  }
  function walk(entry, out) {   // a dropped folder, read all the way down
    return new Promise(function (res) {
      if (entry.isFile) return entry.file(function (f) { out.push(f); res(); }, res);
      var rd = entry.createReader(), all = [];
      (function more() { rd.readEntries(function (es) { if (!es.length) return Promise.all(all.map(function (e) { return walk(e, out); })).then(res); all = all.concat([].slice.call(es)); more(); }, res); })();
    });
  }
  zone.addEventListener('dragover', function (e) { e.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', function () { zone.classList.remove('over'); });
  zone.addEventListener('drop', function (e) {
    e.preventDefault(); zone.classList.remove('over');
    var items = [].slice.call(e.dataTransfer.items || []), loose = [];
    items.forEach(function (it) {
      var en = it.webkitGetAsEntry && it.webkitGetAsEntry();
      if (en && en.isDirectory) { var out = []; walk(en, out).then(function () { addFiles(out, en.name); }); }
      else if (it.kind === 'file') loose.push(it.getAsFile());
    });
    if (!items.length) loose = [].slice.call(e.dataTransfer.files);
    if (loose.length) addFiles(loose.filter(Boolean));
  });
  document.querySelector('.pick').onclick = function () { pick.click(); };
  document.querySelector('.pickdir').onclick = function () { pickDir.click(); };
  pick.onchange = function () { addFiles([].slice.call(pick.files)); pick.value = ''; };
  pickDir.onchange = function () {
    var fs = [].slice.call(pickDir.files); if (!fs.length) return;
    addFiles(fs, (fs[0].webkitRelativePath || 'Audiobook').split('/')[0]); pickDir.value = '';
  };
})();
