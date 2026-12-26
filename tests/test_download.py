"""Tải model từ một máy chủ giả trên máy này: đứt mạng, file sai, dừng giữa chừng."""
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import wait_until

from man_dich import download
from man_dich.app import Controller
from man_dich.config import Settings
from man_dich.translators.local import BIG_FILE_NAME, FILE_NAME, model_path

DATA = bytes(range(256)) * 20000  # 5,1 MB


class Server(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.asked, self.cuts, self.body, self.gate = [], [], DATA, None
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        start = int(self.headers["Range"].removeprefix("bytes=").removesuffix("-"))
        self.server.asked.append((self.path, start))
        partial = self.server.body is DATA
        body = self.server.body[start:] if partial else self.server.body
        self.send_response(206 if partial else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.server.cuts:
            body = body[:self.server.cuts.pop(0)]
        for i in range(0, len(body), 1 << 20):
            self.wfile.write(body[i:i + (1 << 20)])
            if self.server.gate:
                self.server.gate.wait(5)


@pytest.fixture
def server(monkeypatch):
    s = Server()
    good = hashlib.sha256(DATA).hexdigest()
    monkeypatch.setattr(download.Downloader, "HOST", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setattr(download.Downloader, "WAIT", 0.0)
    monkeypatch.setattr(download, "SOURCES",
                        {n: download.Source("nhom/kho", len(DATA), good) for n in download.SOURCES})
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield s
    s.shutdown()


def run(qapp, *names):
    d, progress, results = download.Downloader(list(names)), [], []
    d.progressed.connect(lambda done, total: progress.append((done, total)))
    d.finished.connect(results.append)
    d.start()
    assert wait_until(qapp, lambda: results, 20)
    return progress, results[0]


def test_only_models_of_the_chosen_engines_are_wanted():
    assert download.missing("local", "qwen") == [FILE_NAME, *download.QWEN]
    assert download.missing("local7b", "whisper") == [BIG_FILE_NAME, download.WHISPER]
    assert download.missing("google", "qwen") == list(download.QWEN)
    model_path().parent.mkdir()
    model_path().touch()
    assert download.missing("local", "whisper") == [download.WHISPER]


def test_sources_cover_every_model():
    assert set(download.SOURCES) == {FILE_NAME, BIG_FILE_NAME, *download.QWEN, download.WHISPER}
    assert download.gigabytes(sum(download.SOURCES[n].size for n in download.missing("local", "qwen"))) == "3,9"


def test_a_cut_connection_is_continued(qapp, server):
    server.cuts = [3_000_000, 0, 1_000_000]
    progress, error = run(qapp, FILE_NAME, download.WHISPER)
    assert error == "" and model_path().read_bytes() == model_path(download.WHISPER).read_bytes() == DATA
    assert server.asked[0] == (f"/nhom/kho/resolve/main/{FILE_NAME}", 0)
    assert [start > 0 for _, start in server.asked] == [False, True, True, True, False]
    assert progress[-1] == (2 * len(DATA), 2 * len(DATA)) and progress == sorted(progress)
    assert not list(model_path().parent.glob("*.part"))


def test_wrong_file_is_thrown_away(qapp, server):
    server.body = bytes(len(DATA))
    _, error = run(qapp, FILE_NAME)
    assert "bị sai" in error and not list(model_path().parent.iterdir())


def test_a_login_page_instead_of_the_file_is_an_error(qapp, server):
    server.body = b"<html>Wi-Fi</html>"
    _, error = run(qapp, FILE_NAME)
    assert "Kiểm tra mạng" in error and not model_path().exists()


def test_no_network(qapp, server):
    server.server_close()
    _, error = run(qapp, FILE_NAME)
    assert "Kiểm tra mạng" in error


def test_full_disk_is_told_before_downloading(qapp, server, monkeypatch):
    monkeypatch.setattr(download.shutil, "disk_usage", lambda path: type("U", (), {"free": 1e8}))
    _, error = run(qapp, FILE_NAME)
    assert "không đủ chỗ" in error and server.asked == []


def test_button_downloads_stops_and_goes_on(qapp, server, monkeypatch):
    c = Controller(Settings(engine="google", speech_model="whisper"), capturer=object(), has_permission=lambda: True)
    c.show_window()
    button, status = c.window.download_button, c.window.status
    assert button.isVisible() and button.text() == "Tải model còn thiếu (0,0 GB)"
    server.gate = threading.Event()
    button.click()
    assert button.text() == "Dừng tải model"
    assert wait_until(qapp, lambda: status.text().startswith("Đang tải model"), 5)
    button.click()
    server.gate.set()
    assert wait_until(qapp, lambda: c.downloader is None, 5)
    assert button.isVisible() and button.text().startswith("Tải model còn thiếu")
    button.click()
    assert wait_until(qapp, lambda: c.downloader is None, 5)
    assert model_path(download.WHISPER).read_bytes() == DATA and not button.isVisible()
    assert server.asked[-1][1] > 0
    c.shutdown()
