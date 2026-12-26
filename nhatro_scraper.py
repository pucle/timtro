"""
Lõi tìm + lọc nhà trọ trên Facebook (v2).

Nguồn dữ liệu (bật/tắt được):
  1. Tìm bài viết trên toàn Facebook theo khu vực + từ khóa (mục "Bài viết mới nhất")
  2. Tự tìm group liên quan -> vào từng group, tìm theo khu vực + cuộn feed
  3. Link group nhập tay (tùy chọn, mỗi dòng 1 link)
Lọc: giá, khu vực (không dấu, có alias), từ khóa, độ mới của tin.
Xuất: PDF (link bấm được) + HTML + CSV + ZIP.
Dùng Chrome thật của máy, đăng nhập thủ công 1 lần.
"""
import base64
import csv
import html
import io
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import fblink
import netutil
import relevance
import vnplace

BASE = Path(__file__).parent
OUT_DIR = BASE / "ketqua"
PROFILE_DIR = BASE / "chrome_profile"
CACHE_FILE = BASE / "nhom_da_tim.json"      # nhớ các group đã tìm được
DEBUG_PORT = 9222

MAX_COMMENT_CLICKS = 4
MAX_IMAGES = 12
PDF_IMAGES_PER_CARD = 3


# ---------------------------------------------------------------- CHUẨN HÓA / KHU VỰC
def norm(s):
    """Bỏ dấu, hạ chữ thường, chỉ giữ chữ-số, khoảng trắng đơn."""
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# Alias thêm cho một số khu vực hay gặp (khóa = dạng đã norm). Gõ gì cũng được, đây chỉ là bổ sung.
AREA_ALIASES = {
    "nam tu liem": ["my dinh", "me tri", "cau dien", "tay mo", "dai mo"],
    "bac tu liem": ["minh khai", "co nhue", "xuan dinh", "dong ngac", "thuy phuong", "lien mac"],
    "cau giay": ["dich vong", "nghia do", "mai dich", "yen hoa", "trung kinh", "quan hoa"],
    "thanh xuan": ["nga tu so", "khuong dinh", "khuong trung", "nhan chinh", "thuong dinh", "kim giang"],
    "hoang mai": ["linh dam", "dinh cong", "dai kim", "tuong mai", "vinh hung", "giap bat", "yen so"],
    "ha dong": ["van quan", "mo lao", "la khe", "yen nghia", "phu lam", "duong noi"],
    "hai ba trung": ["bach khoa", "bach mai", "minh khai", "vinh tuy", "truong dinh", "thanh nhan", "le thanh nghi", "ta quang buu"],
    "dong da": ["lang ha", "chua boc", "xa dan", "o cho dua", "nga tu so", "thai ha"],
    "bach kinh xay": ["bach kih xay", "bach kinh xay", "bach khoa", "dh bach khoa", "hust", "kinh te quoc dan",
                      "dai hoc xay dung", "dh xay dung", "nuce", "dai co viet", "tran dai nghia", "ta quang buu",
                      "le thanh nghi", "giai phong", "bach mai", "hong mai", "kim dong", "dinh cong", "giap bat",
                      "truong dinh", "tan mai", "gieng mut", "do thuan", "linh nam", "nam du", "tuong mai",
                      "dai tu", "vinh hung", "kim nguu", "lac trung", "minh khai"],
    "long bien": ["gia thuy", "ngoc lam", "sai dong", "viet hung", "thach ban"],
}

HANOI_DISTRICTS = ["Ba Đình", "Hoàn Kiếm", "Hai Bà Trưng", "Đống Đa", "Tây Hồ", "Cầu Giấy",
                   "Thanh Xuân", "Hoàng Mai", "Long Biên", "Nam Từ Liêm", "Bắc Từ Liêm", "Hà Đông",
                   "Thanh Trì", "Gia Lâm", "Đông Anh"]


DISTRICT_CENTERS = {   # tâm quận xấp xỉ (lat, lon) — chỉ dùng để biết quận nào "xa" khu vực đang tìm
    "Ba Đình": (21.0350, 105.8190), "Hoàn Kiếm": (21.0285, 105.8525), "Hai Bà Trưng": (21.0100, 105.8560),
    "Đống Đa": (21.0180, 105.8270), "Tây Hồ": (21.0700, 105.8230), "Cầu Giấy": (21.0330, 105.7920),
    "Thanh Xuân": (20.9930, 105.8110), "Hoàng Mai": (20.9750, 105.8530), "Long Biên": (21.0450, 105.8900),
    "Nam Từ Liêm": (21.0150, 105.7600), "Bắc Từ Liêm": (21.0700, 105.7650), "Hà Đông": (20.9650, 105.7700),
    "Thanh Trì": (20.9350, 105.8450), "Gia Lâm": (21.0300, 105.9500), "Đông Anh": (21.1400, 105.8500),
}
AREA_CENTERS = {"bach kinh xay": (21.0015, 105.8433, 2.0)}


HANOI_LAT, HANOI_LON = (20.55, 21.40), (105.28, 106.03)


def _hav(a, b):
    import math
    p = math.pi / 180
    h = (math.sin((b[0] - a[0]) * p / 2) ** 2
         + math.cos(a[0] * p) * math.cos(b[0] * p) * math.sin((b[1] - a[1]) * p / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def parse_areas(text):
    """'Cầu Giấy, Thanh Xuân' -> [{'label','aliases':[normed...]}]"""
    out = []
    for part in re.split(r"[,;\n]+", text or ""):
        label = part.strip()
        if not label:
            continue
        key = re.sub(r"^(quan|q|huyen|h|phuong|p)\s+", "", norm(label))
        aliases = [key] + AREA_ALIASES.get(key, [])
        item = {"label": label, "aliases": [a for a in dict.fromkeys(aliases) if a]}
        ctr = AREA_CENTERS.get(key)
        if not ctr:
            for d, (la, lo) in DISTRICT_CENTERS.items():
                if norm(d) == key:
                    ctr = (la, lo, 3.0)
        if ctr:
            item["center"], item["radius"] = (ctr[0], ctr[1]), ctr[2]
        out.append(item)
    return out


def match_areas(text, areas):
    """Trả về danh sách label khu vực xuất hiện trong text (so khớp theo từ, không dấu)."""
    if not areas:
        return []
    t = " " + norm(text) + " "
    hit = []
    for a in areas:
        if any(f" {al} " in t for al in a["aliases"]):
            hit.append(a["label"])
    return hit


def match_places(text, areas):
    """Tên địa điểm cụ thể (đường/phường/khu) được nhắc trong tin, lấy từ khu vực tạo theo trường + bán kính."""
    t = " " + norm(text) + " "
    out = []
    for a in areas:
        disp = a.get("display")
        if not disp:
            continue
        for al in a["aliases"]:
            if f" {al} " in t:
                p = disp.get(al)
                if p and p not in out:
                    out.append(p)
    return out[:4]


_OTHER_DISTRICTS = [norm(d) for d in HANOI_DISTRICTS]


def classify_area(text, areas):
    """Trả về (danh sách khu vực khớp, có_nên_giữ).
    Chế độ thường: GIỮ tin khớp khu vực HOẶC không nhắc quận nào. Chỉ loại khi tin nhắc rõ một quận
    NẰM XA khu vực (xa hơn bán kính + 4 km). Quận sát khu vực (vd Hoàng Mai, Hai Bà Trưng quanh Bách–Kinh–Xây) không bị loại."""
    hit = match_areas(text, areas)
    if hit or not areas:
        return hit, True
    if any(not a.get("center") for a in areas):
        return [], True                       # không biết vị trí khu vực -> không dám loại
    if not all(HANOI_LAT[0] <= a["center"][0] <= HANOI_LAT[1] and HANOI_LON[0] <= a["center"][1] <= HANOI_LON[1] for a in areas):
        return [], True                       # bảng "quận ở xa" chỉ dùng cho Hà Nội; tỉnh khác không loại theo tên quận
    t = " " + norm(text) + " "
    mentioned = [d for d in DISTRICT_CENTERS if f" {norm(d)} " in t]
    if not mentioned:
        return [], True
    near = any(_hav(a["center"], DISTRICT_CENTERS[d]) <= a.get("radius", 2.0) + 4.0 for a in areas for d in mentioned)
    return [], near


# ---------------------------------------------------------------- THỜI GIAN BÀI
def parse_age_days(s):
    """'3 giờ', '2 ngày', 'Hôm qua', '1 tuần', '5 tháng 11' ... -> số ngày (float) hoặc None."""
    if not s:
        return None
    t = norm(s)
    if re.search(r"\b(vua xong|just now)\b", t):
        return 0.0
    m = re.search(r"\b(\d+)\s*(phut|p|gio|h|hr|ngay|d|tuan|w|thang|nam|y)\b", t)
    if m:
        n, u = int(m.group(1)), m.group(2)
        if u in ("phut", "p"):
            return n / 1440
        if u in ("gio", "h", "hr"):
            return n / 24
        if u in ("ngay", "d"):
            return float(n)
        if u in ("tuan", "w"):
            return n * 7.0
        if u == "thang":
            return n * 30.0
        return n * 365.0
    if "hom nay" in t or "today" in t:
        return 0.0
    if "hom qua" in t or "yesterday" in t:
        return 1.0
    m = re.search(r"\b(\d{1,2}) (\d{1,2}) (\d{4})\b", t)
    if m:
        try:
            dt = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return max(0.0, (datetime.now() - dt).total_seconds() / 86400)
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2}) thang (\d{1,2})(?: (\d{4}))?", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        try:
            now = datetime.now()
            dt = datetime(int(y) if y else now.year, mo, d)
            if not y and dt > now:
                dt = dt.replace(year=now.year - 1)
            return max(0.0, (now - dt).total_seconds() / 86400)
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------- PARSE GIÁ / SĐT / ĐỊA CHỈ
PRICE_RE = re.compile(
    r"""(?ix)
    (?<![\d.,])
    (?:
        (?P<r1>\d{1,2})\s*(?:triệu|trieu|tr|củ)\s*rưỡi
      | (?P<m1>\d{1,2})\s*(?:triệu|trieu|tr|củ)(?![a-zà-ỹ])(?:\s*(?P<m2>\d{1,3})(?!\d|\s*(?:m2|m²|m\b|k\b|người|nguoi|phòng|phong|tầng|tang|lầu|lau|wc|pn|tháng|thang|ngày|ngay|đêm|dem|giờ|gio|tr\b|triệu|trieu|củ|chục|x\b|×)))?
      | (?P<mm1>\d{1,2})m(?P<mm2>[013-9]\d{0,2})?(?![\w²])
      | (?P<d1>\d{1,2}[.,]\d{1,2})\s*(?:triệu|trieu|tr|củ|m)(?![\w²])
      | (?P<kd>\d{1,2}[.,]\d{3})\s*k\b
      | (?P<k>\d{3,4})\s*(?:k|nghìn|ngàn)(?![a-zà-ỹ])
      | (?P<full>\d{1,3}(?:[.,]\d{3}){1,2})\s*(?:đ|d|vnđ|vnd|đồng)?
      | (?P<raw>\d{6,8})\b
    )
    """
)

# "Giá: 3.500", "Phòng 3,8 tháng" ... số trần không đơn vị nhưng đứng sau chữ giá/phòng
CTX_PRICE_RE = re.compile(
    r"(?i)(?:giá|gia|💰|phòng|phong|thuê|thue)(?P<gap>[^\n\d]{0,14})(?P<num>\d{1,2}[.,]\d{1,3})"
    r"(?![\d.,]|\s*(?:m2|m²|m\b|k\b|ng[àa]y|người|nguoi|/\s*(?:người|ng\b|khối|số|so\b|m)))")
CTX_BAD_GAP = re.compile(r"(?i)(điện|dien|nước|nuoc|net|wifi|xe|dịch vụ|dich vu|dv|rác|rac|cọc|coc)")


def _to_vnd(m):
    if m.group("r1"):
        return int(m.group("r1")) * 1_000_000 + 500_000
    if m.group("m1"):
        base = int(m.group("m1")) * 1_000_000
        frac = m.group("m2")
        if frac:
            base += int(frac.ljust(3, "0")[:3]) * 1000
        return base
    if m.group("mm1"):
        base = int(m.group("mm1")) * 1_000_000
        if m.group("mm2"):
            base += int(m.group("mm2").ljust(3, "0")[:3]) * 1000
        return base
    if m.group("d1"):
        return int(round(float(m.group("d1").replace(",", ".")) * 1_000_000))
    if m.group("kd"):
        return int(re.sub(r"[.,]", "", m.group("kd"))) * 1000
    if m.group("k"):
        return int(m.group("k")) * 1000
    if m.group("full"):
        return int(re.sub(r"[.,]", "", m.group("full")))
    if m.group("raw"):
        return int(m.group("raw"))
    return None


_DIM_CTX_AFTER = re.compile(r"^\s*[x×*]\s*\d")
_DIM_CTX_BEFORE = re.compile(r"(?i)(?:[x×*]\s*|(?:dt|diện tích|rộng|dài|ngang|sâu|cao|kích thước|mặt tiền|kt|cách|đường|hẻm|ngõ|lộ giới|tầm)(?:\s+[^\d\n]{0,14})?\s*[:：\-]?\s*)$")
_AREA_BEFORE_BARE_M = re.compile(r"(?i)(?:phòng|khép kín|studio|căn hộ|nhà|sử dụng|dtsd)[^\d\n]{0,14}$")
_DISCOUNT_BEFORE = re.compile(r"(?i)(?:giảm(?:\s+(?:hơn|tới|đến|mạnh|ngay|trực tiếp|được|còn))?\s*|giảm.{0,24}\btừ\s*)$")
_OLD_PRICE_AFTER = re.compile(r"^\s*xuống\b", re.I)
_RANGE_PRICE_RE = re.compile(r"(?i)(?<![\d.,])(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:triệu|trieu|tr|củ)?\s*(?:-|–|->|→|~|đến|tới)\s*(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:triệu|trieu|tr|củ)(?![a-zà-ỹ])")


def _is_dimension_m(text, m):
    """True nếu match dùng hậu tố mét 'm' trong ngữ cảnh kích thước/khoảng cách/diện tích (vd '3,5m x 15m', 'cách 50m', 'phòng 25m')."""
    raw = m.group(0).strip().lower()
    is_bare_m = bool(m.group("mm1")) or (bool(m.group("d1")) and raw.endswith("m"))
    if not is_bare_m:
        return False
    after = text[m.end():m.end() + 10]
    before = text[max(0, m.start() - 26):m.start()]
    if _DIM_CTX_AFTER.match(after) or _DIM_CTX_BEFORE.search(before):
        return True
    if m.group("mm1") and not m.group("mm2"):
        num_m = m.group("mm1")
        if _AREA_BEFORE_BARE_M.search(before):
            return True
        if re.search(rf"(?i)\b{re.escape(num_m)}\s*m[2²]\b", text):
            return True
    return False


def _is_discount_price(text, m):
    before = text[max(0, m.start() - 40):m.start()]
    after = text[m.end():m.end() + 14]
    return bool(_DISCOUNT_BEFORE.search(before) or _OLD_PRICE_AFTER.match(after))


_NON_MONTHLY_AFTER = re.compile(r"^\s*\d{0,3}\s*(?:(?:-|–|~|đến|tới)\s*\d+(?:[.,]\d+)?\s*(?:triệu|trieu|tr|củ|k)?\s*\d{0,3}\s*)?(?:/\s*(?:đêm|dem|ngày|ngay|giờ|gio|h\b)|(?:theo\s+(?:đêm|ngày|giờ))|(?:usd|\$|đô\b|eur\b))", re.I)


def _is_non_monthly_price(text, m):
    """True nếu giá tính theo đêm/ngày/giờ hoặc ngoại tệ USD/EUR (không phải giá thuê tháng VND)."""
    after = text[m.end():m.end() + 30]
    return bool(_NON_MONTHLY_AFTER.match(after))


_FURNITURE_LINE = re.compile(r"(?i)(?:tủ lạnh|tủ nhựa|tủ quần áo|tủ gỗ|nệm|đệm|pallet|quạt|tivi|\btv\b|bàn học|ghế|máy giặt|bếp từ|bếp ga|xe máy|xô nhựa|cây lau|pass đồ|thanh lý đồ)")
_ROOM_PRICE_HINT = re.compile(r"(?i)(?:phòng|trọ|thuê|giá phòng|giá thuê|pass trọ|pass phòng)")


def _is_furniture_price(text, m):
    """True nếu con số nằm trên dòng bán/pass đồ dùng kèm theo (vd 'tủ lạnh 1,1tr', 'Tủ nhựa 950k')."""
    line_start = text.rfind("\n", 0, m.start()) + 1
    before_line = text[line_start:m.start()]
    return bool(_FURNITURE_LINE.search(before_line) and not _ROOM_PRICE_HINT.search(before_line))


def extract_prices(text):
    hits = []
    covered = []
    for m in _RANGE_PRICE_RE.finditer(text):
        covered.append((m.start(), m.end()))
        if _is_non_monthly_price(text, m) or _is_furniture_price(text, m) or _is_discount_price(text, m):
            continue
        v1 = int(round(float(m.group(1).replace(",", ".")) * 1_000_000))
        v2 = int(round(float(m.group(2).replace(",", ".")) * 1_000_000))
        if 500_000 <= v1 <= 50_000_000 and 500_000 <= v2 <= 50_000_000:
            hits.append((m.start(), v1))
            hits.append((m.start() + 1, v2))

    def _in_covered(pos):
        return any(s <= pos < e for s, e in covered)

    for m in PRICE_RE.finditer(text):
        if _in_covered(m.start()):
            continue
        if _is_dimension_m(text, m) or _is_non_monthly_price(text, m) or _is_furniture_price(text, m) or _is_discount_price(text, m):
            continue
        v = _to_vnd(m)
        if v and 500_000 <= v <= 50_000_000:
            hits.append((m.start(), v))
    for m in CTX_PRICE_RE.finditer(text):
        if _in_covered(m.start("num")) or CTX_BAD_GAP.search(m.group("gap")):
            continue
        num = m.group("num")
        if re.fullmatch(r"\d{1,2}[.,]\d{3}", num):
            v = int(re.sub(r"[.,]", "", num)) * 1000        # 3.500 -> 3.500.000
        else:
            v = int(round(float(num.replace(",", ".")) * 1_000_000))   # 3,8 -> 3.800.000
        if 500_000 <= v <= 50_000_000:
            hits.append((m.start("num"), v))
    hits.sort(key=lambda x: x[0])
    return [v for _, v in hits]


PHONE_RE = re.compile(r"(?<![\d.])(?:\+?84|0)[\s.\-]?\d(?:[\s.\-]?\d){8,9}(?!\d)")


def extract_phones(text):
    """Nhận cả 0977.024.925 / 098 7842789 / 076 4848 367 / +84 ..."""
    out = []
    for m in PHONE_RE.finditer(text):
        d = re.sub(r"\D", "", m.group(0))
        if d.startswith("84"):
            d = "0" + d[2:]
        if len(d) in (10, 11) and d[:2] in ("02", "03", "05", "07", "08", "09") and d not in out:
            out.append(d)
    return out


def fmt_vnd(v):
    return f"{v:,}".replace(",", ".")


# ---- làm sạch văn bản lấy từ Facebook
_JUNK = dict.fromkeys(map(ord, "\u034f\u200b\u200c\u200d\u2060\ufeff"), None)
_UI_LINE = re.compile(
    r"(?i)^\s*(?:thích|trả lời|chia sẻ|xem thêm|ẩn bớt|tác giả|quản trị viên|người đóng góp nổi bật|fan cứng|"
    r"đã chỉnh sửa|viết bình luận.*|người tham gia ẩn danh\s*\d*|\d{1,3}|hôm qua|"
    r"\d+\s*(?:giây|phút|giờ|ngày|tuần|tháng|năm))\s*$")
_UI_TAIL = re.compile(r"(?is)\s*(?:\d+\s*(?:giây|phút|giờ|ngày|tuần|tháng|năm)\s*)?(?:hôm qua\s*)?"
                      r"thích\s+trả lời(?:\s+chia sẻ)?(?:\s+\d+)?\s*$")


def is_comment_raw(raw, link=""):
    return "comment_id=" in (link or "") or bool(_UI_TAIL.search((raw or "").strip()))


def clean_text(t):
    out = []
    for line in (t or "").splitlines():
        if "\u034f" in line:          # Facebook chèn ký tự nhiễu vào dòng siêu dữ liệu để chống cào -> bỏ cả dòng
            continue
        line = line.translate(_JUNK).rstrip()
        if _UI_LINE.match(line):
            continue
        out.append(line)
    s = "\n".join(out).strip()
    return _UI_TAIL.sub("", s).strip()


def drop_author(t):
    lines = t.split("\n")
    if len(lines) > 1 and len(lines[0]) <= 45 and not re.search(r"\d", lines[0]):
        return "\n".join(lines[1:]).strip()
    return t


ADDR_HINT = re.compile(r"(?i)(ngõ|ngách|ngo\b|số\s*\d|đường|phố|phường|xóm|thôn|\d+\s*/\s*\d+)")


def extract_address(text):
    m = re.search(r"(?im)(?:địa chỉ|đ/c|vị trí)\s*[:：\-–]\s*([^\n]{6,110})", text)
    if m:
        return m.group(1).strip(" .,;-")[:100]
    m = re.search(r"(?i)((?:ngõ|ngách)\s*\d+[^\n,.#;]{0,50}(?:,\s*[^\n,.#;]{2,30}){0,2})", text)
    if m:
        return m.group(1).strip(" ,")[:100]
    m = re.search(r"(?i)(\b\d+[a-z]?(?:/\d+)*\s*(?:phố|đường)\s+[^\n,.;\d]{3,30}(?:,\s*[^\n,.;\d]{3,25})?)", text)
    if m:
        return m.group(1).strip()[:100]
    for l in [x.strip() for x in text.splitlines() if x.strip()][:12]:
        if re.search(r"[📍🏠🏡]", l):
            l2 = re.sub(r"[📍⚡️🏠🏡🔥]", "", l).strip()
            if not re.match(r"(?i)khu vực", l2) and 6 <= len(l2) <= 110:
                return l2
    for l in [x.strip() for x in text.splitlines() if x.strip()][:12]:
        if ADDR_HINT.search(l) and 8 <= len(l) <= 90:
            return l
    return ""


# ---------------------------------------------------------------- CHROME THẬT
def find_browser():
    cands = []
    if os.name == "nt":
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                cands += [Path(root) / "Google/Chrome/Application/chrome.exe",
                          Path(root) / "Microsoft/Edge/Application/msedge.exe"]
    else:
        for n in ("google-chrome", "chrome", "chromium", "microsoft-edge"):
            w = shutil.which(n)
            if w:
                cands.append(Path(w))
        cands.append(Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    for c in cands:
        if c.exists():
            return str(c)
    return None


def browser_alive():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json/version", timeout=1)
        return True
    except Exception:
        return False


def open_browser(url="https://www.facebook.com/", log=print):
    if browser_alive():
        return True
    exe = find_browser()
    if not exe:
        raise RuntimeError("Không tìm thấy Chrome hoặc Edge. Hãy cài Google Chrome.")
    PROFILE_DIR.mkdir(exist_ok=True)
    subprocess.Popen([exe, f"--remote-debugging-port={DEBUG_PORT}",
                      f"--user-data-dir={PROFILE_DIR}", "--no-first-run",
                      "--no-default-browser-check", url])
    for _ in range(30):
        if browser_alive():
            return True
        time.sleep(0.5)
    raise RuntimeError("Không mở được Chrome. Hãy đóng hết cửa sổ Chrome của tool rồi thử lại.")


def is_login_page(page):
    u = page.url.lower()
    if "login" in u or "checkpoint" in u or "two_step" in u:
        return True
    try:
        return page.locator('input[name="pass"]').count() > 0
    except Exception:
        return False


# ---------------------------------------------------------------- URL TÌM KIẾM
def search_posts_url(q, recent=True):
    url = "https://www.facebook.com/search/posts/?q=" + urllib.parse.quote(q)
    if recent:
        inner = json.dumps({"name": "recent_posts", "args": ""}, separators=(",", ":"))
        flt = json.dumps({"recent_posts:0": inner}, separators=(",", ":"))
        url += "&filters=" + urllib.parse.quote(base64.b64encode(flt.encode()).decode())
    return url


def search_groups_url(q):
    return "https://www.facebook.com/search/groups/?q=" + urllib.parse.quote(q)


def group_search_url(gid, q):
    return f"https://www.facebook.com/groups/{gid}/search/?q=" + urllib.parse.quote(q)


def group_id_from_url(url):
    return fblink.group_id(url)


# ---------------------------------------------------------------- JS THU THẬP
JS_COLLECT = r"""
() => {
  const imgsOf = (root) => {
    const seen = new Set(); const out = [];
    root.querySelectorAll('img').forEach(i => {
      const own = i.closest('div[role="article"]');
      if (own && own !== root) return;
      const s = i.currentSrc || i.src || '';
      if (!/fbcdn|scontent/.test(s)) return;
      if (/emoji|static[.]xx|rsrc[.]php/.test(s)) return;
      const r = i.getBoundingClientRect();
      if (Math.max(i.naturalWidth, r.width) < 250 || Math.max(i.naturalHeight, r.height) < 150) return;
      if (!seen.has(s)) { seen.add(s); out.push(s); }
    });
    return out;
  };
  const res = []; let cseq = 0;
  document.querySelectorAll('[data-tt-i],[data-tt-c]').forEach(e => { e.removeAttribute('data-tt-i'); e.removeAttribute('data-tt-c'); });
  const pageGid = ((location.pathname.match(/\/groups\/([^\/]+)/) || [])[1]) || '';
  let arts = [...document.querySelectorAll('div[role="article"]')];
  if (!arts.length) {
    const set = new Set();
    document.querySelectorAll('div[data-ad-rendering-role="story_message"], div[data-ad-preview="message"], div[data-ad-comet-preview="message"]').forEach(m => {
      let el = m, found = null;
      for (let i = 0; i < 10 && el.parentElement; i++) {
        el = el.parentElement;
        if (el.hasAttribute('aria-posinset') || el.querySelector('a[href*="/posts/"], a[href*="permalink"]')) { found = el; break; }
      }
      set.add(found || (m.parentElement && m.parentElement.parentElement) || m);
    });
    arts = [...set];
  }
  arts.forEach(art => {
    if (art.parentElement && art.parentElement.closest('div[role="article"]')) return;
    const anchors = [...art.querySelectorAll('a[href]')];
    const isPost = (href) => {
      let u; try { u = new URL(href, location.origin); } catch (e) { return false; }
      if (!/(^|\.)facebook\.com$/.test(u.hostname)) return false;
      const p = u.pathname.replace(/\/{2,}/g, '/');
      if (/^\/(search|hashtag|watch|marketplace|events|help|policies|login|ads|reel)(\/|$)/i.test(p)) return false;
      if (/^\/groups\/[^\/]+\/(posts|permalink)\/[\w-]{6,}/i.test(p)) return true;
      if (/^\/(?!groups\/)[^\/]+\/posts\/[\w-]{6,}/i.test(p)) return true;
      if (/^\/share\/[pv]\//i.test(p)) return true;
      return /^\/(permalink|story)\.php$/.test(p) && !!u.searchParams.get('story_fbid');
    };
    const own = (a) => { const r = a.closest('div[role="article"]'); return !r || r === art; };
    const pa = anchors.find(a => own(a) && isPost(a.href) && !/[?&](reply_)?comment_id=/.test(a.href));
    const postLink = pa ? pa.href : '';
    const timeText = pa ? ((pa.innerText || '').trim().slice(0, 40) || pa.getAttribute('aria-label') || '') : '';
    const ga = anchors.find(a => /\/groups\/[^\/]+\/?$/.test(a.href.split('?')[0]) && (a.innerText || '').trim());
    const groupName = ga ? ga.innerText.trim().slice(0, 80) : '';
    const caption = [...art.querySelectorAll('div[data-ad-rendering-role="story_message"], div[data-ad-preview="message"], div[data-ad-comet-preview="message"]')]
        .map(e => e.innerText).join('\n') || '';
    const comments = [];
    art.querySelectorAll('div[role="article"]').forEach(c => {
      const cas = [...c.querySelectorAll('a[href]')];
      const a = cas.find(x => /[?&]comment_id=\d+/.test(x.href) && !/[?&]reply_comment_id=/.test(x.href))
             || cas.find(x => /[?&](reply_)?comment_id=\d+/.test(x.href));
      c.setAttribute('data-tt-c', String(cseq)); comments.push({text: c.innerText, link: a ? a.href : '', imgs: imgsOf(c), ci: cseq}); cseq++;
    });
    const cm = (art.innerText || '').match(/(\d+)\s*(?:bình luận|comments?)/i);
    const pha = anchors.find(a => own(a) && a.querySelector('img') && /\/photo(\.php)?[\/?]|\/photos\//.test(a.href));
    const gaa = anchors.find(a => /\/groups\/[^\/?#]+/.test(a.href));
    const gid = ((gaa && gaa.href.match(/\/groups\/([^\/?#]+)/)) || [])[1] || pageGid;
    art.setAttribute('data-tt-i', String(res.length));
    res.push({idx: res.length, photo: pha ? pha.href : '', gid: gid, link: postLink, time: timeText, group: groupName, ccount: cm ? parseInt(cm[1]) : 0,
              caption: caption || art.innerText.slice(0, 3000), imgs: imgsOf(art), comments});
  });
  return res;
}
"""


JS_TIME_ANCHORS = r"""
(el) => {
  const TIME = /^(\d+\s*(giây|phút|giờ|ngày|tuần|tháng|năm|min|mins|hrs|hr|days|day|wk|s|m|h|d|w|y)(?![\p{L}\d])|vừa xong|hôm qua|hôm nay|thứ\s|chủ nhật|just now|yesterday)/iu;
  el.querySelectorAll('[data-tt-a]').forEach(a => a.removeAttribute('data-tt-a'));
  let n = 0;
  el.querySelectorAll('a[href]').forEach(a => {
    const r = a.closest('div[role="article"]');
    if (r && r !== el) return;
    const t = (a.innerText || a.getAttribute('aria-label') || '').trim();
    if (t && t.length <= 26 && TIME.test(t)) { a.setAttribute('data-tt-a', String(n)); n++; }
  });
  return n;
}
"""


def _good_link(href, want_comment=False):
    g = fblink.clean_link(href or "")
    if g and (not want_comment or "comment_id=" in g):
        return g
    return ""


def _link_from_timestamp(page, loc, want_comment=False, allow_click=True):
    """Giống thao tác thủ công: rê chuột vào mốc thời gian (Facebook lúc đó mới gắn link thật), đọc link;
    không được thì bấm giữ Ctrl để mở bài ở thẻ mới và đọc địa chỉ."""
    try:
        n = loc.evaluate(JS_TIME_ANCHORS)
    except Exception:
        return ""
    for i in range(min(int(n or 0), 3)):
        a = loc.locator(f'a[data-tt-a="{i}"]').first
        try:
            a.hover(timeout=1500)
            time.sleep(0.3)
            g = _good_link(a.evaluate("e => e.href"), want_comment)
            if g:
                return g
        except Exception:
            continue
    if allow_click and int(n or 0):
        a = loc.locator('a[data-tt-a="0"]').first
        try:
            with page.context.expect_page(timeout=4000) as np:
                a.click(modifiers=["Control"], timeout=1500)
            newp = np.value
            try:
                newp.wait_for_load_state("domcontentloaded", timeout=8000)
                g = _good_link(newp.url, want_comment)
            finally:
                newp.close()
            if g:
                return g
        except Exception:
            pass
    return ""


def fill_links(page, items, cfg, log=None):
    """Bổ sung link CHÍNH XÁC cho bài/bình luận Facebook còn thiếu (chỉ tin có giá trong khoảng, tối đa vài chục thao tác mỗi lượt)."""
    if not cfg.get("resolve_links", True) or not items:
        return items
    cache = cfg.setdefault("_lk", {})
    budget = cfg.get("link_budget", 14)
    pmin, pmax = cfg["pmin"], cfg["pmax"]

    def worth(text):
        return any(pmin <= v <= pmax for v in extract_prices(clean_text(text)))

    def key(text):
        return norm(clean_text(text))[:140]

    page_gid = group_id_from_url(page.url) if page else ""
    for it in items:
        k = key(it["caption"])
        if not fblink.clean_link(it.get("link", "")):
            if cache.get(k):
                it["link"] = cache[k]
            elif cache.get(k) is None and budget > 0 and worth(it["caption"]):
                budget -= 1
                got = ""
                try:
                    loc = page.locator(f'[data-tt-i="{it["idx"]}"]').first
                    got = _link_from_timestamp(page, loc, allow_click=False)
                    if not got:
                        got = fblink.from_photo(it.get("photo", ""), it.get("gid") or page_gid)
                        if got and not fblink.clean_link(got):      # chỉ có link ảnh -> giữ riêng, ưu tiên thử bấm mốc thời gian
                            it["photo_link"] = got
                            got = _link_from_timestamp(page, loc, allow_click=True) if budget > 0 else ""
                except Exception:
                    got = ""
                cache[k] = got or ""
                if got:
                    it["link"] = got
        if cfg.get("with_comments"):
            for c in it.get("comments", []):
                if "comment_id=" in (c.get("link") or "") and fblink.clean_link(c["link"]):
                    continue
                ck = "c:" + key(c["text"])
                if cache.get(ck):
                    c["link"] = cache[ck]
                elif cache.get(ck) is None and budget > 0 and worth(c["text"]):
                    budget -= 1
                    try:
                        loc = page.locator(f'[data-tt-c="{c["ci"]}"]').first
                        got = _link_from_timestamp(page, loc, want_comment=True, allow_click=False)
                    except Exception:
                        got = ""
                    cache[ck] = got or ""
                    if got:
                        c["link"] = got
    return items


JS_STATE = r"""
() => ({url: location.href, title: document.title,
  articles: document.querySelectorAll('div[role="article"]').length,
  messages: document.querySelectorAll('div[data-ad-rendering-role="story_message"], div[data-ad-preview="message"], div[data-ad-comet-preview="message"]').length,
  feed: !!document.querySelector('[role="feed"]'), main: !!document.querySelector('[role="main"]'),
  login: !!document.querySelector('input[name="pass"], form[action*="login"]'),
  text: ((document.body && document.body.innerText) || '').slice(0, 500)})
"""


def fb_state(page):
    try:
        return page.evaluate(JS_STATE) or {}
    except Exception as e:  # noqa
        return {"url": getattr(page, "url", ""), "error": str(e)[:100]}


FB_MSG = {
    "ok": "Facebook hiển thị bài bình thường.",
    "login": "Facebook đang đòi đăng nhập lại: phiên không dùng được từ máy chủ (thường do khác thiết bị/IP). Hãy kết nối lại bằng cookie mới, ưu tiên đặt máy chủ ở Việt Nam.",
    "checkpoint": "Facebook yêu cầu xác minh tài khoản (checkpoint). Hãy mở tài khoản đó trên điện thoại/máy tính, xác minh xong rồi kết nối lại.",
    "blocked": "Facebook đang tạm giới hạn tài khoản/IP này (quét quá nhiều hoặc nghi tự động). Hãy nghỉ vài giờ hoặc dùng tài khoản khác.",
    "unsupported": "Facebook coi trình duyệt của máy chủ là không được hỗ trợ/đáng ngờ và không hiển thị bài.",
    "empty": "Facebook tải được trang nhưng không có bài nào hiển thị (có thể giao diện khác, tài khoản chưa tham gia nhóm nào, hoặc bị ẩn nội dung). Xem ảnh chụp màn hình để biết chi tiết.",
}


def classify_fb(st):
    url, text = (st.get("url") or "").lower(), norm(st.get("text", ""))
    if "checkpoint" in url or any(k in text for k in ("xac minh danh tinh", "confirm your identity", "xac nhan danh tinh", "kiem tra bao mat",
                                                       "security check", "bao ve tai khoan cua ban", "xac nhan ban la ai")):
        return "checkpoint"
    if st.get("login") or "/login" in url or "dang nhap de tiep tuc" in text or "log in to continue" in text:
        return "login"
    if any(k in text for k in ("tam thoi bi chan", "temporarily blocked", "tam thoi bi gioi han", "limit how often", "ban tam thoi")):
        return "blocked"
    if any(k in text for k in ("trinh duyet cua ban khong duoc ho tro", "browser is not supported", "unsupported browser", "update your browser")):
        return "unsupported"
    if st.get("articles", 0) + st.get("messages", 0) > 0:
        return "ok"
    return "empty"


def fb_wait_ready(page, timeout=20):
    """Chờ Facebook dựng xong bài (máy yếu/headless hay chậm). Trả về state cuối cùng."""
    st = {}
    for _ in range(max(1, int(timeout))):
        st = fb_state(page)
        if st.get("articles", 0) + st.get("messages", 0) > 0 or classify_fb(st) in ("login", "checkpoint", "blocked", "unsupported"):
            return st
        time.sleep(1)
    return fb_state(page)


PROBE_URL = "https://www.facebook.com/search/posts/?q=" + urllib.parse.quote("phòng trọ")


def fb_probe(page, timeout=20):
    """Mở thử trang tìm kiếm bài viết công khai: Facebook có thực sự trả bài cho phiên này không? -> (mã, thông báo, state)"""
    try:
        page.goto(PROBE_URL, wait_until="domcontentloaded")
    except Exception as e:  # noqa
        return "empty", f"Không mở được Facebook: {str(e)[:80]}", {}
    st = fb_wait_ready(page, timeout)
    code = classify_fb(st)
    return code, FB_MSG[code], st


JS_GROUPS = r"""
() => {
  const bad = new Set(['feed','discover','joins','create','notifications','search','requests']);
  const out = new Map();
  document.querySelectorAll('a[href*="/groups/"]').forEach(a => {
    const m = a.href.match(/facebook\.com\/groups\/([^\/?#]+)/);
    if (!m || bad.has(m[1])) return;
    const name = (a.innerText || '').trim().split('\n')[0].slice(0, 80);
    if (!out.has(m[1]) || name.length > out.get(m[1]).length) out.set(m[1], name);
  });
  return [...out.entries()].map(([id, name]) => ({id, name}));
}
"""

POST_URL_RE = re.compile(r"/(posts|permalink)/[A-Za-z0-9_-]{6,}|story_fbid")
clean_link = fblink.clean_link   # chỉ nhận link bài thật (xem fblink.py)


def post_key(kind, link, text):
    cid = re.search(r"comment_id=(\d+)", link or "")
    pid = fblink.post_id(link)
    if kind == "Comment" and cid:
        return ("c", cid.group(1))
    if pid and kind == "Caption":
        return ("p", pid)
    return (kind[0], (link or "") + norm(text)[:80])


# ---------------------------------------------------------------- ĐIỀU HƯỚNG / CUỘN
def has_dialog(page):
    try:
        return page.locator('div[role="dialog"]').count() > 0
    except Exception:
        return False


def on_post_page(page):
    try:
        return bool(POST_URL_RE.search(page.url))
    except Exception:
        return False


def dismiss_popups(page):
    try:
        for _ in range(4):
            if not has_dialog(page):
                break
            closed = False
            for label in ("Đóng", "Close", "Not now", "Lúc khác"):
                btn = page.locator(f'div[role="dialog"] [aria-label="{label}"]').first
                if btn.count():
                    try:
                        btn.click(timeout=800)
                        closed = True
                        break
                    except Exception:
                        pass
            if not closed:
                page.keyboard.press("Escape")
            time.sleep(0.6)
    except Exception:
        pass


def get_scroll_y(page):
    try:
        return page.evaluate("() => window.scrollY || document.documentElement.scrollTop || 0")
    except Exception:
        return 0


def restore_scroll(page, target):
    for _ in range(12):
        if get_scroll_y(page) >= target - 300:
            break
        try:
            page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        except Exception:
            break
        time.sleep(1.5)
    try:
        page.evaluate("y => window.scrollTo(0, y)", target)
    except Exception:
        pass
    time.sleep(1)


def _first_seg(url):
    p = urllib.parse.urlparse(url).path.strip("/").split("/")
    return p[0] if p and p[0] else ""


def ensure_feed(page, base_url, scroll_y, log=print):
    """Nếu đang ở trang bài viết hoặc lạc sang mục khác thì quay lại trang nguồn."""
    if not on_post_page(page) and "facebook.com" in page.url and _first_seg(page.url) == _first_seg(base_url):
        return False
    log("Bị chuyển khỏi trang đang quét, đang quay lại...")
    went_back = False
    try:
        page.go_back(wait_until="domcontentloaded", timeout=15000)
        time.sleep(2.5)
        went_back = not on_post_page(page) and _first_seg(page.url) == _first_seg(base_url)
    except Exception:
        pass
    if not went_back:
        page.goto(base_url, wait_until="domcontentloaded")
        time.sleep(4)
    restore_scroll(page, scroll_y)
    return True


def scroll_feed(page, amount):
    before = get_scroll_y(page)
    try:
        page.evaluate("amt => window.scrollBy(0, amt)", amount)
    except Exception:
        pass
    time.sleep(0.8)
    after = get_scroll_y(page)
    if after <= before + 50:
        try:
            page.mouse.move(random.randint(500, 800), random.randint(350, 550))
            page.mouse.wheel(0, amount)
        except Exception:
            pass
        time.sleep(0.8)
        after = get_scroll_y(page)
        if after <= before + 50:
            try:
                page.keyboard.press("End")
            except Exception:
                pass
            time.sleep(0.8)
            after = get_scroll_y(page)
    return after


def expand_captions(page):
    for el in page.get_by_role("button", name=re.compile(r"^(Xem thêm|See more)$", re.I)).all()[:25]:
        try:
            el.click(timeout=500)
        except Exception:
            pass


def expand_comments(page, limit=MAX_COMMENT_CLICKS):
    clicks = 0
    for lb in ("Xem thêm bình luận", "Xem các bình luận trước", "View more comments"):
        for el in page.get_by_role("button", name=re.compile(lb, re.I)).all():
            if clicks >= limit:
                return
            try:
                if not el.is_visible():
                    continue
                el.click(timeout=800)
                clicks += 1
                time.sleep(random.uniform(0.6, 1.0))
            except Exception:
                continue
            if has_dialog(page) or on_post_page(page):
                return


# ---------------------------------------------------------------- TẢI ẢNH
def _fetch_bytes(ctx, url):
    if ctx is not None:
        try:
            resp = ctx.request.get(url, timeout=20000)
            if resp.ok:
                return resp.body(), resp.headers.get("content-type", "")
        except Exception:
            pass
    return netutil.fetch_bytes(url)       # kho chứng chỉ certifi + Referer; ảnh công khai nên chịu được máy thiếu chứng chỉ


def download_images(ctx, urls, img_dir, prefix, limit=MAX_IMAGES):
    saved = []
    for n, u in enumerate(urls[:limit], 1):
        body, ctype = _fetch_bytes(ctx, u)
        if not body or len(body) < 1500:
            continue
        ext = ".png" if "png" in ctype else ".webp" if "webp" in ctype else ".jpg"
        name = f"{prefix}_{n}{ext}"
        try:
            (img_dir / name).write_bytes(body)
            saved.append(f"anh/{name}")
        except Exception:
            continue
        time.sleep(0.2)
    return saved


def new_run_dir():
    tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = OUT_DIR / f"baocao_{tag}"
    (run_dir / "anh").mkdir(parents=True, exist_ok=True)
    return run_dir


# ---------------------------------------------------------------- LỌC
def _kw_ok(text, keywords):
    if not keywords:
        return True
    t = text.lower()
    n = norm(text)
    return any(k in t or norm(k) in n for k in keywords)


def _row(kind, prices, text, link, areas_hit, nhom, tuoi, places=None, extra=None):
    uniq = sorted(set(prices))
    row = {
        "loai": kind,
        "nguon": "Facebook",
        "gia": " / ".join(fmt_vnd(v) for v in uniq),
        "gia_so": uniq[0],
        "khu_vuc": ", ".join(areas_hit),
        "gan": ", ".join(places or []),
        "dia_chi": extract_address(text),
        "sdt": ", ".join(extract_phones(text)),
        "link": link,
        "nhom": nhom,
        "tuoi": tuoi,
        "tieu_de": "",
        "dien_tich": "",
        "ghi_chu": "",
        "noi_dung": re.sub(r"\s+", " ", text).strip()[:500],
        "van_ban": text.strip()[:2500],
        "anh": [],
    }
    for k, v in (extra or {}).items():
        if v or k not in row:
            row[k] = v
    return row


DEMAND_RE = re.compile(r"(?i)((tìm|cần|kiếm|xin|ai có|có ai|ai biết|cho hỏi|nhờ).{0,40}(trọ|phòng|nhà|ở ghép|roommate)|ở ghép|roommate)")


SUPPLY_RE = re.compile(r"(?i)cho thuê|còn phòng|có phòng|phòng trống|pass (lại )?(phòng|trọ)|sang nhượng|nhượng lại|chính chủ|vào ở luôn|dọn vào")


def is_supply(text):
    """Loại các bài/comment của người ĐI TÌM trọ ("cần tìm phòng 3tr...") — chỉ giữ tin có phòng để cho thuê."""
    return (not DEMAND_RE.search(text)) or bool(SUPPLY_RE.search(text)) or bool(extract_address(text))


def _pid(url):
    return fblink.post_id(url)


def process_items(items, cfg, dedup, add, group_names, default_link=""):
    pmin, pmax = cfg["pmin"], cfg["pmax"]
    areas, kws = cfg["areas"], cfg["keywords"]
    strict = cfg.get("area_strict", False)
    max_age = cfg.get("max_age_days", 0)
    deep = cfg.get("_deep")
    states = cfg.setdefault("_states", {})      # key -> (lý_do, mẫu) ; "ok" = đã nhận

    def note(key, reason, cap, plink, prices=None, nhom=""):
        if states.get(key, ("",))[0] == "ok":
            return
        states[key] = (reason, {"ly_do": reason, "gia_tim_thay": " / ".join(fmt_vnd(v) for v in (prices or [])),
                                "link": plink, "nhom": nhom, "noi_dung": re.sub(r"\s+", " ", cap).strip()[:300]})

    def group_label(link, hint):
        gid = group_id_from_url(link)
        return group_names.get(gid) or hint or (f"group {gid}" if gid else "")

    def area_info(text):
        hit, ok = classify_area(text, areas)
        if strict and areas:
            ok = bool(hit)
        return hit, ok

    pkey = cfg.get("province_key", "")

    def judge(kind, text, link, plink, nhom, tuoi, imgs, raw_key_link, ctx=""):
        prices_all = extract_prices(text)
        key = post_key(kind, raw_key_link, text)
        if key in dedup:
            return
        if not prices_all:
            note(key, "khong_co_gia", text, plink, nhom=nhom)
            return
        hit = [v for v in prices_all if pmin <= v <= pmax]
        if not hit:
            note(key, "gia_ngoai_khoang", text, plink, prices_all, nhom)
            return
        if not _kw_ok(text, kws):
            note(key, "khong_khop_tu_khoa", text, plink, hit, nhom)
            return
        if not relevance.is_rental_listing(text, ctx):
            note(key, "khong_tin_thue", text, plink, hit, nhom)
            return
        if pkey and vnplace.other_city(text, pkey, (ctx or "") + " " + (nhom or "")):
            note(key, "khac_tinh", text, plink, hit, nhom)
            return
        ah, area_ok = area_info(text)
        if not area_ok:
            note(key, "khu_vuc_xa" if not strict else "khong_nhac_khu_vuc", text, plink, hit, nhom)
            return
        if not is_supply(text) and not cfg.get("bao_gom_nguoi_tim", False):
            note(key, "nguoi_tim_tro", text, plink, hit, nhom)
            return
        import phantich as _ph
        if _ph.het_phong(text):
            note(key, "het_phong", text, plink, hit, nhom)
            return
        if cfg.get("prefs") and _ph.mau_thuan(text, cfg["prefs"]):
            note(key, "mau_thuan_bat_buoc", text, plink, hit, nhom)
            return
        dedup.add(key)
        states[key] = ("ok", None)
        extra = {"ghi_chu": "Có thể là bài của người đang đi tìm trọ" if not is_supply(text) else ""}
        add(kind, hit, text, link, imgs, ah, nhom, tuoi, match_places(text, areas), extra)

    for it in items:
        age = parse_age_days(it.get("time", ""))
        if max_age and age is not None and age > max_age:
            continue
        tuoi = it.get("time", "") if age is not None else ""
        plink = clean_link(it["link"]) or default_link or fblink.clean_photo(it.get("photo_link", ""))
        nhom = group_label(plink, it.get("group", ""))
        raw = it["caption"]
        is_cmt = is_comment_raw(raw, it["link"])
        cap = clean_text(raw)
        if is_cmt:
            cap = drop_author(cap)
        kind = "Comment" if is_cmt else "Caption"
        judge(kind, cap, plink, plink, nhom, tuoi, it.get("imgs", []), plink)
        # hàng đợi "đào sâu comment"
        if deep is not None and not is_cmt and it.get("ccount", 0) >= 1:
            pid = _pid(plink)
            demand = bool(DEMAND_RE.search(cap))
            if pid and pid not in deep and area_info(cap)[1]:
                deep[pid] = {"link": plink, "cc": it["ccount"], "demand": demand}
        if cfg.get("with_comments"):
            for c in it["comments"]:
                ctext = drop_author(clean_text(c["text"]))
                clink = clean_link(c["link"]) or fblink.comment_link(plink, c["link"]) or plink
                judge("Comment", ctext, clink, clink, nhom, tuoi, c.get("imgs", []), c["link"] or "", ctx=cap)


def summarize_states(states):
    from collections import Counter
    cnt = Counter(v[0] for v in states.values())
    names = {"ok": "nhận", "khong_co_gia": "không thấy giá trong chữ", "gia_ngoai_khoang": "giá ngoài khoảng đã đặt",
             "khu_vuc_xa": "nhắc quận ở xa", "khong_tin_thue": "không phải tin cho thuê (bài báo/tin khác có nhắc số tiền)", "khac_tinh": "ở tỉnh/thành khác (vd. trùng tên trường ở thành phố khác)", "khong_nhac_khu_vuc": "không nhắc khu vực (chế độ nghiêm ngặt)",
             "khong_khop_tu_khoa": "không khớp từ khóa thêm", "nguoi_tim_tro": "bài của người đang đi tìm trọ",
             "het_phong": "bài báo đã hết phòng/cho thuê rồi", "mau_thuan_bat_buoc": "ghi rõ KHÔNG có tiện ích bạn bắt buộc"}
    return f"Đã xem {len(states)} bài/comment: " + "; ".join(f"{names.get(k, k)} {v}" for k, v in cnt.most_common())


def save_rejected(states, run_dir):
    import netsec
    rows = [v[1] for v in states.values() if v[1] and v[0] != "khong_co_gia"][:1500]
    if not rows or not run_dir:
        return None
    path = run_dir / "bi_loai.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["ly_do", "gia_tim_thay", "nhom", "link", "noi_dung"])
        w.writeheader()
        w.writerows(netsec.csv_safe_row(r) for r in rows)
    return path


LAST_STATS = {"text": ""}


# ---------------------------------------------------------------- CÀO 1 TRANG NGUỒN
def crawl(*a, **k):
    for _ in crawl_gen(*a, **k):
        pass


def crawl_gen(page, url, max_steps, cfg, dedup, add, group_names, seen_global, log, should_stop,
              label="", allow_comments=False):
    """Mở 1 trang nguồn rồi cuộn TỪNG BƯỚC NHỎ (~75% chiều cao màn hình) và thu thập sau mỗi bước.
    (Facebook gỡ bài đã cuộn qua khỏi trang nên cuộn bước lớn sẽ bỏ sót rất nhiều bài.)
    Dừng khi: hết bài mới nhiều bước liên tiếp, không cuộn thêm được, hoặc bị đẩy ra khỏi trang quá nhiều lần."""
    log(f"[{label}] đang mở...")
    page.goto(url, wait_until="domcontentloaded")
    time.sleep(2)
    fb_wait_ready(page, cfg.get("ready_wait", 15))
    diag = cfg.get("_diag")
    empty_streak, last_err = 0, ""
    can_expand = allow_comments and cfg.get("with_comments")
    idle_limit = cfg.get("idle_limit", 6)
    scroll_y, stuck, idle, nav_fixes, old_streak = 0, 0, 0, 0, 0
    for step in range(max_steps):
        if should_stop():
            return
        if ensure_feed(page, url, scroll_y, log):
            nav_fixes += 1
            can_expand = False          # bấm mở comment làm nhảy trang -> không bấm nữa ở nguồn này
        if nav_fixes >= 3:
            log(f"[{label}] bị chuyển trang nhiều lần, bỏ qua nguồn này.")
            return
        dismiss_popups(page)
        expand_captions(page)
        if can_expand:
            expand_comments(page)
            if ensure_feed(page, url, scroll_y, log):
                nav_fixes += 1
                can_expand = False
        try:
            items = fill_links(page, page.evaluate(JS_COLLECT), cfg, log)
        except Exception as e:  # noqa
            items, last_err = [], str(e)[:120]
        if items:
            empty_streak = 0
        else:
            empty_streak += 1
            if empty_streak == 1 and diag:
                diag(page, label)
            if empty_streak >= 3:
                st = fb_state(page)
                code = classify_fb(st)
                if code == "ok":
                    log(f"[{label}] Trang có bài nhưng tool không đọc được nội dung (giao diện Facebook có thể đã đổi)"
                        + (f" — lỗi: {last_err}" if last_err else "") + f" · tiêu đề: {st.get('title', '')[:50]}")
                else:
                    log(f"[{label}] Facebook không hiển thị bài nào ({code}): {FB_MSG[code]}" + (f" [lỗi đọc trang: {last_err}]" if last_err else "")
                        + f" · tiêu đề: {st.get('title', '')[:50]}")
                return
        new = 0
        if cfg.get("max_age_days"):
            ages = [parse_age_days(it.get("time", "")) for it in items]
            known = [a for a in ages if a is not None]
            if len(known) >= 6 and all(a > cfg["max_age_days"] for a in known[-6:]):
                old_streak += 1
            else:
                old_streak = 0
            if old_streak >= 2:
                log(f"[{label}] các bài giờ đã cũ hơn {cfg['max_age_days']} ngày, sang nguồn tiếp theo.")
                return
        for it in items:
            k = it["link"] or norm(it["caption"])[:100]
            if k and k not in seen_global:
                seen_global.add(k)
                new += 1
        process_items(items, cfg, dedup, add, group_names)
        idle = 0 if new else idle + 1
        try:
            vh = page.evaluate("() => window.innerHeight") or 800
        except Exception:
            vh = 800
        new_y = scroll_feed(page, int(vh * 0.75))
        stuck = stuck + 1 if new_y <= scroll_y + 20 else 0
        scroll_y = max(scroll_y, new_y)
        log(f"[{label}] bước {step + 1}/{max_steps} - thấy {len(seen_global)} bài, {cfg['_count']()} kết quả")
        if idle >= idle_limit:
            log(f"[{label}] không còn bài mới, sang nguồn tiếp theo.")
            return
        if stuck >= 5:
            log(f"[{label}] không cuộn thêm được (hết bài hoặc bị chặn), sang nguồn tiếp theo.")
            return
        time.sleep(random.uniform(1.6, 3.0) if stuck == 0 else 3.5)
        yield


def discover_groups_gen(page, queries, cfg, log, should_stop, group_names):
    """Tìm group qua ô tìm kiếm của Facebook. Trả về list id, theo thứ tự xuất hiện."""
    found = []
    for q in queries:
        if should_stop():
            break
        log(f"Đang tìm group: “{q}”")
        try:
            page.goto(search_groups_url(q), wait_until="domcontentloaded")
            time.sleep(4)
            for _ in range(4):
                page.evaluate("() => window.scrollBy(0, 2500)")
                time.sleep(1.8)
            for g in page.evaluate(JS_GROUPS):
                if g["id"] not in found:
                    found.append(g["id"])
                if g["name"]:
                    group_names.setdefault(g["id"], g["name"])
        except Exception as e:  # noqa
            log(f"Lỗi khi tìm group: {e}")
        yield
    return found


REL_NAME = re.compile(r"(?i)(trọ|phòng|nhà|thuê|ở ghép|sinh viên|pass|roommate|bách|kinh|xây|hà nội|hoàng mai|"
                      r"hai bà trưng|thanh xuân|đống đa|bkx|bka|neu|nuce|hust)")


def discover_joined(page, cfg, log, should_stop, group_names):
    """Các group bạn ĐÃ THAM GIA (kể cả group riêng tư) — lọc theo tên có liên quan tới trọ/khu vực."""
    out = []
    try:
        page.goto("https://www.facebook.com/groups/joins/", wait_until="domcontentloaded")
        time.sleep(4)
        for _ in range(8):
            if should_stop():
                break
            page.evaluate("() => window.scrollBy(0, 2500)")
            time.sleep(1.6)
        al = [x for a in cfg["areas"] for x in a.get("aliases", [])]
        for g in page.evaluate(JS_GROUPS):
            nm = g["name"] or ""
            if g["id"] and nm:
                group_names.setdefault(g["id"], nm)
            if REL_NAME.search(nm) or any(f" {x} " in " " + norm(nm) + " " for x in al):
                out.append(g["id"])
    except Exception as e:  # noqa
        log(f"Không đọc được danh sách group đã tham gia: {e}")
    return out


def load_group_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_group_cache(d):
    try:
        CACHE_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


COMMENT_BTNS = [r"Xem thêm bình luận", r"Xem các bình luận trước", r"Xem tất cả \d+ phản hồi", r"Xem \d+ phản hồi",
                r"Xem phản hồi", r"View more comments", r"View previous comments", r"View all \d+ repl", r"View \d+ repl"]


def set_all_comments(page):
    """Đổi "Phù hợp nhất" -> "Tất cả bình luận" để Facebook không ẩn bớt comment."""
    try:
        b = page.get_by_role("button", name=re.compile(r"^(Phù hợp nhất|Most relevant|Mới nhất|Newest)", re.I)).first
        if b.count() and b.is_visible():
            b.click(timeout=1500)
            time.sleep(0.8)
            it = page.get_by_role("menuitem", name=re.compile(r"Tất cả bình luận|All comments", re.I)).first
            if it.count():
                it.click(timeout=1500)
                time.sleep(1.2)
    except Exception:
        pass


def expand_all_comments(page, pid, should_stop, max_rounds=30):
    """Bấm hết "Xem thêm bình luận / phản hồi" trên TRANG RIÊNG của bài. False nếu bị nhảy sang bài khác."""
    idle = 0
    for _ in range(max_rounds):
        if should_stop():
            break
        clicked = 0
        for pat in COMMENT_BTNS:
            try:
                els = page.get_by_role("button", name=re.compile(pat, re.I)).all()[:5]
            except Exception:
                continue
            for el in els:
                try:
                    if not el.is_visible():
                        continue
                    el.click(timeout=800)
                    clicked += 1
                    time.sleep(random.uniform(0.5, 0.9))
                except Exception:
                    continue
                if pid and _pid(page.url) and _pid(page.url) != pid:
                    return False
        scroll_feed(page, 600)
        idle = 0 if clicked else idle + 1
        if idle >= 3:
            break
    return True


def deep_scan_gen(page, cfg, dedup, add, group_names, log, should_stop):
    q = cfg.get("_deep") or {}
    limit = cfg.get("deep_posts", 0)
    if not limit or not q:
        return
    todo = sorted(q.items(), key=lambda kv: (not kv[1]["demand"], -kv[1]["cc"]))[:limit]
    cfg2 = dict(cfg, with_comments=True, max_age_days=0)
    for i, (pid, info) in enumerate(todo, 1):
        if should_stop():
            return
        log(f"Đào sâu comment {i}/{len(todo)} ({info['cc']} bình luận): {info['link']}")
        try:
            page.goto(info["link"], wait_until="domcontentloaded")
            time.sleep(3.5)
            dismiss_popups(page)
            expand_captions(page)
            set_all_comments(page)
            if not expand_all_comments(page, pid, should_stop):
                page.goto(info["link"], wait_until="domcontentloaded")
                time.sleep(3)
            items = fill_links(page, page.evaluate(JS_COLLECT), dict(cfg2, link_budget=40), log)
            process_items(items, cfg2, dedup, add, group_names, default_link=info["link"])
        except Exception as e:  # noqa
            log(f"Lỗi khi đào sâu bài này, bỏ qua: {e}")
        time.sleep(random.uniform(1.5, 3.0))
        yield


QUERY_TEMPLATES = ["phòng trọ {t}", "cho thuê phòng {t}", "pass phòng {t}", "nhà trọ sinh viên {t}", "ở ghép {t}"]


def build_queries(cfg):
    """Nhiều cách nói khác nhau cho vài khu vực gần nhất + 1 cách cho các khu còn lại -> kết quả đa dạng hơn."""
    city = cfg.get("city", "").strip()
    extra = [k for k in cfg["keywords"] if k][:2]
    terms = []
    for a in cfg["areas"]:
        ts = a.get("queries") and [q.replace("phòng trọ ", "").replace("nhà trọ sinh viên ", "") for q in a["queries"]] or [a["label"]]
        terms += ts
    terms = list(dict.fromkeys(t for t in terms if t))
    if not terms:
        terms = [city or "Hà Nội"]
    qs = []
    for i, t in enumerate(terms):
        for tpl in (QUERY_TEMPLATES if i < 2 else QUERY_TEMPLATES[:2]):
            qs.append(" ".join([tpl.format(t=t)] + extra))
    return list(dict.fromkeys(qs))[:cfg.get("max_queries", 16)]


def group_queries(cfg, queries):
    city = cfg.get("city", "").strip() or "Hà Nội"
    qs = []
    for a in cfg["areas"]:
        qs += a.get("group_queries") or []
    qs += [f"phòng trọ {city}", f"nhà trọ sinh viên {city}", f"pass phòng trọ {city}", f"ở ghép {city}"]
    return list(dict.fromkeys(qs + queries[:2]))[:8]


def group_search_terms(cfg):
    terms = []
    for a in cfg["areas"]:
        terms += a.get("search_terms") or [a["label"]]
    return list(dict.fromkeys(terms))[:4]


def fb_pipeline_gen(page, eng):
    """Toàn bộ phần Facebook, chạy tuần tự trên 1 trang trình duyệt; yield sau mỗi bước để bộ điều phối chen nguồn khác vào.
    eng cần có: cfg, dedup, add, group_names, log, stop(), index.rows"""
    cfg, log, stop = eng.cfg, eng.log, eng.stop
    scrolls = cfg["scrolls"]
    seen_global = set()
    queries = build_queries(cfg)
    cache = load_group_cache()
    group_names = eng.group_names
    group_names.update(cache)

    def cg(url, label, steps=None, allow_comments=False):
        return crawl_gen(page, url, steps or scrolls, cfg, eng.dedup, eng.add, group_names, seen_global, log, stop,
                         label=label, allow_comments=allow_comments)

    # 1) Tìm bài viết trên toàn Facebook
    if cfg.get("use_search"):
        for q in queries:
            if stop():
                return
            yield from cg(search_posts_url(q), f"Tìm bài: {q}")

    # 1a) Snowball: địa điểm hay gặp trong kết quả nhưng chưa nằm trong từ khóa -> tìm thêm
    if cfg.get("use_search") and cfg.get("snowball", 3) and eng.index.rows and not stop():
        from collections import Counter
        done = norm(" ".join(queries))
        cnt = Counter(pl.strip() for r in eng.index.rows for pl in r.get("gan", "").split(",") if pl.strip())
        for q in [f"phòng trọ {pl}" for pl, _n in cnt.most_common(12) if norm(pl) not in done][:cfg.get("snowball", 3)]:
            if stop():
                return
            log(f"Tìm mở rộng theo địa điểm hay gặp: {q}")
            yield from cg(search_posts_url(q), f"Tìm bài: {q}")

    # 1b) Feed tổng của TẤT CẢ group đã tham gia (kể cả group riêng tư)
    if cfg.get("use_joined") and not stop():
        yield from cg("https://www.facebook.com/groups/feed/", "Feed các group đã tham gia", scrolls * 2)

    # 2) Tự tìm group + 3) group nhập tay
    gids = []
    for u in cfg.get("group_urls", []):
        gid = group_id_from_url(u)
        if gid and gid not in gids:
            gids.append(gid)
    if cfg.get("use_groups") and not stop():
        found = yield from discover_groups_gen(page, group_queries(cfg, queries), cfg, log, stop, group_names)
        found = [g for g in found if g not in gids][: cfg.get("max_groups", 8)]
        log(f"Tìm thấy {len(found)} group: " + ", ".join(group_names.get(g, g) for g in found))
        gids += found
        cache.update({g: group_names.get(g, "") for g in found})
        save_group_cache(cache)
    if cfg.get("use_joined") and not stop():
        for g in discover_joined(page, cfg, log, stop, group_names):
            if g not in gids:
                gids.append(g)
        log(f"Tổng cộng sẽ quét {len(gids)} group.")
        yield

    terms = group_search_terms(cfg)
    for gid in gids:
        if stop():
            return
        name = group_names.get(gid) or gid
        for lb in terms:
            if stop():
                return
            yield from cg(group_search_url(gid, lb), f"{name} · tìm “{lb}”")
        if not terms or cfg.get("scan_group_feed", True):
            yield from cg(f"https://www.facebook.com/groups/{gid}/?sorting_setting=CHRONOLOGICAL", f"{name} · feed",
                          allow_comments=True)

    # 4) Đào sâu comment của các bài có nhiều bình luận
    yield from deep_scan_gen(page, cfg, eng.dedup, eng.add, group_names, log, stop)


def scrape(cfg, log=print, on_result=None, should_stop=lambda: False, login_wait=300, run_dir=None):
    """Bản dùng cho ứng dụng máy tính (Chrome thật qua CDP). Toàn bộ logic nằm trong engine.py."""
    import engine
    return engine.run_desktop(cfg, log=log, on_result=on_result, should_stop=should_stop, login_wait=login_wait,
                              run_dir=run_dir)


# ---------------------------------------------------------------- BÁO CÁO HTML
REPORT_TEMPLATE = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
*{box-sizing:border-box}
body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#f4f5f7;color:#1c1e21}
header{background:#1f6feb;color:#fff;padding:22px 28px}
header h1{margin:0 0 6px;font-size:24px}
header .meta{font-size:13px;opacity:.92;line-height:1.6}
main{padding:20px 28px;max-width:1400px;margin:0 auto}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:18px}
.stat{background:#fff;border-radius:10px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.stat b{display:block;font-size:22px;color:#1f6feb}
.stat span{font-size:12px;color:#65676b}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}
.toolbar input[type=text],.toolbar select{padding:8px 10px;border:1px solid #ccd0d5;border-radius:6px;font-size:14px}
.toolbar input[type=text]{min-width:260px}
#count{margin-left:auto;font-size:13px;color:#65676b}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.card{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.08);overflow:hidden;display:flex;flex-direction:column}
.thumbs{display:grid;grid-template-columns:repeat(auto-fill,minmax(90px,1fr));gap:2px;background:#eee}
.thumbs img{width:100%;height:110px;object-fit:cover;cursor:zoom-in;display:block}
.thumbs.one{grid-template-columns:1fr}.thumbs.one img{height:220px}
.noimg{height:60px;display:flex;align-items:center;justify-content:center;background:#f0f2f5;color:#9aa0a6;font-size:12px}
.body{padding:12px 14px;display:flex;flex-direction:column;gap:6px;flex:1}
.top{display:flex;justify-content:space-between;align-items:center}
.price{font-size:18px;font-weight:700;color:#d93025}
.tag{font-size:11px;padding:2px 8px;border-radius:10px;background:#e7f0ff;color:#1f6feb}
.tag.c{background:#fff1e0;color:#b45f06}
.area{font-size:12px;color:#188038;font-weight:600}
.addr{font-weight:600;font-size:14px}
.grp{font-size:12px;color:#65676b}
.phone a{color:#188038;text-decoration:none;font-weight:600}
.txt{font-size:13px;color:#444;line-height:1.45;max-height:6.5em;overflow:hidden}
.link{margin-top:auto;font-size:13px}
.link a{color:#1f6feb}
#lb{display:none;position:fixed;inset:0;background:rgba(0,0,0,.88);z-index:9;align-items:center;justify-content:center;cursor:zoom-out}
#lb img{max-width:94vw;max-height:94vh}
</style></head><body>
<header><h1>__TITLE__</h1><div class="meta">__META__</div></header>
<main>
<div class="stats">__STATS__</div>
<div class="toolbar">
  <input type="text" id="q" placeholder="Tìm theo địa chỉ, SĐT, nội dung...">
  <select id="area"><option value="">Mọi khu vực</option>__AREAOPTS__</select>
  <select id="sort">
    <option value="orig">Thứ tự tìm thấy</option>
    <option value="asc">Giá tăng dần</option>
    <option value="desc">Giá giảm dần</option>
  </select>
  <label><input type="checkbox" id="onlyimg"> Chỉ tin có ảnh</label>
  <label><input type="checkbox" id="onlyphone"> Chỉ tin có SĐT</label>
  <span id="count"></span>
</div>
<div class="grid" id="grid">__CARDS__</div>
</main>
<div id="lb"><img alt=""></div>
<script>
const grid=document.getElementById('grid');
const cards=[...grid.querySelectorAll('.card')];
cards.forEach((c,i)=>c.dataset.i=i);
const $=id=>document.getElementById(id);
function apply(){
  const q=$('q').value.trim().toLowerCase(), ar=$('area').value,
        oi=$('onlyimg').checked, op=$('onlyphone').checked, s=$('sort').value;
  let shown=0;
  cards.forEach(c=>{
    const ok=(!q||c.dataset.text.includes(q))&&(!ar||(' | '+c.dataset.area+' | ').includes(' '+ar+' '))
      &&(!oi||+c.dataset.img>0)&&(!op||c.dataset.phone==='1');
    c.style.display=ok?'':'none'; if(ok) shown++;
  });
  const arr=[...cards];
  if(s==='asc') arr.sort((a,b)=>a.dataset.price-b.dataset.price);
  else if(s==='desc') arr.sort((a,b)=>b.dataset.price-a.dataset.price);
  else arr.sort((a,b)=>a.dataset.i-b.dataset.i);
  arr.forEach(c=>grid.appendChild(c));
  $('count').textContent='Hiển thị '+shown+' / '+cards.length+' tin';
}
['q','area','sort','onlyimg','onlyphone'].forEach(id=>$(id).addEventListener('input',apply));
grid.addEventListener('click',e=>{
  if(e.target.matches('.thumbs img')){ $('lb').firstElementChild.src=e.target.src; $('lb').style.display='flex'; }
});
$('lb').addEventListener('click',()=>{ $('lb').style.display='none'; });
apply();
</script></body></html>
"""


def _build_stats(results):
    prices = [r["gia_so"] for r in results if r.get("gia_so")]
    n_phone = sum(1 for r in results if r.get("sdt"))
    n_cap = sum(1 for r in results if r["loai"] == "Caption")
    items = [(str(len(results)), "Tổng số tin"),
             (f"{n_cap} / {len(results) - n_cap}", "Bài viết / Comment"),
             (str(sum(1 for r in results if r.get("anh"))), "Tin có ảnh"),
             (str(n_phone), "Tin có SĐT")]
    if prices:
        items += [(fmt_vnd(min(prices)), "Giá thấp nhất (đ)"),
                  (fmt_vnd(int(statistics.median(prices))), "Giá trung vị (đ)"),
                  (fmt_vnd(max(prices)), "Giá cao nhất (đ)")]
    return "".join(f'<div class="stat"><b>{html.escape(v)}</b><span>{html.escape(l)}</span></div>'
                   for v, l in items)


def _build_cards(results):
    out = []
    for r in results:
        imgs = r.get("anh", [])
        if imgs:
            cls = "thumbs one" if len(imgs) == 1 else "thumbs"
            thumbs = f'<div class="{cls}">' + "".join(
                f'<img loading="lazy" src="{html.escape(p)}" alt="">' for p in imgs) + "</div>"
        else:
            thumbs = '<div class="noimg">Không có ảnh</div>'
        phones = ", ".join(f'<a href="tel:{html.escape(p.strip())}">{html.escape(p.strip())}</a>'
                           for p in r["sdt"].split(",") if p.strip())
        searchable = " ".join([r["dia_chi"], r["khu_vuc"], r.get("gan", ""), r.get("tieu_de", ""), r["sdt"], r.get("noi_dung", ""), r["gia"]]).lower()
        link = html.escape(r["link"])
        link_html = f'<a href="{link}" target="_blank">Mở bài/comment gốc ↗</a>' if r["link"] else ""
        tag_cls = "tag" if r["loai"] == "Caption" else "tag c"
        tag_txt = {"Caption": "Bài viết FB", "Comment": "Comment FB"}.get(r["loai"], r["loai"])
        area_attr = " | ".join(a.strip() + " " for a in r["khu_vuc"].split(",") if a.strip())
        out.append(
            f'<div class="card" data-kind="{html.escape(r["loai"])}" data-price="{r.get("gia_so", 0)}" '
            f'data-img="{len(imgs)}" data-phone="{1 if r["sdt"] else 0}" '
            f'data-area="{html.escape(area_attr)}" data-text="{html.escape(searchable)}">'
            f'{thumbs}<div class="body">'
            f'<div class="top"><span class="price">{html.escape(r["gia"])} đ</span>'
            f'<span class="{tag_cls}">{html.escape(tag_txt)}</span></div>'
            f'<div class="area">{html.escape(r["khu_vuc"])} {("· " + html.escape(r["dien_tich"])) if r.get("dien_tich") else ""}</div>'
            f'<div class="grp">{("Gần: " + html.escape(r["gan"])) if r.get("gan") else ""}</div>'
            f'<div class="addr">{html.escape(r["dia_chi"]) or "(chưa rõ địa chỉ)"}</div>'
            f'<div class="grp">{html.escape(r.get("nhom", ""))} {html.escape(r.get("tuoi", ""))}</div>'
            f'<div class="phone">{phones}</div>'
            f'<div class="txt">{html.escape(r.get("noi_dung", ""))}</div>'
            f'<div class="link">{link_html}</div></div></div>')
    return "".join(out)


def _meta_lines(meta):
    lines = [f"Thời gian xuất: {datetime.now().strftime('%d/%m/%Y %H:%M')}"]
    if meta.get("areas"):
        lines.append("Khu vực: " + ", ".join(meta["areas"]))
    if meta.get("pmin") is not None and meta.get("pmax") is not None:
        lines.append(f"Khoảng giá lọc: {fmt_vnd(meta['pmin'])} – {fmt_vnd(meta['pmax'])} đ")
    if meta.get("keywords"):
        lines.append("Từ khóa: " + ", ".join(meta["keywords"]))
    if meta.get("sources"):
        lines.append("Nguồn: " + meta["sources"])
    return lines


# ---------------------------------------------------------------- BÁO CÁO PDF
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("C:/Windows/Fonts/tahoma.ttf", "C:/Windows/Fonts/tahomabd.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]


def _register_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for reg, bold in _FONT_CANDIDATES:
        if Path(reg).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("VN", reg))
            pdfmetrics.registerFont(TTFont("VN-B", bold))
            pdfmetrics.registerFontFamily("VN", normal="VN", bold="VN-B", italic="VN", boldItalic="VN-B")
            return
    raise RuntimeError("Không tìm thấy font hỗ trợ tiếng Việt (Arial/Tahoma/Segoe UI) để tạo PDF.")


def _thumb(path, max_px=520):
    """Thu nhỏ ảnh để PDF nhẹ, dễ gửi. Trả về (BytesIO, w, h) hoặc None."""
    try:
        from PIL import Image as PILImage
        im = PILImage.open(path)
        im = im.convert("RGB")
        im.thumbnail((max_px, max_px))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=72, optimize=True)
        buf.seek(0)
        return buf, im.size[0], im.size[1]
    except Exception:
        return None


def export_pdf(results, run_dir, meta, pdf_path=None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    _register_fonts()
    pdf_path = pdf_path or (run_dir / "baocao.pdf")
    esc = lambda s: html.escape(s or "")  # noqa

    st = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("fontName", "VN"), alignment=TA_LEFT, **kw)  # noqa
    s_title = st("t", fontName="VN-B", fontSize=20, leading=24, textColor=colors.HexColor("#1f6feb"))
    s_meta = st("m", fontSize=9.5, leading=14, textColor=colors.HexColor("#444444"))
    s_h = st("h", fontName="VN-B", fontSize=12.5, leading=16, spaceBefore=10, spaceAfter=4,
             textColor=colors.HexColor("#188038"))
    s_price = st("p", fontName="VN-B", fontSize=13, leading=16, textColor=colors.HexColor("#d93025"))
    s_b = st("b", fontSize=9.2, leading=12.5)
    s_bb = st("bb", fontName="VN-B", fontSize=9.6, leading=13)
    s_g = st("g", fontSize=8, leading=11, textColor=colors.HexColor("#65676b"))
    s_l = st("l", fontName="VN-B", fontSize=9.6, leading=13, textColor=colors.HexColor("#1f6feb"))

    class Numbered(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self.setFont("VN", 8)
                self.setFillColor(colors.HexColor("#888888"))
                self.drawRightString(A4[0] - 1.5 * cm, 1 * cm, f"Trang {self._pageNumber}/{n}")
                self.drawString(1.5 * cm, 1 * cm, "Báo cáo tìm nhà trọ")
                super().showPage()
            super().save()

    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.4 * cm, bottomMargin=1.7 * cm, title="Báo cáo tìm nhà trọ",
                            author="Tool lọc nhà trọ")
    W = A4[0] - 3 * cm
    story = [Paragraph("Báo cáo tìm nhà trọ", s_title), Spacer(1, 4),
             Paragraph("<br/>".join(esc(l) for l in _meta_lines(meta)), s_meta), Spacer(1, 8)]

    prices = [r["gia_so"] for r in results if r.get("gia_so")]
    cells = [("Tổng số tin", str(len(results))),
             ("Có SĐT", str(sum(1 for r in results if r.get("sdt")))),
             ("Có ảnh", str(sum(1 for r in results if r.get("anh"))))]
    if prices:
        cells += [("Giá thấp nhất", fmt_vnd(min(prices))),
                  ("Trung vị", fmt_vnd(int(statistics.median(prices)))),
                  ("Giá cao nhất", fmt_vnd(max(prices)))]
    t = Table([[Paragraph(f'<font name="VN-B" size="12">{esc(v)}</font><br/><font size="7.5" color="#65676b">{esc(l)}</font>', s_b)
                for l, v in cells]], colWidths=[W / len(cells)] * len(cells))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#ccd0d5")),
                           ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e4e6eb")),
                           ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f5f7")),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(t)

    # gom theo khu vực (nhãn đầu tiên khớp), trong mỗi nhóm sắp theo giá tăng dần
    groups = {}
    for r in results:
        first = (r.get("khu_vuc") or "").split(",")[0].strip() or "Chưa rõ khu vực"
        groups.setdefault(first, []).append(r)
    order = sorted(groups, key=lambda k: (k == "Chưa rõ khu vực", k))

    def card(r):
        imgs = []
        for rel in r.get("anh", [])[:PDF_IMAGES_PER_CARD]:
            th = _thumb(run_dir / rel)
            if th:
                buf, w, h = th
                box = 2.2 * cm
                sc = min(box / w, box / h)
                imgs.append(Image(buf, width=w * sc, height=h * sc))
        extra = len(r.get("anh", [])) - PDF_IMAGES_PER_CARD
        left = [imgs] if imgs else [[Paragraph("Không có ảnh", s_g)]]
        lt = Table(left, colWidths=[2.3 * cm] * len(left[0]))
        lt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                                ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        tag = {"Caption": "Bài viết FB", "Comment": "Comment FB"}.get(r["loai"], r["loai"])
        head = f'{esc(r["gia"])} đ  <font name="VN" size="8" color="#b45f06">[{esc(tag)}]</font>'
        if r.get("dien_tich"):
            head += f'  <font name="VN" size="8.5" color="#444444">{esc(r["dien_tich"])}</font>'
        link = r.get("link", "")
        body = [Paragraph(head, s_price)]
        if r.get("tieu_de"):
            body.append(Paragraph(esc(r["tieu_de"])[:110], s_bb))
        if r.get("khu_vuc"):
            body.append(Paragraph("Khu vực: " + esc(r["khu_vuc"]), s_bb))
        if r.get("gan"):
            body.append(Paragraph("Gần: " + esc(r["gan"]), s_g))
        if r.get("ghi_chu"):
            body.append(Paragraph("⚠ " + esc(r["ghi_chu"]), s_g))
        body.append(Paragraph("Địa chỉ: " + (esc(r["dia_chi"]) or "(chưa rõ)"), s_b))
        if r.get("sdt"):
            body.append(Paragraph("SĐT: " + esc(r["sdt"]), s_bb))
        meta_g = " · ".join(x for x in (r.get("nhom", ""), r.get("tuoi", "")) if x)
        if meta_g:
            body.append(Paragraph(esc(meta_g), s_g))
        body.append(Paragraph(esc(r.get("noi_dung", ""))[:330] + ("…" if len(r.get("noi_dung", "")) > 330 else ""), s_b))
        if extra > 0:
            body.append(Paragraph(f"(+{extra} ảnh nữa trong bài gốc)", s_g))
        if link:
            body.append(Paragraph(f'<a href="{esc(link)}" color="#1f6feb">▶ {"Mở bài viết/comment gốc trên Facebook" if r.get("nguon", "Facebook") == "Facebook" else "Mở tin gốc trên " + esc(r["nguon"])}</a>', s_l))
            body.append(Paragraph(f'<a href="{esc(link)}" color="#65676b">{esc(link)}</a>', s_g))
        ct = Table([[lt, body]], colWidths=[7.2 * cm, W - 7.2 * cm])
        ct.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#ccd0d5")),
                                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return ct

    for name in order:
        rows = sorted(groups[name], key=lambda r: r.get("gia_so", 0))
        story.append(Paragraph(f"{esc(name)} ({len(rows)} tin)", s_h))
        for r in rows:
            story.append(KeepTogether([card(r), Spacer(1, 6)]))

    if not results:
        story.append(Spacer(1, 20))
        story.append(Paragraph("Chưa tìm thấy tin phù hợp.", s_b))
    doc.build(story, canvasmaker=Numbered)
    return pdf_path


# ---------------------------------------------------------------- XUẤT
def export(results, run_dir=None, meta=None, make_zip=False):
    """Làm giàu (thuộc tính, điểm, gộp tin trùng) rồi xuất baocao.pdf + baocao.html (1 file) + ketqua.csv.
    Trả về (pdf_path, html_path, csv_path, zip_path, pdf_err)."""
    import baocao
    import phantich

    meta = dict(meta or {})
    if run_dir is None:
        run_dir = new_run_dir()
    run_dir.mkdir(parents=True, exist_ok=True)
    csv_path, html_path = run_dir / "ketqua.csv", run_dir / "baocao.html"

    rows = phantich.lam_giau([dict(r) for r in results], meta)
    for r in rows:        # chỉ xuất link CHÍNH XÁC (bài/bình luận thật); không có thì để trống, không dùng link tìm kiếm
        r["link"], r["link_kind"] = fblink.resolve(r)
        r["links_khac"] = [o for o in r.get("links_khac", []) if o.get("link")]
    meta["tong_tim_duoc"] = len(rows)
    rows = phantich.chon_top(rows, int(meta.get("max_bai") or 0))   # n tin tốt nhất, đa dạng chủ trọ/địa chỉ
    stats = phantich.thong_ke(rows)

    fields = ["id", "diem", "nguon", "loai", "loai_phong", "gia", "m2", "khu_vuc", "gan", "km", "dia_chi", "sdt", "nhom",
              "tuoi", "dien", "nuoc", "net", "coc", "tien_ich", "canh_bao", "so_nguon", "link", "links_khac", "tieu_de",
              "noi_dung", "file_anh"]
    import netsec
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(netsec.csv_safe_row({"id": r["id"], "diem": r["diem"], "nguon": r.get("nguon", "Facebook"), "loai": r["loai"],
                        "loai_phong": r.get("loai_phong", ""), "gia": r["gia"], "m2": r.get("m2") or "",
                        "khu_vuc": r.get("khu_vuc", ""), "gan": r.get("gan", ""), "km": r.get("km", ""),
                        "dia_chi": r["dia_chi"], "sdt": r["sdt"], "nhom": r.get("nhom", ""), "tuoi": r.get("tuoi", ""),
                        "dien": r.get("dien", ""), "nuoc": r.get("nuoc", ""), "net": r.get("net", ""), "coc": r.get("coc", ""),
                        "tien_ich": "; ".join(r.get("tien_ich", [])), "canh_bao": "; ".join(r.get("canh_bao", [])),
                        "so_nguon": r.get("so_nguon", 1), "link": netsec.safe_href(r["link"]),
                        "links_khac": " | ".join(netsec.safe_href(o["link"]) for o in r.get("links_khac", []) if netsec.safe_href(o["link"])),
                        "tieu_de": r.get("tieu_de", ""), "noi_dung": r.get("noi_dung", ""),
                        "file_anh": " | ".join(r.get("anh", []))}))

    baocao.export_html(rows, stats, meta, run_dir, html_path)
    pdf_path, pdf_err = None, None
    try:
        pdf_path = baocao.export_pdf(rows, stats, meta, run_dir, run_dir / "baocao.pdf")
    except Exception as e:  # noqa
        pdf_err = str(e)

    zip_path = None
    if make_zip:
        zip_path = Path(shutil.make_archive(str(run_dir), "zip", root_dir=run_dir))
    return pdf_path, html_path, csv_path, zip_path, pdf_err
