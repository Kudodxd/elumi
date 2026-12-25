"""Bộ B: video YouTube có phụ đề in sẵn trong hình. Chỉ phát trong trình duyệt.

    youtube.py look  ID  giây [giây ...]   chụp vài khung hình của trang để xem trước
    youtube.py frames ID                   dừng ở từng mốc 0,2 giây, chụp dải phụ đề

`frames` chụp nội dung trang qua Chrome (không chụp màn hình), cắt đoạn theo
điểm ảnh của chữ chứ không dùng OCR, rồi ghép mỗi đoạn một dòng ảnh để đọc
bằng mắt. Đáp án ghi vào data/truth/ID.json: [[bắt đầu, kết thúc, "chữ"], …].
"""
import argparse
import base64
import json
import time

import cv2
import numpy as np
from chrome import Chrome
from common import CLIPS, DATA

STEP = 0.2

PREPARE = """(()=>{const p=document.getElementById('movie_player'),v=document.querySelector('video');
 if(!p||!v)return {ok:false,text:document.body.innerText.slice(0,300)};
 v.muted=true; try{p.unloadModule('captions');p.setOption&&p.setOption('captions','track',{})}catch(e){}
 const r=v.getBoundingClientRect();
 return {ok:v.readyState>=2,ad:!!document.querySelector('.ad-showing'),t:v.currentTime,d:v.duration,title:document.title,
  cc:document.querySelector('.ytp-subtitles-button')?.getAttribute('aria-pressed'),
  box:[r.x,r.y,r.width,r.height],origin:[screenX,screenY+outerHeight-innerHeight],text:''}})()"""


def open_video(chrome, url: str) -> dict:
    """Chờ video sẵn sàng và quảng cáo chạy hết. Gặp trang đòi đăng nhập thì dừng."""
    chrome.call("Page.navigate", url=url)
    for _ in range(100):
        time.sleep(1)
        try:
            s = chrome.js(PREPARE)
        except RuntimeError:
            continue
        if any(w in s["text"] for w in ("Sign in to confirm", "not a bot", "consent.youtube")):
            raise SystemExit("YouTube đòi đăng nhập hoặc kiểm tra người dùng. Dừng, không tìm cách vượt qua.")
        if s["ok"] and not s["ad"]:
            chrome.js("document.querySelector('video').pause()")
            return s
    raise TimeoutError("video YouTube chưa sẵn sàng")


def seek(chrome, t: float):
    chrome.js(f"""new Promise(done=>{{const v=document.querySelector('video');
      const ok=()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(1)));
      v.addEventListener('seeked',ok,{{once:true}});v.currentTime={t};setTimeout(ok,8000)}})""")


def shoot(chrome, box) -> np.ndarray:
    x, y, w, h = box
    data = chrome.call("Page.captureScreenshot", format="jpeg", quality=90,
                       clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})["data"]
    return cv2.imdecode(np.frombuffer(base64.b64decode(data), np.uint8), cv2.IMREAD_COLOR)


def strip_box(video_box, strip):
    x, y, w, h = video_box
    return [x + strip[0] * w, y + strip[1] * h, strip[2] * w, strip[3] * h]


def text_mask(bgr: np.ndarray) -> np.ndarray:
    """Điểm ảnh rất sáng nằm sát điểm ảnh tối: nét chữ sáng có viền."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    dark = cv2.dilate((gray < 70).astype(np.uint8), np.ones((5, 5), np.uint8))
    return (gray > 200) & (dark > 0)


def segments(masks) -> list[list[int]]:
    """Gom các khung hình liền nhau có nét chữ gần như trùng nhau."""
    groups = [[0, 0]]
    for i in range(1, len(masks)):
        a, b = masks[i - 1], masks[i]
        both, either = np.count_nonzero(a & b), np.count_nonzero(a | b)
        if either < 60 or both / either > 0.55:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    return groups


def frames(chrome, clip):
    info = open_video(chrome, clip["file"])
    box = strip_box(info["box"], clip["strip"])
    folder = DATA / "frames" / clip["id"]
    folder.mkdir(parents=True, exist_ok=True)
    times = [round(clip["start"] + i * STEP, 2) for i in range(int(clip["length"] / STEP) + 1)]
    images = []
    for t in times:
        seek(chrome, t)
        images.append(shoot(chrome, box))
    groups = segments([text_mask(m) for m in images])
    rows = []
    for n, (a, b) in enumerate(groups):
        image = images[(a + b) // 2].copy()
        cv2.putText(image, f"{n}: {times[a]:.1f}-{times[b] + STEP:.1f}", (4, 16), 0, 0.5, (0, 255, 255), 1)
        rows.append(image)
    for i in range(0, len(rows), 12):
        cv2.imwrite(str(folder / f"to-{i // 12:02d}.jpg"), np.vstack(rows[i:i + 12]))
    (folder / "doan.json").write_text(json.dumps([[times[a], round(times[b] + STEP, 2)] for a, b in groups]))
    print(clip["id"], info["title"], len(images), "khung hình,", len(groups), "đoạn")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["look", "frames"])
    parser.add_argument("clip")
    parser.add_argument("times", nargs="*", type=float)
    args = parser.parse_args()
    chrome = Chrome("about:blank")
    try:
        if args.action == "frames":
            frames(chrome, next(c for c in json.loads(CLIPS.read_text())["clips"] if c["id"] == args.clip))
            return
        info = open_video(chrome, "https://www.youtube.com/watch?v=" + args.clip)
        print({k: info[k] for k in ("title", "d", "cc", "box")})
        (DATA / "frames").mkdir(parents=True, exist_ok=True)
        shots = []
        for t in args.times:
            seek(chrome, t)
            shots.append(cv2.resize(shoot(chrome, info["box"]), (560, 315)))
        while len(shots) % 3:
            shots.append(np.zeros_like(shots[0]))
        cv2.imwrite(str(DATA / "frames" / f"xem-{args.clip}.jpg"),
                    np.vstack([np.hstack(shots[i:i + 3]) for i in range(0, len(shots), 3)]))
    finally:
        chrome.close()


if __name__ == "__main__":
    main()
