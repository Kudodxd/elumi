"""Lấy phụ đề và địa chỉ video của các đoạn trong clips.json từ Wikimedia Commons.

Chỉ lưu phụ đề (chữ) vào benchmark/data. Video được phát thẳng từ Commons,
không tải về máy. Gọi chậm và chờ theo yêu cầu của máy chủ.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from common import CLIPS, DATA

HEADERS = {"User-Agent": "subtitle-benchmark/0.1"}
API = "https://commons.wikimedia.org/w/api.php?"


def get(url: str) -> bytes:
    for _ in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(min(60, int(e.headers.get("Retry-After") or 10)))
    raise SystemExit("Commons yêu cầu chờ lâu hơn, chạy lại sau.")


def api(**params):
    return json.loads(get(API + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})))


def main():
    clips = [c for c in json.loads(CLIPS.read_text())["clips"] if c["set"] != "B"]
    (DATA / "subs").mkdir(parents=True, exist_ok=True)
    files = sorted({c["file"] for c in clips})
    pages = api(action="query", prop="videoinfo", viprop="url|derivatives", titles="|".join("File:" + f for f in files))
    videos = {}
    for page in pages["query"]["pages"]:
        info = page["videoinfo"][0]
        small = [d["src"] for d in info.get("derivatives", []) if ".720p.vp9.webm" in d["src"]]
        small += [d["src"] for d in info.get("derivatives", []) if ".480p." in d["src"]]
        videos[page["title"][5:]] = (small or [info["url"]])[0]
    (DATA / "videos.json").write_text(json.dumps(videos, ensure_ascii=False, indent=1))
    wanted = sorted({(c["file"], code) for c in clips for code in (c["subtitle"], "vi")})
    for file, code in wanted:
        path = DATA / "subs" / f"{file}.{code}.srt"
        if path.exists():
            continue
        title = urllib.parse.quote(f"TimedText:{file}.{code}.srt")
        try:
            path.write_bytes(get(f"https://commons.wikimedia.org/w/index.php?title={title}&action=raw"))
        except urllib.error.HTTPError as e:
            if e.code == 404 and code == "vi":  # không phải video nào cũng có bản tiếng Việt
                continue
            raise
        print(path.name, path.stat().st_size, flush=True)
        time.sleep(1.5)


if __name__ == "__main__":
    main()
