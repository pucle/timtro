"""
Địa điểm: chọn trường ĐH (hoặc toạ độ / tên địa điểm) + bán kính km
  -> phường lân cận, tên đường/khu vực lân cận (OpenStreetMap), bản đồ.

LƯU Ý: toạ độ trường và tâm phường dưới đây là XẤP XỈ (sai số vài trăm mét đến ~1 km), đủ để chọn khu vực
quanh bán kính 1–5 km. Muốn chính xác hơn, sửa trong file khuvuc_tuychinh.json (xem hàm load_custom).
"""
import json
import os
import ssl
import threading
import time
import math
import re
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from nhatro_scraper import norm

BASE = Path(__file__).parent
CACHE = Path(os.environ.get("TIMTRO_DATA") or BASE) / "geo_cache.json"      # trên Render nằm ở ổ đĩa bền /data
_CACHE_LOCK = threading.Lock()
CUSTOM = BASE / "khuvuc_tuychinh.json"     # tuỳ chọn: {"truong": {"Tên": [lat, lon, "tên ngắn"]}, "phuong": {"Tên": [lat, lon]}}
UA = {"User-Agent": "timtro-personal-tool/2.0 (hoc sinh tim phong tro)"}

# tên, lat, lon, tên ngắn (dùng làm từ khóa tìm), alias bổ sung (viết tắt/ghép)
UNIVERSITIES = {
    "Cụm Bách – Kinh – Xây (Bách khoa + KTQD + Xây dựng)": (21.0015, 105.8433, "Bách Kinh Xây",
        ["bach kinh xay", "bach kih xay", "bach khoa", "kinh te quoc dan", "dai hoc xay dung", "nuce", "hust"]),
    "ĐH Bách khoa Hà Nội": (21.0050, 105.8433, "Bách Khoa", ["bach khoa", "hust"]),
    "ĐH Kinh tế Quốc dân": (21.0000, 105.8439, "Kinh tế Quốc dân", ["kinh te quoc dan"]),
    "ĐH Xây dựng Hà Nội": (20.9998, 105.8426, "Đại học Xây dựng", ["dai hoc xay dung", "nuce"]),
    "ĐH Kinh tế - Kỹ thuật Công nghiệp (UNETI, Minh Khai)": (20.9966, 105.8676, "UNETI", ["uneti"]),
    "ĐH Y Hà Nội": (21.0035, 105.8295, "Đại học Y Hà Nội", ["y ha noi"]),
    "Học viện Ngân hàng (Chùa Bộc)": (21.0080, 105.8270, "Học viện Ngân hàng", ["hoc vien ngan hang"]),
    "ĐH Thủy lợi (Tây Sơn)": (21.0073, 105.8220, "Đại học Thủy lợi", ["thuy loi"]),
    "ĐH Khoa học Tự nhiên (Nguyễn Trãi)": (20.9946, 105.8035, "Khoa học Tự nhiên Nguyễn Trãi", ["khoa hoc tu nhien"]),
    "ĐH Ngoại thương (Chùa Láng)": (21.0226, 105.8015, "Ngoại thương", ["ngoai thuong"]),
    "ĐH Giao thông vận tải (Cầu Giấy)": (21.0275, 105.8040, "Giao thông vận tải", ["giao thong van tai"]),
    "ĐH Quốc gia / Sư phạm (Xuân Thủy)": (21.0380, 105.7830, "Xuân Thủy", ["xuan thuy"]),
    "ĐH Thương mại (Hồ Tùng Mậu)": (21.0366, 105.7742, "Đại học Thương mại", ["thuong mai"]),
    "ĐH Công nghiệp Hà Nội (Minh Khai, Bắc Từ Liêm)": (21.0535, 105.7345, "Đại học Công nghiệp", ["dai hoc cong nghiep"]),
}

# Phường nội thành Hà Nội (sau sắp xếp 2025): tên, lat, lon (xấp xỉ)
WARDS = [
    ("Hoàn Kiếm", 21.0290, 105.8530), ("Cửa Nam", 21.0245, 105.8435), ("Ba Đình", 21.0365, 105.8330),
    ("Ngọc Hà", 21.0425, 105.8265), ("Giảng Võ", 21.0265, 105.8150), ("Hồng Hà", 21.0420, 105.8600),
    ("Tây Hồ", 21.0690, 105.8230), ("Nghĩa Đô", 21.0460, 105.8000), ("Cầu Giấy", 21.0330, 105.7920),
    ("Yên Hòa", 21.0170, 105.7900), ("Láng", 21.0190, 105.8050), ("Ô Chợ Dừa", 21.0185, 105.8260),
    ("Đống Đa", 21.0125, 105.8290), ("Văn Miếu - Quốc Tử Giám", 21.0270, 105.8360), ("Kim Liên", 21.0070, 105.8380),
    ("Thanh Xuân", 20.9960, 105.8150), ("Khương Đình", 20.9850, 105.8110), ("Phương Liệt", 20.9930, 105.8340),
    ("Hai Bà Trưng", 21.0130, 105.8540), ("Vĩnh Tuy", 20.9985, 105.8725), ("Bạch Mai", 21.0005, 105.8510),
    ("Tương Mai", 20.9890, 105.8500), ("Định Công", 20.9830, 105.8300), ("Hoàng Mai", 20.9775, 105.8625),
    ("Hoàng Liệt", 20.9640, 105.8390), ("Yên Sở", 20.9700, 105.8780), ("Lĩnh Nam", 20.9760, 105.8890),
    ("Vĩnh Hưng", 20.9830, 105.8760), ("Thanh Liệt", 20.9560, 105.8120), ("Bồ Đề", 21.0470, 105.8640),
    ("Long Biên", 21.0450, 105.8900),
]
WARD_MARGIN_KM = 0.7     # phường là vùng chứ không phải điểm: nới bán kính thêm chút khi lọc theo tâm phường
# phường gộp lớn thì "nửa chiều rộng" lớn hơn (km) — để không loại nhầm phường mà rìa của nó nằm trong bán kính
WARD_EXTENT = {"Hoàng Mai": 1.8, "Hoàng Liệt": 1.6, "Lĩnh Nam": 1.6, "Yên Sở": 1.4, "Vĩnh Hưng": 1.2,
               "Tương Mai": 1.1, "Định Công": 1.2, "Bạch Mai": 1.0, "Thanh Liệt": 1.5, "Long Biên": 1.5,
               "Hồng Hà": 1.5, "Tây Hồ": 1.8, "Thanh Xuân": 1.0, "Hai Bà Trưng": 0.9}


def load_custom():
    try:
        return json.loads(CUSTOM.read_text(encoding="utf-8"))
    except Exception:
        return {}


def universities():
    d = dict(UNIVERSITIES)
    for name, v in load_custom().get("truong", {}).items():
        d[name] = (float(v[0]), float(v[1]), v[2] if len(v) > 2 else name, [])
    return d


def wards():
    d = {n: (a, b) for n, a, b in WARDS}
    for name, v in load_custom().get("phuong", {}).items():
        d[name] = (float(v[0]), float(v[1]))
    return [(n, a, b) for n, (a, b) in d.items()]


def haversine(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def nearby_wards(lat, lon, radius_km):
    out = []
    for n, a, b in wards():
        d = haversine(lat, lon, a, b)
        if d <= radius_km + WARD_EXTENT.get(n, WARD_MARGIN_KM):
            out.append((n, round(d, 2), a, b))
    return sorted(out, key=lambda x: x[1])


# ---------------------------------------------------------------- TÂM ĐIỂM
_LATLON = re.compile(r"^\s*(-?\d{1,2}\.\d+)\s*[,;\s]\s*(-?\d{2,3}\.\d+)\s*$")


_CACHE_MEM = None
_NOM_LAST = [0.0]


def _load_cache_mem():
    global _CACHE_MEM
    if _CACHE_MEM is None:
        try:
            _CACHE_MEM = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            _CACHE_MEM = {}
    return _CACHE_MEM


def _cache_get(key):
    with _CACHE_LOCK:
        v = _load_cache_mem().get(key)
        return [tuple(x) for x in v] if v is not None else None


def _cache_put(key, val):
    with _CACHE_LOCK:
        try:
            cache = _load_cache_mem()
            cache[key] = val
            # Giới hạn kích thước cache để tránh phình RAM/disk
            if len(cache) > 2000:
                for old_k in list(cache.keys())[: len(cache) - 2000]:
                    cache.pop(old_k, None)
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE.with_suffix(".tmp")
            tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            tmp.replace(CACHE)
        except Exception:
            pass


def _ckey(prefix, lat, lon, radius_km):
    return f"{prefix}{round(lat, 3)},{round(lon, 3)},{radius_km}"          # ~110 m: bấm lệch vài chục mét vẫn trúng cache


def _ua_headers():
    mail = os.environ.get("NOMINATIM_EMAIL", "").strip()
    return {"User-Agent": "timtro-web/3.0 (+tim-phong-tro" + (f"; {mail}" if mail else "") + ")", "Accept": "application/json"}


def _ssl_contexts():
    """Thử kho chứng chỉ certifi trước (Python trên Windows hay thiếu/hỏng kho gốc), rồi kho của hệ điều hành."""
    out = []
    try:
        import certifi
        out.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    out.append(ssl.create_default_context())
    return out


def _is_ssl_error(e):
    return isinstance(e, ssl.SSLError) or isinstance(getattr(e, "reason", None), ssl.SSLError)


def _http_json(url, data=None, timeout=70, insecure_ok=False):
    """GET/POST JSON an toàn: luôn xác thực TLS (trừ khi TIMTRO_ALLOW_INSECURE_SSL=1) và chặn SSRF."""
    import netsec
    ok, reason = netsec.validate_url(url, allow_hosts=netsec.ALLOWED_GEO_HOSTS)
    if not ok:
        raise RuntimeError(f"URL bản đồ không được phép: {reason}")
    last = None
    ctxs = _ssl_contexts()
    if insecure_ok and os.environ.get("TIMTRO_ALLOW_INSECURE_SSL", "") == "1":
        bad = ssl.create_default_context()
        bad.check_hostname, bad.verify_mode = False, ssl.CERT_NONE
        ctxs.append(bad)
    for ctx in ctxs:
        req = urllib.request.Request(url, data=data, headers=_ua_headers())
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                raw = r.read(5 * 1024 * 1024 + 1)
                if len(raw) > 5 * 1024 * 1024:
                    raise RuntimeError("phản hồi dịch vụ bản đồ quá lớn")
                return json.loads(raw.decode("utf-8"))
        except Exception as e:  # noqa
            last = e
            if _is_ssl_error(e):
                continue
            raise
    raise last


def geocode(text):
    """'21.005, 105.843' | tên trường có sẵn | tên địa điểm bất kỳ (Nominatim). Trả về (lat, lon, tên_ngắn, alias)."""
    text = (text or "").strip()
    m = _LATLON.match(text)
    if m:
        return float(m.group(1)), float(m.group(2)), "khu vực đã chọn", []
    for name, (lat, lon, short, al) in universities().items():
        if norm(text) and norm(text) in norm(name):
            return lat, lon, short, al
    q = urllib.parse.urlencode({"q": text + ", Hà Nội", "format": "json", "limit": 1, "countrycodes": "vn"})
    res = _http_json("https://nominatim.openstreetmap.org/search?" + q, timeout=20)
    if not res:
        raise RuntimeError(f"Không tìm thấy địa điểm “{text}”. Thử nhập toạ độ dạng 21.005, 105.843 (chuột phải trên Google Maps → sao chép toạ độ).")
    return float(res[0]["lat"]), float(res[0]["lon"]), text, []


# ---------------------------------------------------------------- TÊN ĐƯỜNG / KHU VỰC (OpenStreetMap)
_PREFIX = re.compile(r"^(phố|đường|đại lộ|quốc lộ|ngõ|ngách|hẻm|khu đô thị|khu tập thể|tổ dân phố)\s+", re.I)
_STOP = {"cho", "nha tho", "bo song", "tap the", "khu tap the", "dai lo", "duong bo", "cong vien", "truong hoc"}


def clean_place(name):
    n = _PREFIX.sub("", (name or "").strip())
    if not n or re.search(r"\d", n):
        return None
    k = norm(n)
    if len(k) < 5 or k in _STOP:
        return None
    return n


def osm_names(lat, lon, radius_km):
    """Trả về list (tên_đẹp, khoảng_cách_km) — đường và khu dân cư trong bán kính. Cần Internet; có cache."""
    key = _ckey("names3:", lat, lon, radius_km)
    hit = _cache_get(key)
    if hit is not None:
        return hit
    r = int(radius_km * 1000)
    q = (f'[out:json][timeout:60];('
         f'way(around:{r},{lat},{lon})["highway"~"^(trunk|primary|secondary|tertiary|residential|unclassified|living_street|pedestrian)$"]["name"];'
         f'node(around:{r},{lat},{lon})["place"~"^(suburb|quarter|neighbourhood|locality|hamlet|village)$"]["name"];'
         f');out tags center;')
    data = _overpass(q)
    best = {}
    for el in data.get("elements", []):
        nm = clean_place(el.get("tags", {}).get("name"))
        c = el.get("center") or el
        if not nm or "lat" not in c:
            continue
        d = haversine(lat, lon, c["lat"], c["lon"])
        k = norm(nm)
        if k not in best or d < best[k][1]:
            best[k] = (nm, round(d, 2), round(c["lat"], 5), round(c["lon"], 5))
    out = sorted(best.values(), key=lambda x: x[1])
    if out:
        _cache_put(key, out)
    return out


# ---------------------------------------------------------------- DỰNG "KHU VỰC" CHO SCRAPER
def build_geo_area(label, short, uni_aliases, ward_rows, names=None, center=None, radius=None):
    """Trả về dict khu vực dùng trong nhatro_scraper: aliases (đã norm) + display + queries + wards."""
    display, aliases = {}, []

    def add(pretty):
        k = norm(pretty)
        if len(k) >= 4 and k not in display:
            display[k] = pretty
            aliases.append(k)

    for a in uni_aliases:
        k = norm(a)
        if k not in display:
            display[k] = short
            aliases.append(k)
    add(short)
    for w in ward_rows:
        add(w[0].split(" - ")[0])
    coords = {}
    for w in ward_rows:                       # phường: (tên, km, lat, lon)
        coords[w[0].split(" - ")[0]] = [w[2], w[3], w[1]]
    for item in (names or [])[:250]:          # đường/khu: (tên, km, lat, lon) — bản cache cũ chỉ có 2 phần tử
        add(item[0])
        if len(item) >= 4:
            coords.setdefault(item[0], [item[2], item[3], item[1]])
    if center:
        coords.setdefault(short, [center[0], center[1], 0.0])
    wnames = [w[0] for w in ward_rows]
    nearest = [item[0] for item in (names or [])[:6]]
    queries = [f"phòng trọ {short}", f"nhà trọ sinh viên {short}"]
    queries += [f"phòng trọ {x}" for x in wnames[:3] + nearest[:4]]
    return {"label": label, "aliases": aliases, "display": display, "queries": list(dict.fromkeys(queries))[:9],
            "group_queries": [f"trọ sinh viên {short}", f"phòng trọ {short}", f"nhà trọ {wnames[0] if wnames else short}"],
            "search_terms": [short] + wnames[:2], "wards": wnames, "coords": coords,
            **({"center": tuple(center), "radius": radius} if center else {})}


# ---------------------------------------------------------------- BẢN ĐỒ
def map_html(path, center, radius_km, title, ward_rows, names=None):
    lat, lon = center
    pts = [{"n": w[0], "d": w[1], "lat": w[2], "lon": w[3]} for w in ward_rows]
    html = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>__T__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css">
<style>html,body{height:100%;margin:0;font-family:Segoe UI,Arial,sans-serif}#m{height:100%}
#p{position:absolute;z-index:999;top:10px;right:10px;background:#fff;padding:10px 14px;border-radius:8px;
box-shadow:0 1px 6px rgba(0,0,0,.3);max-height:80%;overflow:auto;font-size:13px;max-width:300px}
#p b{color:#1f6feb}#p small{color:#666}</style></head><body><div id="m"></div><div id="p"></div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js"></script><script>
const C=[__LAT__,__LON__],R=__R__,W=__W__;
const map=L.map('m').setView(C,13);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'}).addTo(map);
L.marker(C).addTo(map).bindPopup('<b>__T__</b>').openPopup();
const circ=L.circle(C,{radius:R*1000,color:'#1f6feb',fillOpacity:.07}).addTo(map);
W.forEach(w=>{L.circleMarker([w.lat,w.lon],{radius:6,color:'#188038',fillOpacity:.8}).addTo(map)
 .bindTooltip(w.n+' ('+w.d+' km)',{permanent:true,direction:'right',offset:[6,0]})});
map.fitBounds(circ.getBounds().pad(.15));
document.getElementById('p').innerHTML='<b>__T__</b><br><small>Bán kính '+R+' km · toạ độ phường là xấp xỉ</small><hr>'
 +W.map(w=>w.n+' — '+w.d+' km').join('<br>');
</script></body></html>"""
    html = (html.replace("__T__", title).replace("__LAT__", str(lat)).replace("__LON__", str(lon))
            .replace("__R__", str(radius_km)).replace("__W__", json.dumps(pts, ensure_ascii=False)))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(html, encoding="utf-8")
    return path


def open_map(path):
    webbrowser.open(Path(path).resolve().as_uri())


def wards_from_text(text):
    """Khi người dùng chỉ gõ tên khu vực: tìm phường trùng tên; riêng cụm Bách Kinh Xây thì lấy các phường trong 2 km."""
    out = []
    low = norm(text)
    if "bach kinh xay" in low or "bach kih xay" in low:
        lat, lon, _s, _a = UNIVERSITIES[next(iter(UNIVERSITIES))][:4]
        out += [w[0] for w in nearby_wards(lat, lon, 2.0)]
    known = {norm(n): n for n, _a, _b in wards()}
    for part in re.split(r"[,;\n]+", text or ""):
        k = re.sub(r"^(phuong|p)\s+", "", norm(part))
        if k in known and known[k] not in out:
            out.append(known[k])
    return out


# ---------------------------------------------------------------- TOÀN QUỐC: tâm + bán kính -> khu vực để quét
_UNIT_KIND = re.compile(r"^(phường|xã|thị trấn|quận|huyện|thị xã|thành phố|tp\.?)\s", re.I)
HANOI_BOX = (20.55, 21.40, 105.28, 106.03)     # lat_min, lat_max, lon_min, lon_max
OVERPASS = tuple(u.strip() for u in os.environ.get("OVERPASS_URLS", "").split(",") if u.strip()) or (
    "https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter")


def in_hanoi(lat, lon):
    return HANOI_BOX[0] <= lat <= HANOI_BOX[1] and HANOI_BOX[2] <= lon <= HANOI_BOX[3]


def _overpass(q, timeout=30):
    """Gọi SONG SONG vài máy chủ Overpass và lấy cái trả lời hợp lệ đầu tiên (thay vì chờ từng cái hết giờ). Tối đa 2 vòng."""
    import concurrent.futures as cf
    body = urllib.parse.urlencode({"data": q}).encode()
    errs = {}

    def one(ep):
        r = _http_json(ep, data=body, timeout=timeout, insecure_ok=True)
        if not isinstance(r, dict) or "elements" not in r:
            raise RuntimeError("phản hồi không hợp lệ")
        return r

    for rnd in range(2):
        eps = OVERPASS[:4] if rnd == 0 else OVERPASS
        ex = cf.ThreadPoolExecutor(max_workers=len(eps))
        futs = {ex.submit(one, ep): ep for ep in eps}
        try:
            for f in cf.as_completed(futs, timeout=timeout + 5):
                try:
                    res = f.result()
                except Exception as e:  # noqa
                    errs[futs[f]] = f"{type(e).__name__} {str(getattr(e, 'reason', e))[:70]}"
                    continue
                ex.shutdown(wait=False, cancel_futures=True)
                return res
        except cf.TimeoutError:
            for f, ep in futs.items():
                errs.setdefault(ep, "hết giờ chờ")
        ex.shutdown(wait=False, cancel_futures=True)
        time.sleep(1.0)
    last = "; ".join(f"{ep.split('/')[2]}: {m}" for ep, m in list(errs.items())[-3:])
    raise RuntimeError(f"Không gọi được OpenStreetMap (Overpass) — {last}.")


def strip_unit(name):
    """'Phường Bạch Mai' -> 'Bạch Mai'; tên chỉ là số ('Phường 6') giữ nguyên để không mơ hồ."""
    rest = _UNIT_KIND.sub("", name or "").strip()
    return name.strip() if rest.isdigit() else rest


def _kind(name):
    return "ward" if re.match(r"^(phường|xã|thị trấn)\s", name or "", re.I) else "district"


def sample_points(lat, lon, radius_km):
    """Tâm + các vòng điểm quanh tâm (để biết những phường/quận nào nằm trong bán kính)."""
    pts = [(lat, lon)]
    rings = [0.5, 1.0] if radius_km <= 3 else [0.35, 0.7, 1.0]
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))
    for f in rings:
        n = 8 if f < 1 else 12
        for i in range(n):
            t = 2 * math.pi * i / n
            pts.append((lat + f * dlat * math.sin(t), lon + f * dlon * math.cos(t)))
    return pts


def osm_admin_units(lat, lon, radius_km):
    """Phường/xã/quận/huyện nằm trong bán kính: hỏi OSM 'điểm này thuộc đơn vị hành chính nào' cho cả lưới điểm (1 truy vấn nhẹ).
    Trả về [(tên_đầy_đủ, 'ward'|'district', km, lat, lon)] + tên tỉnh/thành (admin_level 4) ở phần tử cuối qua hàm admin_units_full."""
    key = _ckey("adm3:", lat, lon, radius_km)
    hit = _cache_get(key)
    if hit is not None:
        return hit
    pts = sample_points(lat, lon, min(radius_km, 10))
    q = ("[out:json][timeout:60];(" + "".join(f"is_in({a:.5f},{b:.5f});" for a, b in pts) + ")->.a;"
         'rel(pivot.a)["boundary"="administrative"]["admin_level"~"^(4|6|7|8|9|10)$"]["name"];out tags center;')
    data = _overpass(q)
    best = {}
    for el in data.get("elements", []):
        t = el.get("tags", {})
        nm, lvl, c = (t.get("name") or "").strip(), str(t.get("admin_level", "")), el.get("center")
        if not nm or not c:
            continue
        d = haversine(lat, lon, c["lat"], c["lon"])
        kind = "province" if lvl == "4" else ("district" if lvl in ("6", "7") else "ward")
        if kind != "province" and not _UNIT_KIND.match(nm):
            continue
        if nm not in best or d < best[nm][2]:
            best[nm] = (nm, kind, round(d, 2), round(c["lat"], 5), round(c["lon"], 5))
    out = sorted(best.values(), key=lambda x: (x[1] == "province", x[2]))
    if out:
        _cache_put(key, out)
    return out


def units_from_reverse(lat, lon, radius_km, rev0=None):
    """Phương án dự phòng khi Overpass không phản hồi: hỏi Nominatim tại vài điểm (chậm hơn nhưng chắc chắn)."""
    import geo_provider
    out, seen = [], set()
    for i, (a, b) in enumerate(sample_points(lat, lon, radius_km)[:1] + sample_points(lat, lon, radius_km)[1:9:2]):
        rv = rev0 if (i == 0 and rev0) else geo_provider.reverse(a, b)
        for kind, nm in (("ward", rv.get("ward")), ("district", rv.get("district"))):
            if nm and nm not in seen:
                seen.add(nm)
                out.append((nm, _kind(nm) if _UNIT_KIND.match(nm) else kind, round(haversine(lat, lon, a, b), 2), a, b))
    return out


class _Bg:
    """Chạy hàm ở luồng nền (daemon); luồng vẫn chạy tiếp và ghi cache kể cả khi ta đã thôi chờ."""

    def __init__(self, fn, *a):
        self.res, self.err = None, None
        self.t = threading.Thread(target=self._run, args=(fn,) + a, daemon=True)
        self.t.start()

    def _run(self, fn, *a):
        try:
            self.res = fn(*a)
        except Exception as e:  # noqa
            self.err = e

    def wait(self, timeout):
        self.t.join(max(0.0, timeout))
        return not self.t.is_alive()


UNITS_WAIT = 12      # giây chờ Overpass trước khi chạy song song phương án dự phòng Nominatim
NAMES_WAIT = 15      # giây tối đa chờ tên đường; quá hạn thì quét luôn, tên đường tiếp tục tải nền (lần sau có sẵn trong cache)


def resolve_area(lat, lon, radius_km, short, rev=None, label=None, admin=None):
    """Tâm + bán kính -> khu vực. Hà Nội dùng bảng phường MỚI (2025); nơi khác dùng ranh giới OSM (lưới điểm), dự phòng Nominatim.
    admin={'province','districts','wards'}: người dùng sửa tay -> dùng đúng như vậy.
    Trả về: province, wards[{name,km,lat,lon}], districts[], names[], area, geo_units, warnings[], source."""
    rev = rev or {}
    warn, source = [], ""
    t0 = time.monotonic()
    names_bg = _Bg(osm_names, lat, lon, radius_km)                      # tên đường tải song song với phần còn lại
    province = rev.get("province") or ""
    ward_rows, districts, units = [], [], []
    if admin and (admin.get("wards") or admin.get("districts") or admin.get("province")):
        province = admin.get("province") or province
        ward_rows = [(strip_unit(w), 0.0, lat, lon) for w in admin.get("wards", []) if str(w).strip()]
        districts = [d for d in admin.get("districts", []) if str(d).strip()]
        source = "nhập tay"
    elif in_hanoi(lat, lon):
        import nguon_web
        wr = nearby_wards(lat, lon, radius_km)
        ward_rows = [(n, d, a, b) for n, d, a, b in wr]
        districts = [f"Quận {d}" if d not in ("Thanh Trì", "Gia Lâm", "Đông Anh") else f"Huyện {d}"
                     for d in nguon_web._districts([w[0] for w in wr])]
        province, source = "Hà Nội", "bảng phường Hà Nội mới"
    else:
        units_bg = _Bg(osm_admin_units, lat, lon, radius_km)
        if not units_bg.wait(UNITS_WAIT):                                # Overpass chậm: hỏi Nominatim song song, ai xong trước dùng cái đó
            fb_bg = _Bg(units_from_reverse, lat, lon, radius_km, rev)
            while units_bg.t.is_alive() and fb_bg.t.is_alive():
                time.sleep(0.1)
            if units_bg.err is None and not units_bg.t.is_alive() and units_bg.res:
                units, source = units_bg.res, "OpenStreetMap"
            else:
                fb_bg.wait(40)
                if fb_bg.res:
                    units, source = fb_bg.res, "Nominatim (dự phòng)"
                    warn.append("Overpass phản hồi chậm nên dùng Nominatim (kết quả ít chi tiết hơn).")
                else:
                    units_bg.wait(40)
        if not units and units_bg.err is None and units_bg.res:
            units, source = units_bg.res, "OpenStreetMap"
        if units_bg.err is not None and not units:
            warn.append(str(units_bg.err) + " Đang dùng cách dự phòng (chậm hơn).")
        if not units:
            try:
                units = units_from_reverse(lat, lon, radius_km, rev)
                source = source or "Nominatim (dự phòng)"
            except Exception:
                units = []
        prov_units = [u for u in units if u[1] == "province"]
        if prov_units and not province:
            province = prov_units[0][0]
        ward_rows = [(strip_unit(n), km, la, lo) for n, kind, km, la, lo in units if kind == "ward"]
        districts = [n for n, kind, *_ in units if kind == "district"]
        # đảm bảo có đơn vị chứa chính điểm tâm
        if rev.get("district") and rev["district"] not in districts:
            districts.insert(0, rev["district"])
        if rev.get("ward") and strip_unit(rev["ward"]) not in [w[0] for w in ward_rows]:
            ward_rows.insert(0, (strip_unit(rev["ward"]), 0.0, lat, lon))
    if not province:
        warn.append("Chưa xác định được tỉnh/thành — các web tin đăng sẽ bị bỏ qua, Facebook vẫn quét theo tên địa điểm. Bạn có thể nhập tay tỉnh/quận/phường.")
    names = []
    if names_bg.wait(NAMES_WAIT - (time.monotonic() - t0)):
        if names_bg.err is not None:
            warn.append(str(names_bg.err))
        else:
            names = names_bg.res or []
    else:
        warn.append("Tên đường đang tải nền nên lượt này bỏ qua (không ảnh hưởng nguồn web); lần tìm lại cùng khu vực sẽ có sẵn.")
    lbl = label or f"Quanh {short} (≤{radius_km:g} km)"
    area = build_geo_area(lbl, short, [], ward_rows, names, center=(lat, lon), radius=radius_km)
    ward_full = {}
    for n, kind, *_ in units:
        if kind == "ward":
            ward_full[strip_unit(n)] = n
    units_cfg = {"province": province, "wards": [w[0] for w in ward_rows], "districts": districts, "ward_full": ward_full}
    return {"province": province, "wards": [{"name": w[0], "km": w[1], "lat": w[2], "lon": w[3]} for w in ward_rows],
            "districts": districts, "names": names, "area": area, "geo_units": units_cfg, "warnings": warn, "source": source,
            "center": {"district": rev.get("district", ""), "ward": rev.get("ward", "")}}
