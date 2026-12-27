"""Chạy phần xử lý chữ của bản Mac trên các câu mẫu, ghi kết quả ra mau/chu.json để bản Swift so lại.

    .venv/bin/python ios/Core/Tests/tao-mau.py
"""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE.parents[2] / "tests")]

import test_text  # noqa: E402
from man_dich.speech.session import Growing, Sentences  # noqa: E402
from man_dich.style import SubtitleStyle  # noqa: E402
from man_dich.textutil import Line, SubtitleTracker, compare, group_blocks, join_text, normalize  # noqa: E402

SAID = [
    "We left the harbour before sunrise. Nobody said a word, and the captain kept looking at the old map, as if it "
    "could answer him. Then the wind changed at 10:30. Was that strange? Perhaps it was, but I was not afraid.",
    "今日は天気がいいですね。一緒に散歩に行きませんか？それとも、家で映画を見ましょうか。昨日の夜は友達と一緒に食事をしましたが、とても楽しかったです。また行きたいですね。",
    "我们明天早上八点出发，请不要迟到。他昨天在那家商店里花了100块钱买东西，你知道吗？这件事情我们已经等了三个月才有结果。",
]
pick = random.Random(7)


def garble(text: str) -> str:
    """Sửa vài chữ, như lúc OCR đọc nhầm."""
    out = list(text)
    for _ in range(pick.choice([0, 1, 1, 2, 4])):
        i = pick.randrange(len(out))
        out[i] = pick.choice(["", " ", "i", "l", "1", "O", "m", "ん", "人", ".", "?", out[i] * 2, out[i].swapcase()])
    return "".join(out)


def texts() -> list[str]:
    pairs = next(m for m in test_text.test_compare.pytestmark).args[1]
    base = [t for p in pairs for t in p[:2]] + [s for t in SAID for s in t.replace("。", "。\n").replace(". ", ".\n").split("\n") if s]
    return base + ["Où êtes-vous allés cet été ?", "Die Straße ist größer.", "안녕하세요 여러분", "", "...", "①２ｱ"]


def tracker_runs() -> list:
    runs, lines = [], [t for t in texts() if t]
    for _ in range(60):
        reads = []
        for line in pick.sample(lines, 4):
            reads += [garble(line) if pick.random() < 0.3 else line for _ in range(pick.randint(1, 9))]
            reads += [""] * pick.choice([0, 0, 1, 3])
        tracker, sure = SubtitleTracker(), [pick.random() < 0.3 for _ in reads]
        runs.append([[r, s, tracker.feed(r, s)] for r, s in zip(reads, sure)])
    return runs


def style_runs() -> list:
    runs = []
    for _ in range(40):
        style, steps = SubtitleStyle(), []
        h, centre, bottom = pick.uniform(25, 60), pick.uniform(500, 900), pick.uniform(150, 240)
        fixed = [(20, 165, 260, 190), (1100, 20, 1450, 60)][:pick.randint(0, 2)]
        for _ in range(25):
            boxes = list(fixed)
            for row in range(pick.choice([0, 1, 1, 2])):
                w, y = pick.uniform(100, 900), bottom - row * h * 1.3 + pick.uniform(-2, 2)
                boxes.append((centre - w / 2, y - h, centre + w / 2, y))
            if pick.random() < 0.3:
                x, y = pick.uniform(0, 1000), pick.uniform(0, 200)
                boxes.append((x, y, x + pick.uniform(50, 400), y + pick.uniform(15, 70)))
            chosen, learn = style.select(boxes, 1.2), pick.random() < 0.7
            if learn:
                style.learn()
            steps.append([boxes, chosen, learn])
        runs.append(steps)
    return runs


def sentence_runs() -> list:
    runs = []
    for text in SAID * 4:
        sentences, steps, at = Sentences(), [], 0
        while at < len(text):
            end = min(len(text), at + pick.randint(20, 90))
            for stop in range(at + 8, end, 9):
                draft = garble(text[at:stop]) if pick.random() < 0.2 else text[at:stop]
                steps.append(["grow", draft, *sentences.grow(draft), sentences.settled])
            goes_on = end < len(text) and pick.random() < 0.8
            steps.append([goes_on, text[at:end], *sentences.finish(text[at:end], goes_on, True), sentences.settled])
            at = end
        runs.append(steps)
    return runs


def growing_runs() -> list:
    """Bản dịch giả: mỗi lần dịch dài thêm một đoạn, thỉnh thoảng đổi ý ở cuối."""
    runs = []
    for source, result in zip(SAID * 6, (SAID[1:] + SAID[:1]) * 6):
        now, steps = Growing(1), []
        for part in range(1, 9):
            said, text = source[:len(source) * part // 8], result[:len(result) * part // 8]
            if pick.random() < 0.3:
                said = garble(said)
            if pick.random() < 0.5:
                text = text[:-6] + garble(text[-6:])
            certain = said[:len(said) * 2 // 3] if pick.random() < 0.5 else ""
            asked = [now.begin(said), now.behind(certain, said)]
            settled = pick.random() < 0.3
            steps.append([said, text, certain, settled, *asked, now.add(said, text, settled), now.shown])
        runs.append(steps)
    return runs


def block_runs() -> list:
    runs, words = [], [t for t in texts() if t]
    for _ in range(40):
        lines = []
        for _ in range(pick.randint(1, 4)):
            x, y, h = pick.uniform(0, 900), pick.uniform(0, 600), pick.uniform(20, 50)
            for _ in range(pick.randint(1, 4)):
                w, tall = pick.uniform(80, 500), h * pick.uniform(0.75, 1.25)
                lines.append([pick.choice(words), x, y, x + w, y + tall])
                y += tall + h * pick.uniform(-0.5, 0.7)
        pick.shuffle(lines)
        blocks = group_blocks([Line(*l, 1.0) for l in lines])
        runs.append([lines, [[b.text, b.x0, b.y0, b.x1, b.y1, b.line_height] for b in blocks]])
    return runs


all_texts = texts()
near = [(t, garble(t)) for t in all_texts if t for _ in range(6)]
data = {
    "normalize": [[t, normalize(t)] for t in all_texts],
    "compare": [[a, b, compare(a, b)] for a, b in list(zip(all_texts[::2], all_texts[1::2])) + near],
    "join": [[p, join_text(p)] for p in (pick.sample(all_texts, 3) for _ in range(20))],
    "tracker": tracker_runs(),
    "style": style_runs(),
    "sentences": sentence_runs(),
    "growing": growing_runs(),
    "blocks": block_runs(),
}
(HERE / "CoreTests/mau/chu.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
