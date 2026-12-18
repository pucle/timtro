"""Nhập tay: người dùng dán nội dung (và link) các bài Facebook/web mà họ tự thấy -> tool phân tích, lọc giá, chấm điểm, gộp trùng.
Không cần đăng nhập Facebook, không cần tiện ích: dữ liệu do chính người dùng nhìn thấy và dán vào."""
import re

import fblink

URL_RX = re.compile(r"https?://[^\s<>\"')\]]+")
SPLIT_RX = re.compile(r"\n[ \t]*(?:-{3,}|={3,}|_{3,}|\*{3,})[ \t]*\n|\n[ \t]*\n[ \t]*\n+")
MAX_CHARS, MAX_BLOCKS = 60_000, 80


def parse_blocks(text):
    """Tách các bài: ngăn cách bằng dòng '---' (hoặc '===') hoặc 2 dòng trống liên tiếp. Mỗi bài: {text, link, web, only_link}."""
    text = (text or "").replace("\r", "")[:MAX_CHARS]
    out = []
    for part in SPLIT_RX.split("\n" + text + "\n"):
        part = part.strip()
        if not part:
            continue
        urls = URL_RX.findall(part)
        body = re.sub(r"[ \t]+", " ", URL_RX.sub(" ", part)).strip()
        fb = next((g for u in urls if "facebook.com" in u for g in [fblink.clean_link(u) or fblink.clean_photo(u)] if g), "")
        web = next((u.rstrip(".,;") for u in urls if "facebook.com" not in u), "")
        out.append({"text": body, "link": fb or web, "is_fb": bool(fb) or not web, "only_link": len(body) < 15})
        if len(out) >= MAX_BLOCKS:
            break
    return out
