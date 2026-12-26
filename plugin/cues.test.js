'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { parseCues, lastStarted, translationOf, pickTracks, splitWords, parseSenses, chromeLang, clock } = require('./cues.js');

const event = (start, length, text, more) => ({ tStartMs: start, dDurationMs: length, segs: [{ utf8: text }], ...more });
const track = (lang, auto = false) => ({ lang, auto });

test('phụ đề tự động: bỏ dòng trống, câu cũ kết thúc khi câu mới bắt đầu', () => {
  const cues = parseCues({ events: [
    { tStartMs: 0, dDurationMs: 9000 },
    event(1000, 5000, 'hello\nthere'),
    event(3000, 3000, '\n', { aAppend: 1 }),
    event(3000, 2000, 'next'),
  ] });
  assert.deepEqual(cues, [{ start: 1, end: 3, text: 'hello there' }, { start: 3, end: 5, text: 'next' }]);
});

test('hai câu bắt đầu cùng lúc được ghép lại', () => {
  assert.deepEqual(parseCues({ events: [event(1000, 1000, 'A'), event(1000, 2000, 'B')] }),
    [{ start: 1, end: 3, text: 'A B' }]);
});

test('tìm câu theo thời gian', () => {
  const cues = [{ start: 1 }, { start: 3 }, { start: 7 }];
  assert.deepEqual([0.5, 1, 2.9, 3, 100].map((t) => lastStarted(cues, t)), [-1, 0, 0, 1, 2]);
});

test('bản dịch do người làm có thể lệch giờ với lời gốc', () => {
  const vi = [{ start: 0, end: 2.2, text: 'một' }, { start: 2.2, end: 5, text: 'hai' }];
  assert.equal(translationOf({ start: 2, end: 4 }, vi), 'hai');
  assert.equal(translationOf({ start: 6, end: 7 }, vi), '');
});

test('chọn phụ đề', () => {
  const ja = track('ja');
  const jaAuto = track('ja', true);
  const en = track('en');
  const vi = track('vi');
  assert.deepEqual(pickTracks([en, ja, jaAuto, vi], 0), { original: ja, translated: vi });
  assert.deepEqual(pickTracks([en, jaAuto], 0), { original: jaAuto, translated: undefined });
  assert.deepEqual(pickTracks([ja, en], 1), { original: en, translated: undefined });
  assert.deepEqual(pickTracks([en, ja, vi], 0, 'ja'), { original: ja, translated: vi }); // tiếng gốc Nhật, lồng tiếng Anh
  assert.deepEqual(pickTracks([en, vi], 0, 'ja'), { original: en, translated: vi });
  assert.equal(pickTracks([en], 0, 'vi'), null);
  assert.equal(pickTracks([track('vi', true)], 0), null);
  assert.equal(pickTracks([track('vi', true), en], 1), null);
  assert.equal(pickTracks([vi], 0), null);
  assert.equal(pickTracks([], undefined), null);
});

test('tách từ tiếng Anh và tiếng Nhật', () => {
  assert.deepEqual(splitWords("Don't go.", 'en').filter((s) => s.word).map((s) => s.text), ["Don't", 'go']);
  const ja = splitWords('私は学生です。', 'ja');
  assert.equal(ja.map((s) => s.text).join(''), '私は学生です。');
  assert.ok(ja.some((s) => s.word && s.text === '学生'));
});

test('đọc nghĩa của từ, chỉ lấy đúng ngôn ngữ của video', () => {
  const part = (...d) => ({ partOfSpeech: 'Noun', definitions: d.map((definition) => ({ definition })) });
  const json = { ja: [part('', '<b>movie</b>', 'film', 'thừa')], zh: [part('khác')] };
  assert.deepEqual(parseSenses(json, 'ja', (h) => h.replace(/<[^>]+>/g, '')), ['movie; film']);
  assert.deepEqual(parseSenses(json, 'ko', (h) => h), []);
});

test('mã ngôn ngữ cho bộ dịch của Chrome', () => {
  assert.deepEqual(['zh-Hans', 'zh-CN', 'zh-TW', 'en-US', 'ja'].map(chromeLang), ['zh', 'zh', 'zh-Hant', 'en', 'ja']);
});

test('ghi giờ', () => assert.deepEqual([5, 65, 3725.9].map(clock), ['0:05', '1:05', '1:02:05']));
