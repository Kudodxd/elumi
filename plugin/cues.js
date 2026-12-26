// Phần tính toán, không đụng tới trang. Thử bằng: node --test plugin/cues.test.js
'use strict';
const TARGET = 'vi';

const baseLang = (lang) => lang.split('-')[0];

/** Đổi phụ đề json3 của YouTube thành [{start, end, text}], tính bằng giây. */
function parseCues(json) {
  const cues = [];
  for (const e of json.events || []) {
    if (!e.segs || e.aAppend) continue; // aAppend: dòng trống của phụ đề tự động
    const text = e.segs.map((s) => s.utf8 || '').join('').replace(/\s+/g, ' ').trim();
    if (!text) continue;
    const start = e.tStartMs / 1000;
    const end = start + (e.dDurationMs || 0) / 1000;
    const last = cues[cues.length - 1];
    if (last && last.start === start) { // hai người nói cùng lúc
      last.text += ' ' + text;
      last.end = Math.max(last.end, end);
      continue;
    }
    // Phụ đề tự động để câu cũ nằm lại khi câu mới đã hiện.
    if (last && last.end > start) last.end = start;
    cues.push({ start, end, text });
  }
  return cues;
}

/** Vị trí của câu cuối cùng đã bắt đầu ở giây t, -1 nếu chưa có câu nào. */
function lastStarted(cues, t) {
  let low = 0;
  let high = cues.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (cues[mid].start <= t) low = mid + 1;
    else high = mid;
  }
  return low - 1;
}

/** Bản dịch của một câu: câu dịch trùng thời gian với nó nhiều nhất. */
function translationOf(cue, translated) {
  let best = '';
  let most = 0;
  for (let i = Math.max(0, lastStarted(translated, cue.start)); i < translated.length; i++) {
    const other = translated[i];
    if (other.start >= cue.end) break;
    const shared = Math.min(cue.end, other.end) - Math.max(cue.start, other.start);
    if (shared > most) [best, most] = [other.text, shared];
  }
  return best;
}

/**
 * Chọn phụ đề gốc và phụ đề tiếng Việt do người làm, nếu có.
 * spoken: tiếng của đường tiếng gốc, chỉ có ở video lồng tiếng. Video khác thì phụ đề
 * tự động cho biết tiếng đang nói. main: vị trí phụ đề YouTube chọn sẵn.
 * Trả về null khi không có gì để dịch.
 */
function pickTracks(tracks, main, spoken) {
  const auto = tracks.find((t) => t.auto);
  const speech = spoken || auto?.lang;
  if (speech && baseLang(speech) === TARGET) return null;
  const foreign = tracks.filter((t) => baseLang(t.lang) !== TARGET);
  const said = foreign.filter((t) => speech && baseLang(t.lang) === baseLang(speech));
  const original = said.find((t) => !t.auto) || said[0] || foreign.find((t) => t === tracks[main]) || foreign[0];
  if (!original) return null;
  return { original, translated: tracks.find((t) => !t.auto && baseLang(t.lang) === TARGET) };
}

/** Tách câu thành từng từ, kể cả tiếng Nhật và tiếng Trung không có dấu cách. */
function splitWords(text, lang) {
  return [...new Intl.Segmenter(lang, { granularity: 'word' }).segment(text)]
    .map((s) => ({ text: s.segment, word: s.isWordLike }));
}

/** Lấy vài nghĩa đầu của từ trong câu trả lời của Wiktionary. toText bỏ thẻ HTML. */
function parseSenses(json, lang, toText) {
  return (json[baseLang(lang)] || []).slice(0, 3)
    .map((part) => part.definitions.map((d) => toText(d.definition)).filter(Boolean).slice(0, 2).join('; '))
    .filter(Boolean);
}

/** Mã ngôn ngữ mà bộ dịch của Chrome hiểu. */
const chromeLang = (lang) => (/^zh-(Hant|TW|HK)/.test(lang) ? 'zh-Hant' : baseLang(lang));

const clock = (t) => {
  const s = Math.floor(t);
  const two = (n) => String(n).padStart(2, '0');
  return (s >= 3600 ? Math.floor(s / 3600) + ':' + two(Math.floor(s / 60) % 60) : Math.floor(s / 60)) + ':' + two(s % 60);
};

if (typeof module !== 'undefined') {
  module.exports = { parseCues, lastStarted, translationOf, pickTracks, splitWords, parseSenses, chromeLang, clock };
}
