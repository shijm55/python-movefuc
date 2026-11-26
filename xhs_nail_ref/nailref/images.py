"""图片保存与相似图去重（dHash）。"""
from __future__ import annotations

import io

from PIL import Image

DUP_THRESHOLD = 6  # 64 位哈希中不同的位数 <= 这个值就当作同一张图


def dhash(img: Image.Image, size: int = 8) -> str:
    g = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = g.tobytes()  # 灰度图每个像素 1 字节
    bits = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def is_duplicate(h: str, known: list[int], threshold: int = DUP_THRESHOLD) -> bool:
    v = int(h, 16)
    return any(bin(v ^ k).count("1") <= threshold for k in known)


def inspect(data: bytes) -> tuple[int, int, str] | None:
    """返回 (宽, 高, dhash)；Pillow 打不开时返回 None。"""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            return im.width, im.height, dhash(im)
    except Exception:
        return None


def to_jpeg(data: bytes) -> bytes | None:
    """把 avif/heic 等浏览器不一定能显示的格式转成 JPEG。"""
    try:
        with Image.open(io.BytesIO(data)) as im:
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=92)
            return buf.getvalue()
    except Exception:
        return None
