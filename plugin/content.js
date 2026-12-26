// Hiện hai dòng phụ đề trên video YouTube, tra từ và danh sách câu đã qua.
'use strict';
(() => {
  const KEPT = 60; // số câu đã qua hiện trong danh sách
  let on = false;
  let loaded = null; // {id, lang, cues} của video đang xem, mỗi câu có thêm vi
  let loading = null; // id của video đang tải phụ đề
  let shown = -1;
  let pausedByUs = false;

  const el = (tag, name, text = '') => {
    const e = document.createElement(tag);
    e.className = name;
    e.textContent = text;
    return e;
  };
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  const player = () => document.getElementById('movie_player');
  const video = () => player()?.querySelector('video');
  const videoId = () => (location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : null);
  const adPlaying = () => player()?.classList.contains('ad-showing');

  // ---- Giao diện ----
  const root = el('div', 'mandich');
  const card = el('div', 'mandich-card');
  const lines = el('div', 'mandich-lines');
  const original = el('div', 'mandich-original');
  const translated = el('div', 'mandich-translated');
  const list = el('div', 'mandich-list');
  lines.append(original, translated);
  root.append(card, lines);
  card.hidden = lines.hidden = list.hidden = true;

  // Logo của Màn Dịch, cùng hình với man_dich/logo.svg của ứng dụng. Màu nằm trong content.css.
  const svg = (tag, attributes) => {
    const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [name, value] of Object.entries(attributes)) e.setAttribute(name, value);
    return e;
  };
  const logo = svg('svg', { class: 'mandich-logo', viewBox: '0 0 18 18', 'aria-hidden': 'true' });
  logo.append(
    svg('path', { d: 'M6 4.1L9 1.5L12 4.1' }),
    svg('rect', { x: 1.5, y: 7, width: 15, height: 6, rx: 2.6 }),
    svg('circle', { cx: 9, cy: 16.6, r: 1.3 }));

  const toggleButton = el('button', 'ytp-button mandich-button');
  toggleButton.title = 'Dịch phụ đề sang tiếng Việt';
  toggleButton.setAttribute('aria-label', toggleButton.title);
  toggleButton.append(logo);
  // Vẽ ☰ thay vì dùng chữ: chữ này nằm thấp hơn giữa dòng nên lệch với các nút của YouTube.
  const bars = svg('svg', { class: 'mandich-bars', viewBox: '0 0 24 24', 'aria-hidden': 'true' });
  bars.append(svg('path', { d: 'M4 7H20M4 12H20M4 17H20' }));
  const listButton = el('button', 'ytp-button mandich-button');
  listButton.title = 'Xem lại các câu đã qua';
  listButton.setAttribute('aria-label', listButton.title);
  listButton.append(bars);

  // Bấm vào phần của plugin thì trình phát không được hiểu là bấm tạm dừng.
  for (const part of [card, lines, list]) {
    for (const type of ['click', 'dblclick', 'mousedown', 'mouseup', 'pointerdown', 'pointerup', 'wheel']) {
      part.addEventListener(type, (e) => e.stopPropagation());
    }
  }

  function attach() {
    const subtitles = player()?.querySelector('.ytp-subtitles-button');
    if (!subtitles) return;
    if (subtitles.previousSibling !== toggleButton) subtitles.before(listButton, toggleButton);
    if (!player().contains(root)) player().append(root, list);
  }

  function refreshButtons() {
    toggleButton.setAttribute('aria-pressed', on);
    listButton.hidden = !loaded;
    player()?.classList.toggle('mandich-on', !!loaded);
  }

  function say(message) {
    original.textContent = '';
    translated.textContent = message;
    lines.hidden = false;
    const mine = message;
    setTimeout(() => { if (!loaded && translated.textContent === mine) lines.hidden = true; }, 8000);
  }

  // ---- Tải phụ đề ----
  function askPage() {
    let answer = null;
    addEventListener('mandich-tracks', (e) => { answer = JSON.parse(e.detail); }, { once: true });
    dispatchEvent(new CustomEvent('mandich-ask')); // page.js trả lời ngay trong lúc gọi
    return answer;
  }

  // YouTube chỉ trả phụ đề khi địa chỉ có mã "pot" do trình phát tạo ra, nên phải
  // đợi trình phát tự tải phụ đề một lần rồi lấy mã trong địa chỉ đó.
  const tokens = new Map();
  new PerformanceObserver((entries) => {
    for (const { name } of entries.getEntries()) {
      if (!name.includes('/api/timedtext')) continue;
      const params = new URL(name).searchParams;
      if (params.get('pot')) tokens.set(params.get('v'), params.get('pot'));
    }
  }).observe({ type: 'resource', buffered: true });

  async function tokenFor(id, track) {
    if (tokens.has(id)) return tokens.get(id);
    const wasOff = player().querySelector('.ytp-subtitles-button')?.getAttribute('aria-pressed') !== 'true';
    const show = (detail) => dispatchEvent(new CustomEvent('mandich-captions', { detail }));
    show(JSON.stringify({ languageCode: track.lang, ...(track.auto && { kind: 'asr' }) }));
    for (let i = 0; i < 50 && !tokens.has(id); i++) await sleep(200);
    if (wasOff && videoId() === id) show('');
    if (!tokens.has(id)) throw new Error('Không lấy được phụ đề từ YouTube. Hãy tải lại trang.');
    return tokens.get(id);
  }

  async function fetchCues(track, token, into) {
    const url = new URL(track.url, location.href);
    url.searchParams.set('fmt', 'json3');
    url.searchParams.set('c', 'WEB');
    url.searchParams.set('pot', token);
    if (into) url.searchParams.set('tlang', into);
    const response = await fetch(url);
    const text = await response.text();
    if (!response.ok || !text) throw new Error(`YouTube không trả phụ đề (mã ${response.status}).`);
    return parseCues(JSON.parse(text));
  }

  async function load(id) {
    loading = id;
    const gone = () => !on || videoId() !== id;
    try {
      let info = null;
      while (!info) {
        if (gone()) return;
        const answer = adPlaying() ? null : askPage();
        if (answer?.id === id) info = answer;
        else await sleep(300);
      }
      const picked = pickTracks(info.tracks, info.main, info.spoken);
      if (!picked) return say('Video này không có phụ đề tiếng nước ngoài để dịch.');
      const token = await tokenFor(id, picked.original);
      const cues = await fetchCues(picked.original, token);
      let problem = '';
      const vi = await (picked.translated
        ? fetchCues(picked.translated, token)
        : fetchCues(picked.original, token, TARGET)).catch((e) => { problem = e.message; return []; });
      if (gone()) return;
      for (const cue of cues) cue.vi = translationOf(cue, vi) || (problem && `Chưa dịch được. ${problem}`);
      loaded = { id, lang: picked.original.lang, cues };
      shown = -1;
      lines.hidden = true;
      refreshButtons();
    } catch (e) {
      if (!gone()) say(e.message);
    } finally {
      if (loading === id) loading = null;
    }
  }

  function unload() {
    loaded = null;
    shown = -1;
    closeCard();
    lines.hidden = list.hidden = true;
    refreshButtons();
  }

  // ---- Hiện câu theo thời gian ----
  function tick() {
    if (!loaded) return;
    const t = video()?.currentTime ?? 0;
    const i = lastStarted(loaded.cues, t);
    const cue = loaded.cues[i];
    lines.hidden = !cue || t >= cue.end || adPlaying();
    if (i === shown) return;
    shown = i;
    closeCard();
    if (cue) showCue(cue);
    if (!list.hidden) fillList();
  }

  function showCue(cue) {
    original.replaceChildren(...splitWords(cue.text, loaded.lang).map(({ text, word }) => {
      if (!word) return document.createTextNode(text);
      const e = el('span', 'mandich-word', text);
      e.addEventListener('click', () => lookUp(text));
      return e;
    }));
    translated.textContent = cue.vi;
  }

  // ---- Tra từ ----
  // Bộ dịch có sẵn trong Chrome từ bản 138, chạy trên máy. Lần đầu dùng một ngôn
  // ngữ, Chrome phải tải gói của nó nên câu trả lời đầu tiên có thể đến muộn.
  const translators = new Map();
  async function askChrome(word, lang) {
    const from = chromeLang(lang);
    if (!translators.has(from)) {
      translators.set(from, Translator.create({ sourceLanguage: from, targetLanguage: TARGET }));
    }
    try {
      return (await translators.get(from)).translate(word);
    } catch (e) {
      translators.delete(from);
      throw e;
    }
  }

  const toText = (html) => {
    const page = new DOMParser().parseFromString(html, 'text/html');
    page.querySelectorAll('style').forEach((e) => e.remove());
    return page.body.textContent.replace(/\s+/g, ' ').trim();
  };

  async function askWiktionary(word, lang) {
    for (const form of new Set([word, word.toLowerCase()])) {
      const response = await fetch(`https://en.wiktionary.org/api/rest_v1/page/definition/${encodeURIComponent(form)}`);
      if (response.status === 404) continue;
      if (!response.ok) throw new Error(response.status);
      const senses = parseSenses(await response.json(), lang, toText);
      if (senses.length) return senses;
    }
    return [];
  }

  async function lookUp(word) {
    const { lang } = loaded;
    if (!video().paused) {
      video().pause();
      pausedByUs = true;
    }
    const meaning = el('div', 'mandich-meaning', 'Đang tra…');
    const senses = el('div', 'mandich-senses', 'Đang tra Wiktionary…');
    const close = el('button', 'mandich-close', '✕');
    close.addEventListener('click', closeCard);
    card.replaceChildren(close, el('div', 'mandich-headword', word), meaning, senses);
    card.hidden = false;
    const slow = setTimeout(() => { meaning.textContent = 'Chrome đang chuẩn bị gói dịch, lần đầu có thể lâu…'; }, 3000);
    await Promise.all([
      askChrome(word, lang).then((text) => { meaning.textContent = text; }, () => { meaning.remove(); })
        .finally(() => clearTimeout(slow)),
      askWiktionary(word, lang).then(
        (found) => senses.replaceChildren(...(found.length ? found : ['Wiktionary không có từ này.']).map((s) => el('div', '', s))),
        () => { senses.textContent = 'Wiktionary chưa trả lời. Thử lại sau.'; }),
    ]);
  }

  function closeCard() {
    card.hidden = true;
    if (pausedByUs) video()?.play();
    pausedByUs = false;
  }

  // ---- Các câu đã qua ----
  function fillList() {
    const from = Math.max(0, shown + 1 - KEPT);
    list.replaceChildren(...loaded.cues.slice(from, shown + 1).map((cue) => {
      const row = el('button', 'mandich-row');
      row.append(el('span', 'mandich-time', clock(cue.start)), el('span', 'mandich-row-original', cue.text),
        el('span', 'mandich-row-translated', cue.vi));
      row.addEventListener('click', () => { video().currentTime = cue.start; });
      return row;
    }));
    if (shown < 0) list.append(el('div', 'mandich-empty', 'Chưa có câu nào.'));
    list.scrollTop = list.scrollHeight;
  }

  // ---- Bật, tắt, đổi video ----
  function check() {
    const id = videoId();
    if (loaded && (!on || loaded.id !== id)) unload();
    if (!id) return;
    attach();
    if (on && !loaded && loading !== id && tried !== id) {
      tried = id;
      load(id);
    }
  }
  let tried = null; // mỗi video chỉ tự tải một lần, muốn thử lại thì bấm nút

  toggleButton.addEventListener('click', () => {
    on = !on;
    tried = null;
    chrome.storage.local.set({ on });
    if (!on) lines.hidden = true;
    refreshButtons();
    check();
  });
  listButton.addEventListener('click', () => {
    list.hidden = !list.hidden;
    if (!list.hidden) fillList();
  });

  chrome.storage.local.get('on').then((saved) => {
    on = !!saved.on;
    refreshButtons();
    setInterval(check, 500);
    setInterval(tick, 100);
  });
})();
