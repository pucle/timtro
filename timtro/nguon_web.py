"""
Nguồn ngoài Facebook: các web đăng tin cho thuê trọ.
Cách làm: tải trang danh sách bằng HTTP thường (không cần trình duyệt, không cần đăng nhập), đọc từng "thẻ tin" rồi lọc
giá/khu vực như bên Facebook. Lịch sự: tuân thủ robots.txt, 2–3 giây/yêu cầu, giới hạn số trang; nếu bị chặn bot/captcha
thì BỎ QUA nguồn đó và báo rõ (không cố vượt chặn).

Đã kiểm chứng cấu trúc trang (đường dẫn + thẻ tin): phongtro.vn, muaban.net, guland.vn. batdongsan.com.vn: đường dẫn/thẻ tin
kiểm chứng qua kết quả tìm kiếm nhưng trang thường chặn bot -> chạy theo kiểu "cố gắng", bị chặn thì bỏ qua.
Thêm web mới: khai báo 1 mục trong SITES (hàm tạo URL, regex link tin, đơn vị quét).
"""
import random
import re
import time
import urllib.parse
import urllib.robotparser

from nhatro_scraper import extract_address, extract_prices, norm, parse_age_days

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0.0.0 Safari/537.36")


# ---------------------------------------------------------------- TẢI TRANG
class Result:
    def __init__(self, status=0, text="", blocked=False, disallowed=False, error=""):
        self.status, self.text, self.blocked, self.disallowed, self.error = status, text, blocked, disallowed, error

    @property
    def ok(self):
        return self.status == 200 and bool(self.text) and not self.blocked and not self.disallowed


class Fetcher:
    """HTTP lịch sự: robots.txt + giãn cách theo từng host + nhận diện bị chặn."""

    def __init__(self, min_interval=2.2, timeout=20, respect_robots=True, client=None, sleep=time.sleep):
        import httpx
        self._httpx = httpx
        self.client = client or httpx.Client(
            headers={"User-Agent": UA, "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.6",
                     "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
            timeout=timeout, follow_redirects=True)
        self.min_interval, self.respect_robots, self.sleep = min_interval, respect_robots, sleep
        self._last, self._robots = {}, {}

    def _throttle(self, host):
        wait = self._last.get(host, 0) + self.min_interval + random.uniform(0, 0.8) - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last[host] = time.monotonic()

    def allowed(self, url):
        if not self.respect_robots:
            return True
        u = urllib.parse.urlparse(url)
        host = f"{u.scheme}://{u.netloc}"
        rp = self._robots.get(host)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                self._throttle(u.netloc)
                r = self.client.get(host + "/robots.txt")
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                else:
                    rp.parse([])            # không có robots.txt -> cho phép
            except Exception:
                rp.parse([])
            self._robots[host] = rp
        return rp.can_fetch("*", url)

    def get(self, url):
        if not self.allowed(url):
            return Result(disallowed=True, error="robots.txt không cho phép")
        host = urllib.parse.urlparse(url).netloc
        for attempt in range(2):
            try:
                self._throttle(host)
                r = self.client.get(url)
            except Exception as e:  # noqa
                if attempt == 1:
                    return Result(error=str(e)[:120])
                continue
            text = r.text if r.status_code == 200 else ""
            head = text[:4000].lower()
            blocked = r.status_code in (403, 429) or any(k in head for k in (
                "just a moment", "cf-chl", "attention required", "access denied", "captcha", "verify you are human"))
            if r.status_code >= 500 and attempt == 0:
                continue
            return Result(r.status_code, text, blocked=blocked)
        return Result(error="lỗi mạng")

    def get_bytes(self, url, referer=None):
        try:
            self._throttle(urllib.parse.urlparse(url).netloc)
            r = self.client.get(url, headers={"Referer": referer or url})
            if r.status_code == 200:
                return r.content, r.headers.get("content-type", "")
        except Exception:
            pass
        return None, ""


# ---------------------------------------------------------------- ĐỌC THẺ TIN TỪ HTML
def cards_from_html(html, base_url, link_rx):
    """Tìm mọi link tin (khớp link_rx), leo lên phần tử "thẻ" nhỏ nhất chỉ chứa 1 tin, lấy chữ + ảnh."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    rx = re.compile(link_rx)
    abs_ = lambda h: urllib.parse.urljoin(base_url, h).split("#")[0]  # noqa
    out = {}
    for a in soup.find_all("a", href=True):
        h = abs_(a["href"])
        if not rx.search(h) or h in out:
            continue
        el = a
        for _ in range(8):
            p = el.parent
            if p is None or p.name in ("body", "html", "[document]"):
                break
            links = {abs_(x["href"]) for x in p.find_all("a", href=True)}
            if len({x for x in links if rx.search(x)}) > 1:
                break
            el = p
        t = el.find(["h1", "h2", "h3", "h4"])
        title = (t or a).get_text(" ", strip=True)
        imgs = []
        for im in el.find_all("img"):
            cands = [im.get(k) or "" for k in ("data-src", "data-original", "data-lazy-src", "data-lazy", "src")]
            for k in ("data-srcset", "srcset"):
                if im.get(k):
                    cands.append(im[k].split(",")[0].strip().split()[0])
            s = next((abs_(c) for c in cands if c and not c.startswith("data:") and abs_(c).startswith("http")), "")
            if s.startswith("http") and not re.search(r"logo|avatar|icon|sprite|placeholder|\.svg|\.gif", s, re.I) and s not in imgs:
                imgs.append(s)
        classes = " ".join(" ".join(x.get("class", [])) for x in [el] + el.find_all(True))
        out[h] = {"link": h, "title": title, "text": el.get_text("\n", strip=True), "imgs": imgs[:6],
                  "expired": "expired" in classes.lower()}
    return list(out.values())


# ---------------------------------------------------------------- PHƯỜNG MỚI <-> QUẬN CŨ
def slug(name):
    return re.sub(r"\s+", "-", norm(name))


WARD_DISTRICTS = {
    "Bạch Mai": ["Hai Bà Trưng"], "Hai Bà Trưng": ["Hai Bà Trưng"], "Vĩnh Tuy": ["Hai Bà Trưng", "Hoàng Mai"],
    "Cửa Nam": ["Hoàn Kiếm", "Hai Bà Trưng"], "Hoàn Kiếm": ["Hoàn Kiếm"], "Kim Liên": ["Đống Đa"],
    "Đống Đa": ["Đống Đa"], "Ô Chợ Dừa": ["Đống Đa"], "Láng": ["Đống Đa"], "Văn Miếu - Quốc Tử Giám": ["Đống Đa"],
    "Phương Liệt": ["Thanh Xuân"], "Thanh Xuân": ["Thanh Xuân"], "Khương Đình": ["Thanh Xuân"],
    "Tương Mai": ["Hoàng Mai", "Hai Bà Trưng"], "Định Công": ["Hoàng Mai"], "Hoàng Mai": ["Hoàng Mai"],
    "Hoàng Liệt": ["Hoàng Mai"], "Yên Sở": ["Hoàng Mai"], "Lĩnh Nam": ["Hoàng Mai"], "Vĩnh Hưng": ["Hoàng Mai"],
    "Cầu Giấy": ["Cầu Giấy"], "Nghĩa Đô": ["Cầu Giấy"], "Yên Hòa": ["Cầu Giấy"],
    "Ba Đình": ["Ba Đình"], "Ngọc Hà": ["Ba Đình"], "Giảng Võ": ["Ba Đình"], "Tây Hồ": ["Tây Hồ"],
    "Long Biên": ["Long Biên"], "Bồ Đề": ["Long Biên"], "Hồng Hà": ["Hoàn Kiếm", "Ba Đình"],
}


def _districts(wards):
    out = []
    for w in wards:
        for d in WARD_DISTRICTS.get(w, []):
            if d not in out:
                out.append(d)
    return out


# ---------------------------------------------------------------- ĐƠN VỊ QUÉT (toàn quốc)
HUYEN_HANOI = ("Thanh Trì", "Gia Lâm", "Đông Anh")
_PREFIX_RX = re.compile(r"^(phường|xã|thị trấn|quận|huyện|thị xã|thành phố)\s+", re.I)


def prov_base(province):
    p = norm(province or "")
    return re.sub(r"\s+", "-", re.sub(r"^(thanh pho|tp|tinh)\s+", "", p))


def _kind_prefix(full):
    m = _PREFIX_RX.match(full or "")
    return slug(m.group(1)) if m else "phuong"


def units_from_cfg(cfg):
    """cfg['geo_units'] = {province, wards[], districts[], ward_full{}} (toàn quốc); desktop Hà Nội chỉ có cfg['wards']."""
    gu = cfg.get("geo_units")
    if gu:
        return gu
    if cfg.get("wards"):
        ds = _districts(cfg["wards"])
        return {"province": "Hà Nội", "wards": list(cfg["wards"]),
                "districts": [("Huyện " if d in HUYEN_HANOI else "Quận ") + d for d in ds]}
    return {}


def _ward_units(gu):
    if not gu.get("province"):
        return []
    full = gu.get("ward_full") or {}
    return [{"name": w, "full": full.get(w) or f"Phường {w}", "province": gu.get("province", "")} for w in gu.get("wards", [])]


def _district_units(gu):
    if not gu.get("province"):
        return []
    return [{"name": _PREFIX_RX.sub("", d), "full": d, "province": gu.get("province", "")} for d in gu.get("districts", [])]


# ---------------------------------------------------------------- KHAI BÁO TỪNG WEB (mỗi hàm URL trả về nhiều ứng viên, thử lần lượt)
def _phongtro(u, page):
    base, pre, w = prov_base(u["province"]), _kind_prefix(u["full"]), slug(u["name"])
    suf = f"-trang-{page}" if page > 1 else ""
    return [f"https://phongtro.vn/cho-thue-phong-tro-{pre}-{w}-{ps}{suf}" for ps in (f"tp-{base}", f"tinh-{base}", base)] + \
           [f"https://phongtro.vn/cho-thue-{pre}-{w}-tp-{base}{suf}"]


def _muaban(u, page):
    q = f"?page={page}" if page > 1 else ""
    return [f"https://muaban.net/bat-dong-san/cho-thue-nha-tro-phong-tro-{slug(u['full'])}-{prov_base(u['province'])}{q}"]


def _guland(u, page):
    q = f"?page={page}" if page > 1 else ""
    base = prov_base(u["province"])
    return [f"https://guland.vn/cho-thue-phong-tro-{slug(u['full'])}-{ps}{q}" for ps in (base, f"tp-{base}")]


def _bds(u, page):
    base, pre, w = prov_base(u["province"]), _kind_prefix(u["full"]), slug(u["name"])
    suf = f"/p{page}" if page > 1 else ""
    return [f"https://batdongsan.com.vn/cho-thue-nha-tro-phong-tro-{pre}-{w}-tp-{base}{suf}",
            f"https://batdongsan.com.vn/cho-thue-nha-tro-phong-tro-{pre}-{w}-tinh-{base}{suf}"]


def _nhatot(u, page):
    base, q = prov_base(u["province"]), (f"?page={page}" if page > 1 else "")
    return [f"https://www.nhatot.com/thue-phong-tro-{slug(u['full'])}-{ps}{q}" for ps in (f"tp-{base}", base, f"tinh-{base}")]


def _p_nhatot(prov, page):
    base, q = prov_base(prov), (f"?page={page}" if page > 1 else "")
    return [f"https://www.nhatot.com/thue-phong-tro-{ps}{q}" for ps in (f"tp-{base}", base, f"tinh-{base}")]


def _p_phongtro(prov, page):
    base, suf = prov_base(prov), (f"-trang-{page}" if page > 1 else "")
    return [f"https://phongtro.vn/cho-thue-phong-tro-{ps}{suf}" for ps in (f"tp-{base}", f"tinh-{base}")]


def _p_muaban(prov, page):
    return [f"https://muaban.net/bat-dong-san/cho-thue-nha-tro-phong-tro-{prov_base(prov)}" + (f"?page={page}" if page > 1 else "")]


def _p_guland(prov, page):
    base = prov_base(prov)
    return [f"https://guland.vn/cho-thue-phong-tro-{ps}" + (f"?page={page}" if page > 1 else "") for ps in (base, f"tp-{base}")]


def _p_bds(prov, page):
    return [f"https://batdongsan.com.vn/cho-thue-nha-tro-phong-tro-{prov_base(prov)}" + (f"/p{page}" if page > 1 else "")]


SITES = {
    "phongtro.vn": {"urls": _phongtro, "purls": _p_phongtro, "link_rx": r"^https://phongtro\.vn/cho-thue-[^/]+/\d+", "units": lambda gu: _ward_units(gu),
                    "verified": True, "note": "web đăng tin trọ chuyên biệt"},
    "muaban.net": {"urls": _muaban, "purls": _p_muaban, "link_rx": r"^https://muaban\.net/bat-dong-san/[^/?#]+/[^/?#]+-id\d+",
                   "units": lambda gu: _district_units(gu), "verified": True, "note": "rao vặt lớn, có ngày đăng và nhãn tin hết hạn"},
    "guland.vn": {"urls": _guland, "purls": _p_guland, "link_rx": r"^https://guland\.vn/post/[^/?#]+-\d+/?$", "units": lambda gu: _district_units(gu),
                  "verified": True, "note": "tổng hợp tin bất động sản (hay lẫn nhà nguyên căn — đã lọc theo giá)"},
    "nhatot.com": {"urls": _nhatot, "purls": _p_nhatot, "link_rx": r"^https://www\.nhatot\.com/thue-phong-tro[^/?#]*/\d+\.htm",
                   "units": lambda gu: _district_units(gu), "verified": True,
                   "note": "Nhà Tốt (Chợ Tốt): nhiều chủ trọ đăng song song với Facebook; có ngày đăng, giá, diện tích, phường"},
    "batdongsan.com.vn": {"urls": _bds, "purls": _p_bds, "link_rx": r"^https://batdongsan\.com\.vn/[^?#]*-pr\d+", "units": lambda gu: _ward_units(gu),
                          "verified": False, "note": "thường chặn bot: nếu bị chặn sẽ tự bỏ qua"},
}

# ---------------------------------------------------------------- PARSE THẺ TIN
_AMENITY = re.compile(
    r"^(?:Full NT|Máy lạnh|Máy giặt|WC riêng|Kệ bếp|Nước nóng|Giờ tự do|Có chỗ xe|Có ban công|Thang máy|"
    r"Không chung chủ|Tủ lạnh|Có gác|Có gác lửng|Có chỗ để xe|Điều hòa|An ninh|Điện\s*\d+\s*k\S*|Nước\s*\d+\s*k\S*|Ban công|Gác xép|Đủ đồ|Nóng lạnh|Khép kín|\d+\s*PN|\d+\s*WC)\s*", re.I)
_CARD_PRICE = re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s*(triệu|trieu|tr|nghìn|nghin|ngàn)(?![a-zà-ỹ])")
_AREA = re.compile(r"(\d+(?:[.,]\d+)?)\s*m(?:²|2)")
_AGE = re.compile(r"(?i)(hôm nay|hôm qua|\d+\s*(?:phút|giờ|ngày|tuần|tháng|năm)\s*trước|\d{1,2}/\d{1,2}/\d{4})")
_LOC_LINE = re.compile(r"(?i)^(P\.|Q\.|Phường|Quận|Xã|Huyện|Đường|đường)\s")


def parse_card_price(text):
    for m in _CARD_PRICE.finditer(text):
        v = float(m.group(1).replace(",", "."))
        vnd = int(v * 1_000_000) if m.group(2).lower() in ("triệu", "trieu", "tr") else int(v * 1000)
        if 300_000 <= vnd <= 100_000_000:
            return vnd
    return None


def parse_card(card, site="phongtro.vn"):
    """card {link,title,text,imgs,expired} -> dict | None (không có giá, hoặc tin hết hạn)."""
    title = (card.get("title") or "").strip()
    text = card.get("text") or ""
    if card.get("expired") or "Tin hết hạn" in text:
        return None
    body = text.replace(title, " ", 1) if title else text
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    tuoi = ""
    for l in lines:
        if len(l) <= 70:
            m = _AGE.search(l)
            if m:
                tuoi = m.group(1)
                break
    if not tuoi:
        m = _AGE.search(" ".join(lines[:12]))
        tuoi = m.group(1) if m else ""
    price = parse_card_price(body)
    if price:
        prices = [price]
    else:
        prices = sorted(set(v for v in extract_prices(title + " " + body) if 500_000 <= v <= 50_000_000))[:2]
    if not prices:
        return None
    area = _AREA.search(body)
    addr = ""
    if site == "phongtro.vn" and area:
        rest = body[area.end():]
        for _ in range(12):
            rest = rest.lstrip(" \n,·-")
            m = _AMENITY.match(rest)
            if not m:
                break
            rest = rest[m.end():]
        m = re.search(r"^(.*?(?:Hà Nội|Hồ Chí Minh|TP\.?\s?HCM|Đà Nẵng|Hải Phòng|Cần Thơ))", rest.replace("\n", " "))
        addr = (m.group(1) if m else rest.split("\n")[0]).strip()[:120]
    if not addr:
        ward_line = re.sub(r"\s+", " ", " ".join(l for l in lines if _LOC_LINE.match(l) and len(l) < 70)[:140]).strip(" ,")
        addr = extract_address(title + "\n" + body)
        if ward_line and norm(ward_line) not in norm(addr) and norm(addr) not in norm(ward_line):
            addr = (addr + " — " if addr else "") + ward_line
        elif ward_line and len(ward_line) > len(addr):
            addr = ward_line
    if not addr:
        m = re.search(r"([^\n]{4,120}Hà Nội)", body)
        addr = m.group(1).strip() if m else ""
    desc = re.sub(r"\s+", " ", body).strip()
    return {"title": title, "prices": prices, "price": prices[0], "dien_tich": (area.group(0) if area else ""),
            "dia_chi": addr[:160], "tuoi": tuoi, "text": desc}


# ---------------------------------------------------------------- QUÉT 1 WEB (generator: yield sau mỗi trang)
def crawl_web_gen(fetcher, site, gu, cfg, dedup, add, log, stop, max_pages=4, notes=None):
    """notes: dict để ghi lại tình trạng nguồn (bị chặn, không đọc được...). add(kind, prices, text, link, imgs, areas_hit,
    nhom, tuoi, places, extra)."""
    from nhatro_scraper import _kw_ok, match_areas, match_places
    spec = SITES[site]
    areas, kws = cfg["areas"], cfg["keywords"]
    pmin, pmax, max_age = cfg["pmin"], cfg["pmax"], cfg.get("max_age_days", 0)
    notes = notes if notes is not None else {}
    if isinstance(gu, (list, tuple)):                       # tương thích: danh sách phường Hà Nội
        gu = units_from_cfg({"wards": list(gu)})
    units = spec["units"](gu or {})
    province = (gu or {}).get("province", "")
    if not units and not province:
        log(f"[{site}] chưa xác định được tỉnh/thành để tìm — bỏ qua nguồn này (có thể nhập tay tỉnh/quận/phường).")
        notes[site] = "chưa có khu vực"
        return
    st = {"produced": False}

    def plan():
        for u in units:
            yield u, False
        if not st["produced"] and province and spec.get("purls"):
            log(f"[{site}] không đọc được trang theo phường/quận — thử trang theo tỉnh/thành {province} (chỉ giữ tin nhắc đúng khu vực).")
            yield {"name": province, "full": province, "province": province}, True

    good = 0                                                # chỉ số mẫu URL đã chạy được -> thử trước ở đơn vị sau
    for unit, plevel in plan():
        label = unit["name"]
        for pg in range(1, max_pages + 1):
            if stop():
                return
            items, last = [], None
            cands = spec["purls"](province, pg) if plevel else spec["urls"](unit, pg)
            order = ([cands[good]] + [x for i, x in enumerate(cands) if i != good]) if (good < len(cands) and not plevel) else cands
            for url in order:
                last = fetcher.get(url)
                yield
                if last.disallowed:
                    log(f"[{site}] robots.txt không cho phép đọc trang này — bỏ qua nguồn.")
                    notes[site] = "robots.txt không cho phép"
                    return
                if last.blocked:
                    log(f"[{site}] trang chặn bot/captcha — bỏ qua nguồn này (tool không vượt captcha).")
                    notes[site] = "bị chặn bot"
                    return
                if last.ok:
                    items = cards_from_html(last.text, url, spec["link_rx"])
                    if items:
                        if not plevel:
                            good = cands.index(url)
                        break
            if not items:
                if pg == 1:
                    log(f"[{site}] {label}: không đọc được tin ({last.status if last else '?'}).")
                break
            st["produced"] = True
            new = 0
            for c in items:
                if stop():
                    return
                if c["link"] in dedup:
                    continue
                dedup.add(c["link"])
                new += 1
                p = parse_card(c, site)
                if not p:
                    continue
                inr = [v for v in p["prices"] if pmin <= v <= pmax]
                age = parse_age_days(p["tuoi"])
                if not inr or (max_age and age is not None and age > max_age):
                    continue
                blob = p["title"] + " " + p["dia_chi"]
                if not _kw_ok(blob + " " + p["text"], kws):
                    continue
                import phantich
                if phantich.het_phong(p["title"] + " " + p["text"]) or (cfg.get("prefs") and phantich.mau_thuan(p["title"] + " " + p["text"], cfg["prefs"])):
                    continue
                hit = match_areas(blob, areas)
                places = match_places(blob + " " + p["text"], areas)
                if plevel and not (hit or places):
                    continue                                 # trang cả tỉnh: chỉ giữ tin nhắc đúng khu vực
                ah = hit or ([areas[0]["label"]] if len(areas) == 1 else [label])
                add(site, inr, p["text"], c["link"], c.get("imgs", []), ah, site, p["tuoi"], places,
                    {"nguon": site, "tieu_de": p["title"], "dien_tich": p["dien_tich"], "dia_chi": p["dia_chi"]})
            log(f"[{site}] {label} - trang {pg}: {len(items)} tin ({new} mới), {cfg['_count']()} tin trong báo cáo")
            if new == 0:
                break
