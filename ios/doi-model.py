#!/usr/bin/env python3
"""Đổi Hy-MT3 bản 1,25 bit của AngelSlim (kiểu STQ1_0) sang kiểu TQ1_0 hoặc TQ2_0 mà llama.cpp chính thức đọc được.

Không mất gì: cả ba kiểu đều là khối 256 trọng số -1, 0, +1 và một số nhân float16, chỉ khác cách xếp bit.
Cần numpy. Dùng: doi-model.py Hy-MT3-1.8B-1.25bit.gguf ra.gguf [tq1|tq2]
"""
import struct
import sys

import numpy as np

STQ1_0 = 44  # số hiệu trong file của AngelSlim
KINDS = {"tq1": (34, 54), "tq2": (35, 66)}  # số hiệu kiểu và số byte mỗi khối 256 trọng số
# Bốn trọng số (0, 1, 2 là -1, 0, +1) cho từng mã; bit 4 của mã là đổi dấu.
CODES = [0xA9, 0x89, 0x29, 0x09, 0xA6, 0x86, 0x26, 0x06, 0x9A, 0x92, 0x1A, 0x12, 0x6A, 0x62, 0x4A, 0x42,
         0x01, 0x21, 0x81, 0xA1, 0x04, 0x24, 0x84, 0xA4, 0x10, 0x18, 0x90, 0x98, 0x40, 0x48, 0x60, 0x68]
LANES = np.array([[c >> 2 * p & 3 for p in range(4)] for c in CODES], np.uint8)


def convert(blocks: np.ndarray, kind: str) -> np.ndarray:
    n = len(blocks)
    codes = np.stack([blocks[:, :32] & 15, blocks[:, :32] >> 4], 2).reshape(n, 64)
    signs = np.unpackbits(blocks[:, 32:40], axis=1, bitorder="little")
    x = LANES[codes | signs << 4].reshape(n, 4, 16, 4).transpose(0, 1, 3, 2).reshape(n, 256)
    if kind == "tq2":
        packed = (x.reshape(n, 2, 4, 32) << np.array([0, 2, 4, 6], np.uint8)[:, None]).sum(2, np.uint8)
        return np.concatenate([packed.reshape(n, 64), blocks[:, 40:]], 1)

    def pack(part, power):  # 5 (hoặc 4) trọng số vào một byte, làm tròn lên
        total = (part * np.array([81, 27, 9, 3, 1][:power], np.uint16)[:, None]).sum(1, np.uint16)
        return ((total * 256 + 242) // 243).astype(np.uint8)
    return np.concatenate([pack(x[:, :160].reshape(n, 5, 32), 5), pack(x[:, 160:240].reshape(n, 5, 16), 5),
                           pack(x[:, 240:].reshape(n, 4, 4), 4), blocks[:, 40:]], 1)


def main(source: str, target: str, kind: str = "tq1") -> None:
    data, at = np.memmap(source, np.uint8, "r"), 24
    number, size = KINDS[kind]

    def take(form: str) -> int:
        nonlocal at
        value, = struct.unpack_from("<" + form, data, at)
        at += struct.calcsize("<" + form)
        return value

    def text() -> bytes:
        nonlocal at
        length = take("Q")
        at += length
        return bytes(data[at - length:at])

    def skip(what: int):
        if what == 8:
            return text()
        if what == 9:
            inner, count = take("I"), take("Q")
            return [skip(inner) for _ in range(count)]
        return take("BbHhIif?__Qqd"[what])

    magic, _, tensors, pairs = struct.unpack_from("<4sIQQ", data)
    assert magic == b"GGUF"
    align = 32
    for _ in range(pairs):
        name, value = text(), skip(take("I"))
        if name == b"general.alignment":
            align = value
    head, infos = bytes(data[:at]), []
    for _ in range(tensors):
        name = text()
        shape = [take("Q") for _ in range(take("I"))]
        infos.append((name, shape, take("I"), take("Q")))
    start = -(-at // align) * align
    ends = {o: e for o, e in zip(sorted(i[3] for i in infos), sorted(i[3] for i in infos)[1:] + [len(data) - start])}
    out, table = 0, b""
    for name, shape, what, offset in infos:
        length = int(np.prod(shape)) // 256 * size if what == STQ1_0 else ends[offset] - offset
        table += struct.pack("<Q", len(name)) + name + struct.pack(f"<I{len(shape)}Q", len(shape), *shape)
        table += struct.pack("<IQ", number if what == STQ1_0 else what, out)
        out += -(-length // align) * align
    with open(target, "wb") as file:
        def pad():
            file.write(bytes(-file.tell() % align))
        file.write(head + table)
        pad()
        for name, shape, what, offset in infos:
            if what == STQ1_0:
                count = int(np.prod(shape)) // 256
                blocks = data[start + offset:start + offset + count * 42].reshape(count, 42)
                for i in range(0, count, 100_000):
                    file.write(convert(np.asarray(blocks[i:i + 100_000]), kind).tobytes())
            else:
                file.write(data[start + offset:start + ends[offset]].tobytes())
            pad()
    print(f"{sum(i[2] == STQ1_0 for i in infos)}/{len(infos)} phần đã đổi")


if __name__ == "__main__":
    main(*sys.argv[1:])
