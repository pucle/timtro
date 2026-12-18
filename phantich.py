"""
Phân tích tin sau khi cào: trích thuộc tính (diện tích, điện/nước, tiện ích...), cảnh báo, chấm điểm gợi ý,
ước lượng khoảng cách, gộp tin trùng giữa các nguồn, thống kê.
Mọi "cảnh báo" và "điểm" chỉ là GỢI Ý dựa trên chữ trong tin — không phải kết luận về chủ trọ hay phòng.
"""
import difflib
import re
import statistics
from collections import Counter

from nhatro_scraper import extract_phones, norm, parse_age_days

FLAGS = {   # khóa: (nhãn hiển thị, regex trên chữ đã bỏ dấu)
    "khep_kin": ("Khép kín", r"khep kin|vskk|wc rieng|ve sinh rieng|nvs rieng|vs rieng|nha ve sinh rieng|ve sinh khep"),
    "dieu_hoa": ("Điều hòa", r"dieu hoa|may lanh|dieu hoa"),
    "nong_lanh": ("Nóng lạnh", r"nong lanh|binh nuoc nong|nuoc nong"),
    "khong_chung_chu": ("Không chung chủ", r"(?<![a-z0-9])(?:khong|ko|k|0|hok|hong|khg|kg|chang)\s*(?:o\s*)?chung\s*chu|khong o chung"),
    "gio_tu_do": ("Giờ giấc tự do", r"gio giac tu do|gio tu do|tu do gio giac|khong gio giac"),
    "de_xe": ("Có chỗ để xe", r"cho de xe|de xe|bai xe|gui xe"),
    "gac_xep": ("Gác xép", r"gac xep|gac lung"),
    "may_giat": ("Máy giặt", r"may giat"),
    "bep": ("Bếp/nấu ăn", r"nau an|ke bep|tu bep|khu bep|bep rieng"),
    "ban_cong": ("Ban công", r"ban cong"),
    "thang_may": ("Thang máy", r"thang may"),
    "noi_that": ("Đủ đồ", r"full do|full noi that|day du noi that|du do|noi that day du|day du do|full nt"),
    "an_ninh": ("An ninh/PCCC", r"van tay|camera|pccc|an ninh tot"),
}
NEG = {"de_xe": r"het cho (de|gui) xe|khong co cho de xe|ko co cho de xe|k co cho de xe"}
CORE_FLAGS = ["khep_kin", "dieu_hoa", "nong_lanh", "khong_chung_chu", "gio_tu_do", "de_xe"]

LOAI_RULES = [("Homestay/Khách sạn", r"homestay|home stay|khach san|hotel|resort|nha nghi|airbnb|villa|biet thu|thue theo ngay|dat phong theo ngay|phong theo ngay"),
              ("Mặt bằng/Văn phòng", r"mat bang|van phong|kho xuong|\bkho\b|cua hang|shophouse|kiot|ki ot|thue dat|mb kinh doanh"),
              ("Bán/Sang nhượng", r"can ban|ban nha|ban dat|ban can ho|ban gap|chuyen nhuong|sang nhuong|sang quan|dang ban|giá ban"),
              ("Ở ghép", r"o ghep|roommate|room mate|sleepbox|1 slot|slot|ktx|ky tuc xa"),
              ("CHDV/chung cư mini", r"chung cu mini|ccmn|can ho mini|can ho dich vu|chdv|studio"),
              ("Nguyên căn", r"nguyen can|nha nguyen")]
# căn hộ / chung cư thường: xét riêng (tránh nhầm "phòng trọ gần chung cư ...")
_CAN_HO = re.compile(r"can ho|chung cu|\b\d\s*pn\b|\d\s*phong ngu|vinhomes|masteri|sunrise|saigon pearl|the sun avenue|orchard|celadon")
_TRO = re.compile(r"phong tro|nha tro|phong khep kin|o ghep|sinh vien|chdv|mini|dich vu|cho thue phong|phong cho thue|pass phong")


def loai_hinh_cua(low):
    for n, rx in LOAI_RULES:
        if re.search(rx, low):
            return n
    if _CAN_HO.search(low) and not _TRO.search(low):
        return "Căn hộ"
    return "Phòng trọ"


LOAI_MAC_DINH = ["Phòng trọ", "Ở ghép", "CHDV/chung cư mini"]
LOAI_TUY_CHON = ["Phòng trọ", "Ở ghép", "CHDV/chung cư mini", "Nguyên căn", "Căn hộ"]   # Homestay/Khách sạn, Mặt bằng, Bán: luôn loại

SCAM_RE = re.compile(r"(chuyen khoan|chuyen coc|dat coc|coc giu cho|coc truoc|gui coc).{0,45}(truoc|giu cho|chua xem|khong can xem)"
                     r"|chua (can )?xem phong|khong can xem phong|coc online")


def _num(s):
    return float(s.replace(",", "."))


def trich_tien_ich(text):
    """Điện/nước/mạng/cọc — dạng chữ ngắn để hiển thị."""
    t = text.lower()
    out = {}
    m = re.search(r"điện[^\d\n]{0,14}?(\d+(?:[.,]\d+)?)\s*(k|nghìn|đ|đồng)?", t)
    if m:
        v = _num(m.group(1)) * (1000 if (m.group(2) or "").startswith(("k", "n")) else 1)
        v = v * 1000 if v < 100 else v
        if 1500 <= v <= 6000:
            out["dien"] = f"{int(v):,}".replace(",", ".") + "đ/số"
    if "dien" not in out and re.search(r"điện[^\n]{0,12}giá (dân|nhà nước)|giá dân", t):
        out["dien"] = "giá dân"
    m = re.search(r"nước[^\d\n]{0,14}?(\d+(?:[.,]\d+)?)\s*(k|nghìn|đ|đồng)?\s*/?\s*(?:1\s*)?(người|ng\b|khối|m3|đầu người|phòng)?", t)
    if m:
        v = _num(m.group(1)) * (1000 if (m.group(2) or "").startswith(("k", "n")) else 1)
        v = v * 1000 if v < 1000 else v
        unit = {"ng": "người", "đầu người": "người"}.get(m.group(3) or "", m.group(3) or "")
        if 5000 <= v <= 200000:
            out["nuoc"] = f"{int(v / 1000)}k" + (f"/{unit}" if unit else "")
    if "nuoc" not in out and re.search(r"nước[^\n]{0,12}giá dân", t):
        out["nuoc"] = "giá dân"
    m = re.search(r"(?:wifi|net|internet|mạng)[^\d\n]{0,10}?(\d+)\s*k", t)
    if m:
        out["net"] = m.group(1) + "k"
    elif re.search(r"(wifi|net|internet)[^\n]{0,10}(free|miễn phí)", t):
        out["net"] = "miễn phí"
    m = re.search(r"cọc\s*(\d)\s*(tháng|th\b)?|đóng\s*(\d)\s*cọc\s*(\d)", t)
    if m:
        out["coc"] = f"cọc {m.group(1) or m.group(4)} tháng"
    return out


_NEG_PRE = re.compile(r"(?:^|[^a-z0-9])(?:khong|ko|k|0|hok|hong|khg|kg|chang|chua)\s*(?:o\s*|co\s*)?$")


def _co_chung_chu(low):
    """True nếu tin nói CÓ ở chung chủ. 'không/ko/k/0/hông chung chủ' là PHỦ ĐỊNH nên không tính."""
    for m in re.finditer(r"chung\s*chu", low):
        if _NEG_PRE.search(low[max(0, m.start() - 14):m.start()]):
            continue
        return True
    return False


def _neg(k, low):
    rx = NEG_FLAG[k]
    return _co_chung_chu(low) if rx == "__chung_chu__" else bool(re.search(rx, low))


NEG_FLAG = {   # dấu hiệu RÕ RÀNG là KHÔNG có tiện ích đó
    "khep_kin": r"ve sinh chung|\bvsc\b|wc chung|vs chung|nha ve sinh chung|dung chung ve sinh",
    "khong_chung_chu": "__chung_chu__",     # xử lý riêng ở _neg(): phải xét phủ định ("0 chung chủ", "ko chung chủ" = KHÔNG chung chủ)
    "dieu_hoa": r"khong (co )?dieu hoa|chua (co )?dieu hoa|khong may lanh|chi co quat",
    "nong_lanh": r"khong (co )?nong lanh|chua (co )?nong lanh|khong binh nong lanh",
    "de_xe": r"het cho (de|gui) xe|khong (co )?cho de xe|ko (co )?cho de xe|khong de xe",
    "gio_tu_do": r"gio (gioi nghiem|dong cua)|dong cua luc|ve truoc \d+ ?h|khong tu do gio giac",
}
POS_ROOM = [("Phòng mới xây/mới sửa", r"moi xay|moi hoan thien|moi xay dung|phong moi|nha moi|moi sua|moi cai tao|moi 100|moi tinh|vua xay|xay moi"),
            ("Có ban công", r"ban cong"), ("Thoáng, có cửa sổ", r"cua so|thoang mat|thoang sang|anh sang tu nhien|sang sua"),
            ("Thang máy", r"thang may"), ("An ninh (camera/PCCC/vân tay)", r"van tay|camera|pccc|bao ve|an ninh tot"),
            ("Bếp riêng", r"bep rieng|khu bep rieng")]
NEG_ROOM = [("Dấu hiệu phòng cũ/xuống cấp", r"phong cu|nha cu|xuong cap|dot nat|cu ky|cu nat"),
            ("Dấu hiệu ẩm/mốc/chật/ồn", r"am thap|am moc|moc meo|chat hep|chat chat|ngap nuoc|hay ngap|on ao|tieng on|ham hoi|khong co cua so|khong cua so"),
            ("Ngõ nhỏ/tối", r"ngo nho|hem nho|ngo toi|ngo sau|ngo cut")]
HET_PHONG = re.compile(r"het phong|da cho thue|da co nguoi|da het|het roi|ngung nhan|khong con phong|ko con phong|cho thue roi|da duoc thue|da thue")


def het_phong(text):
    """Bài báo đã cho thuê xong / hết phòng."""
    return bool(HET_PHONG.search(norm(text)))


def mau_thuan(text, prefs):
    """Các tiện ích BẮT BUỘC mà tin nói rõ là KHÔNG có."""
    low = norm(text)
    out = []
    for k, mode in (prefs or {}).items():
        if mode == "bat_buoc" and k in NEG_FLAG and _neg(k, low):
            # "vệ sinh khép kín" nhắc cùng "vệ sinh chung" (ví dụ "không vệ sinh chung") -> không coi là phủ định
            if k == "khep_kin" and re.search(FLAGS["khep_kin"][1], low):
                continue
            out.append(k)
    return out


def phan_tich_tin(r):
    """Gán thuộc tính cho 1 tin (không cần biết các tin khác)."""
    text = r.get("van_ban") or r.get("noi_dung", "")
    low = norm(text + " " + r.get("tieu_de", ""))
    ok = [k for k, (lab, rx) in FLAGS.items() if re.search(rx, low) and not (k in NEG and re.search(NEG[k], low))]
    r["tien_ich_k"] = ok
    r["tien_ich"] = [FLAGS[k][0] for k in ok]
    r["phu_dinh"] = [k for k in NEG_FLAG if _neg(k, low) and not (k == "khep_kin" and "khep_kin" in ok)]
    r["uu_diem"] = [lab for lab, rx in POS_ROOM if re.search(rx, low)]
    r["nhuoc_diem"] = [lab for lab, rx in NEG_ROOM if re.search(rx, low)]
    if "khep_kin" in r["phu_dinh"]:
        r["nhuoc_diem"].append("Vệ sinh chung")
    if "khong_chung_chu" in r["phu_dinh"]:
        r["nhuoc_diem"].append("Ở chung chủ")
    r["loai_phong"] = loai_hinh_cua(low)
    mm = re.search(r"(\d{1,3}(?:[.,]\d)?)\s*(?:m2|m²|met vuong)", norm(r.get("dien_tich", "")) + " " + low)
    if not mm and r.get("dien_tich"):
        mm = re.search(r"(\d{1,3}(?:[.,]\d)?)", r["dien_tich"])
    m2 = None
    if mm:
        v = _num(mm.group(1))
        if 6 <= v <= 300:
            m2 = v
    r["m2"] = m2
    r.update({k: v for k, v in trich_tien_ich(text).items()})
    cb = []
    if SCAM_RE.search(low):
        cb.append("Có chữ đòi cọc/chuyển khoản trước khi xem phòng — nên xem phòng trực tiếp trước")
    if not r.get("sdt") and not r.get("dia_chi"):
        cb.append("Chưa có SĐT/địa chỉ trong tin")
    age = parse_age_days(r.get("tuoi", ""))
    r["age_days"] = age
    gan = (r.get("gan") or "").split(",")[0].strip()
    r["noi"] = gan or (r.get("khu_vuc") or "").split(",")[0].strip() or "Chưa rõ khu vực"
    if age is not None and age > 30:
        cb.append(f"Tin đăng đã {int(age)} ngày — có thể đã hết phòng")
    if r.get("ghi_chu"):
        cb.append(r["ghi_chu"])
    r["canh_bao"] = cb
    return r


def uoc_luong_km(r, coords):
    """coords: {tên địa điểm: [lat, lon, km_tới_tâm]} -> km nhỏ nhất của các địa điểm được nhắc + toạ độ để vẽ bản đồ."""
    best = None
    for p in [x.strip() for x in r.get("gan", "").split(",") if x.strip()]:
        c = coords.get(p)
        if c and (best is None or c[2] < best[2]):
            best = c
            r["vi_tri_ten"] = p
    if best:
        r["km"] = round(best[2], 2)
        r["lat"], r["lon"] = best[0], best[1]
    return r


DEFAULT_AMEN = ["khep_kin", "dieu_hoa", "nong_lanh", "khong_chung_chu", "de_xe", "gio_tu_do"]


def do_tin_cay(r):
    """0–100: tin có đủ thông tin để TIN không (không phải phòng tốt hay không)."""
    s = (25 if r.get("sdt") else 0) + (20 if r.get("dia_chi") else 0) + (15 if r.get("anh") else 0) + (10 if r.get("m2") else 0) \
        + (10 if (r.get("dien") or r.get("nuoc")) else 0) + (10 if r.get("so_nguon", 1) > 1 else 0) \
        + (5 if len(r.get("noi_dung", "")) > 250 else 0) + 5
    return min(100, s)


def cham_diem(r, pmin, pmax, radius_km=None, prefs=None, med_ppm=None):
    """Điểm 0–100 = ĐỘ PHÙ HỢP (giá, gần, mới, chất lượng phòng, tiện ích theo ý bạn) điều chỉnh nhẹ theo ĐỘ TIN CẬY của thông tin,
    trừ điểm cho dấu hiệu xấu. Tiện ích KHÔNG được nhắc tới = chưa rõ (điểm trung tính thấp), không phải 'có'."""
    prefs = prefs or {}
    gia = r.get("gia_so") or 0
    span = max(pmax - pmin, 1)
    s_budget = 1 - min(max((gia - pmin) / span, 0), 1)
    s_ppm = 0.5
    if med_ppm and r.get("m2") and gia:
        ratio = (gia / r["m2"]) / med_ppm            # 1.0 = bằng mặt bằng
        s_ppm = 1 - min(max((ratio - 0.6) / 0.9, 0), 1)
    s_price = 0.55 * s_budget + 0.45 * s_ppm
    s_km = 0.5 if (r.get("km") is None or not radius_km) else 1 - min(r["km"] / max(radius_km + 1.0, 1.0), 1)
    age = r.get("age_days")
    s_fresh = 0.5 if age is None else (1 if age <= 1 else 0.85 if age <= 3 else 0.65 if age <= 7 else 0.4 if age <= 14 else 0.2 if age <= 30 else 0.0)
    s_room = 0.5 + 0.08 * min(len(r.get("uu_diem", [])), 5) - 0.17 * len([x for x in r.get("nhuoc_diem", []) if x not in ("Vệ sinh chung", "Ở chung chủ")]) \
        - 0.08 * len([x for x in r.get("nhuoc_diem", []) if x in ("Vệ sinh chung", "Ở chung chủ")])
    s_room = min(max(s_room, 0), 1)
    keys = [k for k, m in prefs.items() if m in ("bat_buoc", "uu_tien")] or DEFAULT_AMEN
    have, neg = set(r.get("tien_ich_k", [])), set(r.get("phu_dinh", []))
    s_am = sum(1.0 if k in have else (0.0 if k in neg else 0.35) for k in keys) / len(keys)
    w = {"gia": 0.18, "km": 0.22, "moi": 0.12, "phong": 0.22, "am": 0.26}
    fit = w["gia"] * s_price + w["km"] * s_km + w["moi"] * s_fresh + w["phong"] * s_room + w["am"] * s_am
    conf = do_tin_cay(r)
    score = 100 * fit * (0.8 + 0.2 * conf / 100)
    pen = 0
    for k, m in prefs.items():
        if m == "bat_buoc" and k not in have:
            pen += 25 if k in neg else 12                       # bắt buộc mà chưa thấy/không có
    pen += 12 * len([c for c in r.get("canh_bao", []) if "đòi cọc" in c])
    pen += 8 * len([c for c in r.get("canh_bao", []) if "Giá thấp hơn nhiều" in c])
    pen += 8 * len([c for c in r.get("canh_bao", []) if "Tin đăng đã" in c])
    if r.get("ghi_chu"):
        pen += 30
    r["diem"] = int(round(max(0, min(100, score - min(pen, 60)))))
    r["tin_cay"] = conf
    r["diem_ct"] = {"Giá": int(s_price * 100), "Vị trí": int(s_km * 100), "Độ mới": int(s_fresh * 100),
                    "Chất lượng phòng": int(s_room * 100), "Tiện ích": int(s_am * 100), "Độ tin cậy tin": conf}
    return r


def danh_dau_gia_re(rows):
    """Cảnh báo giá thấp bất thường so với trung vị cùng khu vực (cần >= 8 tin cùng khu)."""
    by = {}
    for r in rows:
        by.setdefault(r.get("khu_vuc") or "", []).append(r)
    for k, rs in by.items():
        if len(rs) >= 8:
            med = statistics.median(x["gia_so"] for x in rs if x.get("gia_so"))
            for x in rs:
                if x.get("gia_so") and x["gia_so"] < 0.6 * med:
                    x.setdefault("canh_bao", []).append("Giá thấp hơn nhiều so với mặt bằng khu vực — kiểm tra kỹ")


# ---------------------------------------------------------------- GỘP TIN TRÙNG
def _sig(r):
    t = norm(r.get("noi_dung", "") + " " + r.get("tieu_de", ""))
    return re.sub(r"\s+", " ", t)[:220]


def _nums(s):
    return set(re.findall(r"\d+", s or ""))


def _addr_conflict(x, y):
    """Hai địa chỉ cùng có số nhà/ngõ nhưng không có số nào chung -> khác nhau."""
    nx, ny = _nums(x), _nums(y)
    return bool(nx and ny and not (nx & ny))


def _same_addr(x, y):
    nx, ny = norm(x or ""), norm(y or "")
    return len(nx) > 8 and nx == ny


def _same(a, b):
    """Cùng một phòng? Cần cùng giá, và (cùng SĐT + chữ giống + địa chỉ không mâu thuẫn) hoặc cùng địa chỉ.
    Thà bỏ sót một cặp trùng còn hơn gộp nhầm hai phòng khác nhau."""
    ga = {x for x in re.findall(r"\d{6,8}", a.get("gia", "").replace(".", ""))} | {str(a.get("gia_so"))}
    gb = {x for x in re.findall(r"\d{6,8}", b.get("gia", "").replace(".", ""))} | {str(b.get("gia_so"))}
    if not (ga & gb):
        return False
    pa, pb = set(extract_phones(a.get("sdt", ""))), set(extract_phones(b.get("sdt", "")))
    conflict = _addr_conflict(a.get("dia_chi", ""), b.get("dia_chi", ""))
    same_addr = _same_addr(a.get("dia_chi", ""), b.get("dia_chi", ""))
    ratio = difflib.SequenceMatcher(None, _sig(a), _sig(b)).ratio()
    if pa and pb:
        if not (pa & pb):
            return same_addr
        return (not conflict) and (ratio > 0.55 or same_addr)
    if same_addr:
        return True
    return (not conflict) and ratio > 0.92


def _chat_luong(r):
    return (3 if r.get("sdt") else 0) + (2 if r.get("anh") else 0) + (2 if r.get("dia_chi") else 0) \
        + (1 if r.get("loai") == "Caption" or r.get("nguon") != "Facebook" else 0) + len(r.get("noi_dung", "")) / 1000


def gop_trung(rows):
    """Gộp tin trùng (cùng phòng đăng nhiều nơi / nhiều group). Giữ bản đầy đủ nhất, ghi các link còn lại."""
    keep = []
    for r in sorted(rows, key=_chat_luong, reverse=True):
        for k in keep:
            if _same(k, r):
                k.setdefault("links_khac", []).append({"nguon": r.get("nhom") or r.get("nguon"), "link": r["link"]})
                if not k.get("sdt") and r.get("sdt"):
                    k["sdt"] = r["sdt"]
                if not k.get("anh") and r.get("anh"):
                    k["anh"] = r["anh"]
                break
        else:
            keep.append(r)
    for k in keep:
        k["so_nguon"] = 1 + len(k.get("links_khac", []))
    return keep


# ---------------------------------------------------------------- TỔNG HỢP
def lam_giau(rows, meta):
    """rows -> rows đã gộp trùng + thuộc tính + điểm (có mặt bằng giá/m² của cả vùng chứa), sắp theo điểm giảm dần."""
    for r in rows:
        phan_tich_tin(r)
    rows = gop_trung(rows)
    coords = meta.get("coords") or {}
    for r in rows:
        uoc_luong_km(r, coords)
    danh_dau_gia_re(rows)
    ppm = sorted((r["gia_so"] / r["m2"]) for r in rows if r.get("m2") and r.get("gia_so"))
    med_ppm = ppm[len(ppm) // 2] if len(ppm) >= 5 else None
    pmin, pmax = meta.get("pmin") or 0, meta.get("pmax") or max([r.get("gia_so", 0) for r in rows] + [1])
    for r in rows:
        cham_diem(r, pmin, pmax, meta.get("radius"), meta.get("prefs"), med_ppm)
    rows.sort(key=lambda r: (-r["diem"], r.get("gia_so", 0)))
    for i, r in enumerate(rows, 1):
        r["id"] = i
    return rows


def chon_top(rows, n, per_phone=3, per_addr=2):
    """Chọn n tin tốt nhất theo điểm nhưng ĐA DẠNG: mỗi SĐT (chủ/môi giới) tối đa per_phone tin, mỗi địa chỉ tối đa per_addr tin
    — phần dư chỉ được dùng khi chưa đủ n. Đánh số lại id theo thứ hạng."""
    if not n or n >= len(rows):
        picked = list(rows)
    else:
        picked, spare, cp, ca = [], [], Counter(), Counter()
        for r in rows:                                       # rows đã sắp theo điểm
            ph = (extract_phones(r.get("sdt", "")) or [""])[0]
            ad = norm(r.get("dia_chi", "")) if len(norm(r.get("dia_chi", ""))) > 8 else ""
            if (ph and cp[ph] >= per_phone) or (ad and ca[ad] >= per_addr):
                spare.append(r)
                continue
            picked.append(r)
            cp[ph] += 1 if ph else 0
            ca[ad] += 1 if ad else 0
            if len(picked) >= n:
                break
        if len(picked) < n:
            picked += spare[: n - len(picked)]
        picked.sort(key=lambda r: (-r["diem"], r.get("gia_so", 0)))
    for i, r in enumerate(picked, 1):
        r["id"] = i
    return picked


def thong_ke(rows):
    prices = [r["gia_so"] for r in rows if r.get("gia_so")]
    st = {"n": len(rows), "co_sdt": sum(1 for r in rows if r.get("sdt")), "co_anh": sum(1 for r in rows if r.get("anh")),
          "n_trung": sum(r.get("so_nguon", 1) - 1 for r in rows)}
    if prices:
        st.update(min=min(prices), max=max(prices), med=int(statistics.median(prices)), mean=int(statistics.mean(prices)))
        lo, hi = (min(prices) // 500_000) * 500_000, max(prices)
        bins = []
        x = lo
        while x <= hi:
            bins.append((x, x + 500_000, sum(1 for p in prices if x <= p < x + 500_000)))
            x += 500_000
        st["hist"] = bins
    st["khu"] = Counter(r.get("noi") or (r.get("khu_vuc") or "Chưa rõ khu vực").split(",")[0].strip() for r in rows).most_common(10)
    st["nguon"] = Counter(r.get("nguon", "Facebook") for r in rows).most_common()
    st["loai"] = Counter(r.get("loai_phong", "Phòng trọ") for r in rows).most_common()
    return st


# ---------------------------------------------------------------- GỘP TRÙNG THEO THỜI GIAN THỰC
class GopTrung:
    """Gộp trùng từng tin ngay khi tìm thấy, để biết số tin DUY NHẤT hiện có (dùng cho 'quét đến khi đủ N tin')."""

    def __init__(self):
        self.rows = []
        self._by_price = {}

    @staticmethod
    def _prices(r):
        ps = set(int(x) for x in re.findall(r"\d{6,8}", (r.get("gia") or "").replace(".", "")))
        if r.get("gia_so"):
            ps.add(int(r["gia_so"]))
        return ps

    def them(self, r):
        """Trả về (là_tin_mới, dòng_đại_diện). Nếu trùng: gộp link/SĐT/ảnh vào dòng đã có."""
        prices = self._prices(r)
        seen, cands = set(), []
        for p in prices:
            for k in self._by_price.get(p, []):
                if id(k) not in seen:
                    seen.add(id(k))
                    cands.append(k)
        for k in cands:
            if _same(k, r):
                k.setdefault("links_khac", []).append({"nguon": r.get("nhom") or r.get("nguon"), "link": r["link"]})
                for fld in ("sdt", "anh", "dia_chi"):
                    if not k.get(fld) and r.get(fld):
                        k[fld] = r[fld]
                k["so_nguon"] = 1 + len(k["links_khac"])
                return False, k
        r["so_nguon"] = 1
        self.rows.append(r)
        for p in prices:
            self._by_price.setdefault(p, []).append(r)
        return True, r

    @property
    def count(self):
        return len(self.rows)
