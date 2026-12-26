"""Cửa sổ Chrome riêng để phát video: hồ sơ tạm, chỉ điều khiển từ máy này. Tắt tiếng trừ khi đo giọng nói."""
import base64
import json
import os
import socket
import struct
import subprocess
import time
import urllib.request

from common import DATA

BINARY = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9334
PROFILE = DATA / "chrome"


def _pages():
    return [t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=3))
            if t["type"] == "page"]


class Chrome:
    def __init__(self, url: str, sound: bool = False):
        PROFILE.mkdir(parents=True, exist_ok=True)
        self.process = subprocess.Popen(
            [BINARY, f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
             *(() if sound else ("--mute-audio",)),
             f"--remote-debugging-port={PORT}", "--remote-debugging-address=127.0.0.1", "--lang=en",
             "--autoplay-policy=no-user-gesture-required", "--window-position=120,60", "--window-size=1120,780",
             f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                path = _pages()[0]["webSocketDebuggerUrl"].split(str(PORT), 1)[1]
                break
            except (OSError, IndexError):
                time.sleep(0.25)
        else:
            raise SystemExit("Không mở được Chrome.")
        self.sock = socket.create_connection(("127.0.0.1", PORT), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        self.count = 0

    def _read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            part = self.sock.recv(n - len(data))
            if not part:
                raise ConnectionError("Chrome đã đóng")
            data += part
        return data

    def call(self, method: str, **params):
        self.count += 1
        body, mask = json.dumps({"id": self.count, "method": method, "params": params}).encode(), os.urandom(4)
        n = len(body)
        size = bytes([128 | n]) if n < 126 else (
            bytes([254]) + struct.pack(">H", n) if n < 65536 else bytes([255]) + struct.pack(">Q", n))
        self.sock.sendall(b"\x81" + size + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(body)))
        while True:
            message = b""
            while True:
                first, second = self._read(2)
                n = second & 127
                if n == 126:
                    n = struct.unpack(">H", self._read(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._read(8))[0]
                message += self._read(n)
                if first & 128:
                    break
            if first & 15 == 1:
                reply = json.loads(message)
                if reply.get("id") == self.count:
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply["result"]

    def js(self, code: str):
        r = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True, userGesture=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r["result"].get("value")

    def close(self):
        self.process.terminate()
        self.process.wait(10)
