"""Nhận diện tỉnh/thành được nhắc trong tin, để loại tin ở thành phố khác
(vd. tìm "Bách khoa" ở TP.HCM nhưng tin lại là Bách khoa Hà Nội / Đà Nẵng)."""
import re
import unicodedata


def _norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " " + re.sub(r"[^a-z0-9]+", " ", s).strip() + " "


# khóa -> các cách viết (không dấu). Viết tắt chỉ giữ loại ít gây nhầm: hn, hcm, tphcm, sg
PROVINCES = {
    "ha_noi": ["ha noi", "hanoi", "hn", "tp ha noi", "thanh pho ha noi"],
    "ho_chi_minh": ["ho chi minh", "hcm", "tphcm", "tp hcm", "hcmc", "sai gon", "saigon", "sg", "tp ho chi minh", "thu duc"],
    "da_nang": ["da nang", "danang", "tp da nang"],
    "hai_phong": ["hai phong", "haiphong"],
    "can_tho": ["can tho"],
    "hue": ["thua thien hue", "tp hue", "thanh pho hue"],
    "khanh_hoa": ["nha trang", "khanh hoa"],
    "nghe_an": ["nghe an", "thanh pho vinh", "tp vinh"],
    "thai_nguyen": ["thai nguyen"],
    "binh_duong": ["binh duong", "di an", "thuan an", "thu dau mot"],
    "dong_nai": ["dong nai", "bien hoa"],
    "bac_ninh": ["bac ninh"],
    "hai_duong": ["hai duong"],
    "quang_ninh": ["quang ninh", "ha long"],
    "thanh_hoa": ["thanh hoa"],
    "lam_dong": ["da lat", "lam dong"],
    "dak_lak": ["buon ma thuot", "dak lak"],
    "binh_dinh": ["quy nhon", "binh dinh"],
    "vung_tau": ["vung tau", "ba ria vung tau"],
    "long_an": ["long an"],
    "hung_yen": ["hung yen"],
    "vinh_phuc": ["vinh phuc", "vinh yen"],
    "nam_dinh": ["nam dinh"],
    "bac_giang": ["bac giang"],
    "phu_tho": ["viet tri", "tinh phu tho"],
}
_RX = {k: re.compile("|".join(re.escape(" " + a + " ") for a in v)) for k, v in PROVINCES.items()}
_CANON_NAMES = {"ha_noi": "Hà Nội", "ho_chi_minh": "Hồ Chí Minh", "da_nang": "Đà Nẵng", "hai_phong": "Hải Phòng", "can_tho": "Cần Thơ"}


def canon(province_name):
    """'Thành phố Hồ Chí Minh' -> 'ho_chi_minh'; không nhận ra -> ''."""
    t = _norm(province_name)
    for k, rx in _RX.items():
        if rx.search(t):
            return k
    return ""


def city_tag(province_name):
    """Tên ngắn đưa vào câu tìm kiếm: 'Thành phố Hồ Chí Minh' -> 'Hồ Chí Minh'."""
    n = re.sub(r"^(Thành phố|Tỉnh|TP\.?)\s+", "", (province_name or "").strip(), flags=re.I)
    return n


# Quận/huyện chỉ có ở Hà Nội (so khớp CÓ DẤU để không nhầm "Thạnh Xuân" của TP.HCM với "Thanh Xuân"; bỏ tên trùng đường ở nơi khác như "Hai Bà Trưng")
_HN_EVIDENCE = re.compile(r"cầu giấy|hoàn kiếm|thanh xuân|hoàng mai|long biên|nam từ liêm|bắc từ liêm|hà đông|gia lâm|mỹ đình|ba vì|sóc sơn|hoài đức|thạch thất", re.I)


def mentioned(text):
    t = _norm(text)
    out = {k for k, rx in _RX.items() if rx.search(t)}
    if _HN_EVIDENCE.search((text or "").lower()):
        out.add("ha_noi")
    return out


def other_city(text, target, context=""):
    """True nếu tin nhắc tỉnh/thành KHÁC `target` mà không nhắc `target`."""
    if not target:
        return False
    found = mentioned(text) | (mentioned(context) if context else set())
    return bool(found) and target not in found
