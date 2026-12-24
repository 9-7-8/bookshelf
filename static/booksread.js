// Preview for the Books and Bookshelf tabs: one book opened read-only.
// PDFs open in the browser's own PDF viewer. Each reader's place is saved to their own file (library_people.py,
// 2026-12-22: POST /books/place) and the book reopens there; no highlights. ✕ closes it (the shelf page
// that opened it in a frame hears "books-close"; opened on its own, it goes back).
const data = JSON.parse(document.getElementById('bkdata').textContent);
// the template's pages carry a CSRF token in <meta name='csrf'>; these pages have none, and send none
const hdr = h => { const m = document.querySelector('meta[name=csrf]'); if (m) h['X-CSRF-Token'] = m.content; return h; };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const file = `/books/file?id=${data.id}&fmt=${data.fmt}`;
document.body.insertAdjacentHTML('beforeend',
  `<div class='rdbar'><button type='button' class='x' aria-label='Close preview'>✕ Close</button>` +
  `<span class='ttl'>${esc(data.title)} <small>${esc((data.authors || []).join(', '))} · ${esc(data.fmt)}${data.save ? '' : ' · preview'}</small></span>` +
  // (increase/decrease font size, change font, dark/light/beige modes)"); kept per browser in localStorage
  `<span class='rdset'><button type='button' class='fs' data-d='-1' aria-label='Smaller text'>A−</button>` +
  `<button type='button' class='fs' data-d='1' aria-label='Bigger text'>A+</button>` +
  `<select class='ff' aria-label='Font'><option value=''>Book's font</option><option value='serif'>Serif</option>` +
  `<option value='palatino'>Palatino</option><option value='sans'>Sans</option><option value='dyslexic'>Lexend</option></select>` +
  `<span class='seg th' role='group' aria-label='Colours'><button type='button' data-t='dark'>Dark</button>` +
  `<button type='button' data-t='beige'>Beige</button><button type='button' data-t='light'>Light</button></span></span>` +
  // Read aloud
  `<span class='rdvoice'><button type='button' class='va' aria-label='Read aloud'>🔊 Listen</button>` +
  `<button type='button' class='vb' aria-label='Back a sentence'>⏮</button><button type='button' class='vf' aria-label='Forward a sentence'>⏭</button>` +
  `<select class='vv' aria-label='Voice'>${(data.voices || []).map(v => `<option value='${esc(v.id)}'>${esc(v.name)}</option>`).join('')}</select>` +
  `<select class='vs' aria-label='Reading speed'>${[0.8, 0.9, 1, 1.1, 1.2, 1.35, 1.5].map(x => `<option value='${x}'>${x}×</option>`).join('')}</select></span>` +
  `<button type='button' class='pv' aria-label='Previous page'>‹</button><button type='button' class='nx' aria-label='Next page'>›</button></div>` +
  `<div class='rdmain'><div class='rdmsg'>Opening the book…</div></div>` +
  `<div class='rdfoot'><span class='chap'></span><input type='range' min='0' max='1' step='any' value='0' aria-label='Place in the book'><span class='pct'>0%</span></div>`);
const main = document.querySelector('.rdmain'), msg = document.querySelector('.rdmsg');
const THEMES = { dark: { bg: '#000', fg: '#d9d4ca', link: '#f8c1fe' },      // OLED: true black, the default
  beige: { bg: '#f6f0e4', fg: '#1d1a16', link: '#7a3b12' }, light: { bg: '#ffffff', fg: '#111111', link: '#1a4fa0' } };
const FONTS = { serif: 'Georgia, "Iowan Old Style", "Times New Roman", serif', palatino: '"Palatino Linotype", Palatino, "Book Antiqua", serif',
  sans: '"Segoe UI", system-ui, -apple-system, Roboto, sans-serif', dyslexic: '"Lexend Deca", "Lexend", system-ui, sans-serif' };
let prefs = { theme: 'dark', size: 100, font: '', voice: '', speed: 1 };
try { prefs = Object.assign(prefs, JSON.parse(localStorage.getItem('bkread-prefs') || '{}')); } catch (e) {}
let renderer = null;
function css() {
  const t = THEMES[prefs.theme] || THEMES.dark, f = FONTS[prefs.font];
  return `html { color-scheme: ${prefs.theme === 'dark' ? 'dark' : 'light'}; font-size: ${prefs.size}% !important; }
    html, body { background: ${t.bg} !important; color: ${t.fg} !important; }
    body { font-size: 1rem !important; }
    body *:not(img):not(svg):not(image):not(video) { color: inherit !important; background-color: transparent !important; }
    a, a * { color: ${t.link} !important; }
    ::selection, ::highlight(aloud) { background-color: ${prefs.theme === 'dark' ? 'rgba(90,233,254,.30)' : 'rgba(255,200,0,.45)'} !important; }
    p, li, blockquote { line-height: 1.6; }
    ${f ? `body, body *:not(code):not(pre) { font-family: ${f} !important; }` : ''}`;
}
function applyPrefs() {
  try { localStorage.setItem('bkread-prefs', JSON.stringify(prefs)); } catch (e) {}
  const t = THEMES[prefs.theme] || THEMES.dark;
  document.body.dataset.theme = prefs.theme;
  main.style.background = t.bg;
  document.querySelectorAll('.th button').forEach(b => b.setAttribute('aria-pressed', b.dataset.t === prefs.theme ? 'true' : 'false'));
  document.querySelector('.ff').value = prefs.font;
  renderer?.setStyles?.(css());
}
document.querySelectorAll('.fs').forEach(b => b.onclick = () => { prefs.size = Math.max(70, Math.min(220, prefs.size + 10 * +b.dataset.d)); applyPrefs(); });
document.querySelector('.ff').onchange = e => { prefs.font = e.target.value; applyPrefs(); };
document.querySelectorAll('.th button').forEach(b => b.onclick = () => { prefs.theme = b.dataset.t; applyPrefs(); });
applyPrefs();
function close() {
  if (window.parent !== window) window.parent.postMessage('books-close', location.origin);
  else if (history.length > 1) history.back();
  else location.href = '/books/library';
}
document.querySelector('.x').onclick = close;
addEventListener('keydown', e => { if (e.key === 'Escape') close(); });

if (!data.fmt) {
  msg.textContent = 'This book has no format the preview can open.';
} else if (data.fmt === 'PDF') {
  document.querySelector('.pv').hidden = document.querySelector('.nx').hidden = true;
  document.querySelector('.rdset').hidden = true;   // the browser's own PDF viewer draws the pages
  document.querySelector('.rdvoice').hidden = true;
  document.querySelector('.rdfoot').hidden = true;
  main.innerHTML = `<iframe title='${esc(data.title)}' src='${file}#view=FitH'></iframe>` +
    `<p style='position:absolute;bottom:6px;right:10px;margin:0;font-size:.75rem'><a href='${file}' target='_blank'>Open the PDF in its own tab</a></p>`;
} else {
  try {
    await import('/static/foliate/view.js');
    const view = document.createElement('foliate-view');
    main.prepend(view);
    await view.open(file);
    msg.remove();
    const r = view.renderer;
    r.setAttribute('flow', 'paginated');
    r.setAttribute('max-inline-size', '680px');
    r.setAttribute('max-column-count', '2');
    r.setAttribute('gap', '6%');
    r.setAttribute('margin', '40px');
    renderer = r;
    applyPrefs();
    let saveT = 0;
    const slider = document.querySelector('.rdfoot input'), pct = document.querySelector('.pct'), chap = document.querySelector('.chap');
    view.addEventListener('relocate', e => {
      const d = e.detail;
      slider.value = d.fraction || 0;
      pct.textContent = Math.round((d.fraction || 0) * 100) + '%';
      chap.textContent = d.tocItem?.label || '';
      if (data.save && d.cfi) {
        clearTimeout(saveT);
        saveT = setTimeout(() => fetch('/books/place', { method: 'POST', headers: hdr({ 'Content-Type': 'application/json' }), credentials: 'same-origin',
          body: JSON.stringify({ id: data.id, cfi: d.cfi, fraction: d.fraction || 0, chapter: d.tocItem?.label || '' }) }).catch(() => {}), 1500);
      }
    });
    slider.oninput = () => view.goToFraction(parseFloat(slider.value));
    document.querySelector('.pv').onclick = () => view.goLeft();
    document.querySelector('.nx').onclick = () => view.goRight();
    const keys = e => {
      if (e.key === 'ArrowLeft' || e.key === 'PageUp') view.goLeft();
      else if (e.key === 'ArrowRight' || e.key === 'PageDown' || e.key === ' ') view.goRight();
      else if (e.key === 'Escape') close();
    };
    addEventListener('keydown', keys);
    view.addEventListener('load', e => e.detail.doc.addEventListener('keydown', keys));
    if (data.place?.cfi) await view.init({ lastLocation: data.place.cfi }).catch(() => view.init({ showTextStart: true }));
    else await view.init({ showTextStart: true });
    readAloud(view, keys);
  } catch (err) {
    msg.innerHTML = `Couldn't open this book here (${esc(err.message || err)}).<br><a href='${file}' download>Download it instead</a>`;
  }
}

// ---- read aloud (book_voice.py) ----------------------------------------------------------------------------------
// The open chapter is cut into sentences in the browser; each passage (a sentence, or a few short ones together) is
// voiced on the PC only when it's about to be read, two ahead of the one playing, so nothing waits on the whole book.
// Where the voice pauses is saved per person (POST /books/place {aloud: true}) and shown on the book's card.
function readAloud(view, keys) {
  const $ = s => document.querySelector(s);
  const btn = $('.va'), vv = $('.vv'), vs = $('.vs'), chap = $('.chap');
  // no voices: hidden, unless the server says why (the template, when the voice engine isn't installed)
  if (!data.voices?.length) {
    if (!data.voice_off) { $('.rdvoice').hidden = true; return; }
    $('.rdvoice').innerHTML = `<button type='button' class='va' disabled title='${esc(data.voice_off)}'>🔊 Voice not installed</button>`;
    return;
  }
  if (![...vv.options].some(o => o.value === prefs.voice)) prefs.voice = data.voices[0].id;
  vv.value = prefs.voice; vs.value = String(prefs.speed);
  const audio = new Audio();
  const BLOCK = /^(P|H[1-6]|LI|BLOCKQUOTE|DD|DT|FIGCAPTION|TD|TH|PRE|DIV|SECTION|ARTICLE|ASIDE|HEADER|FOOTER|CAPTION|BODY)$/i;   // /i: XHTML books give lowercase tag names
  let rd = null, playing = false, gen = 0, cache = new Map(), firstPress = true, sinceSave = 0;

  function sentences(doc) {
    const out = [], seg = new Intl.Segmenter(doc.documentElement.lang || 'en', { granularity: 'sentence' });
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT,
      { acceptNode: n => n.parentElement?.closest('script,style,rt,noscript') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    let block = null, nodes = [], text = '', blk = 0;
    const at = (off, end) => {
      for (let i = nodes.length - 1; i >= 0; i--) {
        const x = nodes[i];
        if (end ? off > x.start : off >= x.start) return [x.n, Math.min(off - x.start, x.n.data.length)];
      }
      return [nodes[0].n, 0];
    };
    const flush = () => {
      if (text.trim()) for (const { segment, index } of seg.segment(text)) {
        if (!/[\p{L}\p{N}]/u.test(segment)) continue;
        const r = doc.createRange();
        const lead = segment.length - segment.trimStart().length, trail = segment.length - segment.trimEnd().length;
        r.setStart(...at(index + lead)); r.setEnd(...at(index + segment.length - trail, true));
        out.push({ text: segment.trim().replace(/\s+/g, ' '), range: r, blk });
      }
      nodes = []; text = ''; blk++;
    };
    for (let n; (n = walker.nextNode());) {
      let b = n.parentElement;
      while (b && !BLOCK.test(b.tagName)) b = b.parentElement;
      if (b !== block) { flush(); block = b; }
      nodes.push({ n, start: text.length }); text += n.data;
    }
    flush();
    const m = [];   // short sentences in one paragraph go together (fewer gaps)
    for (const s of out) {
      const last = m[m.length - 1];
      if (last && last.blk === s.blk && last.text.length + s.text.length < 220) {
        const r = last.range.cloneRange(); r.setEnd(s.range.endContainer, s.range.endOffset);
        m[m.length - 1] = { text: last.text + ' ' + s.text, range: r, blk: s.blk };
      } else m.push(s);
    }
    return m;
  }
  function load(c) {
    rd = { index: c.index, doc: c.doc, list: sentences(c.doc), i: 0 };
    for (const p of cache.values()) p.then(u => URL.revokeObjectURL(u), () => {});
    cache.clear();
  }
  function current() {
    const c = view.renderer.getContents()[0];
    if (c && (!rd || rd.doc !== c.doc)) load(c);
    return c;
  }
  async function fetchClip(text) {
    const r = await fetch('/books/voice', { method: 'POST', headers: hdr({ 'Content-Type': 'application/json' }), credentials: 'same-origin',
      body: JSON.stringify({ text, voice: prefs.voice, speed: prefs.speed }) });
    if (!r.ok) throw new Error((await r.text()) || r.status);
    return URL.createObjectURL(await r.blob());
  }
  function clip(i) {
    const k = rd.index + ':' + i + ':' + prefs.voice + ':' + prefs.speed;
    if (!cache.has(k)) {
      const p = fetchClip(rd.list[i].text); p.catch(() => {});
      cache.set(k, p);
      while (cache.size > 14) { const [ok, op] = cache.entries().next().value; cache.delete(ok); op.then(u => URL.revokeObjectURL(u), () => {}); }
    }
    return cache.get(k);
  }
  function show(range) {
    try {
      const w = rd.doc.defaultView;   // the sentence being read, lit up (CSS highlight; selection where that's missing)
      if (w.CSS?.highlights && w.Highlight) w.CSS.highlights.set('aloud', new w.Highlight(range));
      else { const sel = rd.doc.getSelection(); sel.removeAllRanges(); sel.addRange(range); }
      view.renderer.scrollToAnchor(range);
    } catch (e) {}
  }
  function setBtn(state) {
    btn.textContent = state === 'wait' ? '… Loading' : playing ? '⏸ Pause' : '🔊 Listen';
    btn.setAttribute('aria-pressed', playing ? 'true' : 'false');
    if ('mediaSession' in navigator) navigator.mediaSession.playbackState = playing ? 'playing' : 'paused';
  }
  function save(now) {
    if (!data.save || !rd || !rd.list[rd.i]) return;
    const loc = view.lastLocation || {};
    let cfi; try { cfi = view.getCFI(rd.index, rd.list[rd.i].range); } catch (e) { return; }
    fetch('/books/place', { method: 'POST', headers: hdr({ 'Content-Type': 'application/json' }), credentials: 'same-origin', keepalive: !!now,
      body: JSON.stringify({ id: data.id, aloud: true, cfi, fraction: loc.fraction || 0, chapter: loc.tocItem?.label || '',
        voice: prefs.voice, speed: prefs.speed }) }).catch(() => {});
  }
  async function playFrom(i) {
    const my = ++gen;
    playing = true; audio.pause();
    while (playing && my === gen) {
      if (i < 0) i = 0;
      if (i >= rd.list.length) {
        const idx = rd.index;
        await view.renderer.nextSection();
        const c = current();
        if (my !== gen) return;
        if (!c || c.index === idx) { playing = false; setBtn(); chap.textContent = 'The end of the book.'; return; }
        i = 0; continue;
      }
      rd.i = i; show(rd.list[i].range);
      for (let j = 1; j <= 2; j++) if (i + j < rd.list.length) clip(i + j);
      setBtn('wait');
      let url;
      try { url = await clip(i); } catch (e) { if (my === gen) { playing = false; setBtn(); chap.textContent = 'Voice: ' + e.message; } return; }
      if (my !== gen || !playing) return;
      audio.src = url;
      try { await audio.play(); } catch (e) { playing = false; setBtn(); chap.textContent = 'Press Listen to start.'; return; }
      setBtn();
      await new Promise(res => { audio.onended = res; audio.onpause = () => { if (!playing || my !== gen) res(); }; });
      if (my !== gen || !playing) return;
      if (++sinceSave >= 6) { sinceSave = 0; save(); }
      // a pause between paragraphs
      const trail = /(\.\s*\.\s*\.|…)["'”’)]*$/.test(rd.list[i].text);   // a passage ending on an ellipsis
      if (rd.list[i + 1]) {   // paragraph 1.7 s, ellipsis 0.55 s, else the end of a sentence 0.1 s;
                              // the clips come trimmed of their own silence (book_voice_worker.trim), so these are exact
        await new Promise(res => setTimeout(res, (rd.list[i + 1].blk !== rd.list[i].blk ? 1700 : trail ? 550 : 100) / prefs.speed));
        if (my !== gen || !playing) return;
      }
      i++;
    }
  }
  function visibleStart() {   // the first sentence on the page showing now
    const target = view.lastLocation?.range;
    if (!target) return 0;
    const i = rd.list.findIndex(s => { try { return target.comparePoint(s.range.endContainer, s.range.endOffset) >= 0; } catch (e) { return false; } });
    return i < 0 ? 0 : i;
  }
  function onPage(i) {
    const target = view.lastLocation?.range, s = rd?.list[i];
    try { return !!(target && s && target.comparePoint(s.range.startContainer, s.range.startOffset) === 0); } catch (e) { return false; }
  }
  async function play() {
    if (firstPress && data.voice?.cfi) {   // pick up where the voice last paused
      firstPress = false;
      try {
        const nav = await view.resolveNavigation(data.voice.cfi);
        await view.goTo(data.voice.cfi);
        current();
        const r = nav?.anchor?.(rd.doc);
        let i = r ? rd.list.findIndex(s => { try { return r.comparePoint(s.range.endContainer, s.range.endOffset) >= 0; } catch (e) { return false; } }) : -1;
        return playFrom(i < 0 ? visibleStart() : i);
      } catch (e) {}
    }
    firstPress = false;
    current();
    playFrom(onPage(rd.i) ? rd.i : visibleStart());
  }
  function pause() { playing = false; gen++; audio.pause(); setBtn(); save(true); }
  btn.onclick = () => playing ? pause() : play();
  const skip = d => { if (!rd) current(); const i = Math.max(0, Math.min(rd.list.length - 1, rd.i + d)); if (playing) playFrom(i); else { rd.i = i; show(rd.list[i].range); } };
  $('.vb').onclick = () => skip(-1);
  $('.vf').onclick = () => skip(1);
  vv.onchange = () => { prefs.voice = vv.value; applyPrefs(); if (playing) playFrom(rd.i); };
  vs.onchange = () => { prefs.speed = parseFloat(vs.value); applyPrefs(); if (playing) playFrom(rd.i); };
  addEventListener('keydown', e => { if (e.key === 'p' && !e.target.closest?.('select,input')) btn.click(); });
  addEventListener('pagehide', () => { if (playing) save(true); });
  if ('mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: data.title, artist: (data.authors || []).join(', ') });
    navigator.mediaSession.setActionHandler('play', () => { if (!playing) play(); });
    navigator.mediaSession.setActionHandler('pause', () => { if (playing) pause(); });
    navigator.mediaSession.setActionHandler('nexttrack', () => skip(1));
    navigator.mediaSession.setActionHandler('previoustrack', () => skip(-1));
  }
  if (data.voice?.cfi) btn.title = 'Picks up where the voice paused' + (data.voice.chapter ? ': ' + data.voice.chapter : '');
  window.__aloud = () => rd;   // for checking the passages from the console
  if (new URLSearchParams(location.search).get('listen')) play();
}
