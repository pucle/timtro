"""
Tìm địa điểm (trường, khu trọ...) trên bản đồ — dùng cho web, TOÀN QUỐC.

Nhà cung cấp (đặt biến môi trường MAP_PROVIDER):
  nominatim (mặc định, OpenStreetMap, không cần key; bản công cộng giới hạn ~1 yêu cầu/giây và yêu cầu ghi rõ email liên hệ
             -> đặt NOMINATIM_EMAIL; triển khai nhiều người dùng nên tự dựng Nominatim và đặt NOMINATIM_URL, hoặc dùng goong/google)
  goong     (GOONG_API_KEY — dữ liệu Việt Nam, gợi ý địa chỉ tiếng Việt tốt)
  google    (GOOGLE_MAPS_KEY — Geocoding API)
Dự phòng TỰ ĐỘNG: khi Nominatim công cộng từ chối máy chủ (hay gặp trên máy chủ dùng chung IP như Render: lỗi lạ kiểu "629"), tool chuyển sang
Photon (photon.komoot.io, dữ liệu OpenStreetMap, không cần key; đổi bằng PHOTON_URL) và tạm bỏ qua Nominatim 5 phút.
Ô gợi ý/vẽ bản đồ chạy ở trình duyệt (Leaflet), khóa API chỉ nằm ở máy chủ, không lộ ra trang web.
Đổi nền bản đồ bằng MAP_TILE_URL + MAP_ATTRIBUTION (ví dụ MapTiler/Mapbox/Goong tiles).
"""
import os
import threading
import time
from collections import OrderedDict

import httpx

import netsec

TTL = 24 * 3600
MAX_CACHE = 400
MAX_GEO_BYTES = 2 * 1024 * 1024
_nom_down = [0.0]          # thời điểm (time.time) mà Nominatim được thử lại sau khi bị từ chối
_cache, _lock, _last = OrderedDict(), threading.Lock(), [0.0]


class GeoError(Exception):
    pass


def cfg():
    return {"provider": os.environ.get("MAP_PROVIDER", "nominatim").lower(),
            "tile_url": os.environ.get("MAP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png"),
            "attribution": os.environ.get("MAP_ATTRIBUTION", "© OpenStreetMap"),
            "nominatim": os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org").rstrip("/"),
            "email": os.environ.get("NOMINATIM_EMAIL", ""),
            "goong_key": os.environ.get("GOONG_API_KEY", ""), "google_key": os.environ.get("GOOGLE_MAPS_KEY", "")}


def photon_url():
    return os.environ.get("PHOTON_URL", "https://photon.komoot.io").rstrip("/")


_PH_RANK = {"country": 4, "state": 8, "county": 12, "city": 16, "district": 18, "locality": 20, "street": 26, "house": 30}


def _photon_display(p):
    parts, seen = [], set()
    for k in ("name", "street", "district", "locality", "city", "county", "state"):
        v = (p.get(k) or "").strip()
        if v and v not in seen:
            seen.add(v)
            parts.append(v)
    return ", ".join(parts)


def _photon_search(q, limit, client=None):
    d = _get(photon_url() + "/api/", {"q": q, "limit": max(limit * 2, 10), "bbox": "102.1,8.1,109.6,23.5"}, client=client)
    out = []
    for f in d.get("features") or []:
        pr, co = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
        if len(co) < 2 or (pr.get("countrycode") or "VN").upper() != "VN":
            continue
        rank = 30 if pr.get("osm_key") in ("amenity", "tourism", "leisure", "building", "shop", "office") else _PH_RANK.get(pr.get("type"), 22)
        out.append({"name": pr.get("name") or pr.get("street") or q, "display": _photon_display(pr), "lat": float(co[1]), "lon": float(co[0]),
                    "type": pr.get("osm_value", ""), "rank": rank})
    out.sort(key=lambda x: 1 if x["rank"] <= 12 else 0)      # tỉnh/thành xuống cuối (xem search())
    return out[:limit]


def _photon_reverse(lat, lon, client=None):
    d = _get(photon_url() + "/reverse", {"lat": round(lat, 5), "lon": round(lon, 5), "limit": 1}, client=client)
    fs = d.get("features") or []
    if not fs:
        return {}
    pr = fs[0].get("properties") or {}
    province = pr.get("state") or pr.get("city") or ""
    district = pr.get("county") or (pr.get("city") if pr.get("city") != province else "") or ""
    ward = pr.get("district") or pr.get("locality") or ""
    return {"province": province, "district": district, "ward": ward, "display": _photon_display(pr)}


def tiles():
    """Danh sách nguồn ảnh nền (thử lần lượt nếu nguồn trước bị chặn). Mặc định: OSM, dự phòng CARTO."""
    c = cfg()
    out = [{"url": c["tile_url"], "attribution": c["attribution"], "subdomains": "abc"}]
    extra = [u.strip() for u in os.environ.get("MAP_TILE_FALLBACKS", "").split(",") if u.strip()]
    if not extra:
        extra = ["https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"]
    for u in extra:
        out.append({"url": u, "attribution": "© OpenStreetMap © CARTO" if "carto" in u else c["attribution"],
                    "subdomains": "abcd" if "carto" in u else "abc"})
    return out


def _ua():
    c = cfg()
    return "timtro-web/3.0 (+tim-phong-tro" + (f"; {c['email']}" if c["email"] else "") + ")"


def _get(url, params=None, headers=None, timeout=12, throttle=False, client=None):
    ok, reason = netsec.validate_url(url, allow_hosts=netsec.ALLOWED_GEO_HOSTS)
    if not ok:
        raise GeoError(f"URL bản đồ không được phép: {reason}")
    key = (url, tuple(sorted((params or {}).items())))
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL:
            _cache.move_to_end(key)
            return hit[1]
        if throttle:                                  # Nominatim công cộng: tối đa ~1 yêu cầu/giây cho CẢ ứng dụng
            wait = _last[0] + 1.15 - now
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
    try:
        r = (client or httpx).get(url, params=params, headers={"User-Agent": _ua(), "Accept-Language": "vi", **(headers or {})},
                                  timeout=timeout, follow_redirects=False)
        r.raise_for_status()
        if len(r.content) > MAX_GEO_BYTES:
            raise GeoError("Phản hồi dịch vụ bản đồ quá lớn.")
        data = r.json()
    except GeoError:
        raise
    except Exception as e:  # noqa
        raise GeoError(f"Không gọi được dịch vụ bản đồ: {str(e)[:100]}")
    with _lock:
        _cache[key] = (time.time(), data)
        _cache.move_to_end(key)
        while len(_cache) > MAX_CACHE:
            _cache.popitem(last=False)
    return data


def search(q, limit=6, client=None):
    """Gợi ý địa điểm theo tên (toàn quốc). Trả về [{name, display, lat, lon, type}]."""
    q = (q or "").strip()
    if len(q) < 2:
        return []
    c = cfg()
    p = c["provider"]
    if p == "goong" and c["goong_key"]:
        ac = _get("https://rsapi.goong.io/Place/AutoComplete", {"api_key": c["goong_key"], "input": q, "limit": limit}, client=client)
        out = []
        for pr in (ac.get("predictions") or [])[:limit]:
            d = _get("https://rsapi.goong.io/Place/Detail", {"api_key": c["goong_key"], "place_id": pr["place_id"]}, client=client)
            loc = ((d.get("result") or {}).get("geometry") or {}).get("location") or {}
            if "lat" in loc:
                out.append({"name": (pr.get("structured_formatting") or {}).get("main_text") or pr.get("description", ""),
                            "display": pr.get("description", ""), "lat": float(loc["lat"]), "lon": float(loc["lng"]), "type": "place"})
        return out
    if p == "google" and c["google_key"]:
        d = _get("https://maps.googleapis.com/maps/api/geocode/json",
                 {"address": q, "key": c["google_key"], "region": "vn", "language": "vi", "components": "country:VN"}, client=client)
        return [{"name": (r.get("address_components") or [{}])[0].get("long_name", q), "display": r.get("formatted_address", ""),
                 "lat": float(r["geometry"]["location"]["lat"]), "lon": float(r["geometry"]["location"]["lng"]), "type": "place"}
                for r in (d.get("results") or [])[:limit]]
    if time.time() < _nom_down[0]:
        return _photon_search(q, limit, client)
    try:
        res = _get(c["nominatim"] + "/search", {"q": q, "format": "jsonv2", "limit": max(limit * 2, 10), "countrycodes": "vn",
                                                "addressdetails": 0, "accept-language": "vi"}, throttle=True, client=client)
    except GeoError as e1:
        _nom_down[0] = time.time() + 300
        try:
            return _photon_search(q, limit, client)
        except GeoError as e2:
            raise GeoError(f"Cả OpenStreetMap Nominatim và Photon đều không phản hồi ({str(e1)[-70:]} / {str(e2)[-50:]}). Hãy thử lại sau ít phút.")
    out = [{"name": (r.get("name") or r.get("display_name", "").split(",")[0]), "display": r.get("display_name", ""),
            "lat": float(r["lat"]), "lon": float(r["lon"]), "type": r.get("type", ""), "rank": int(r.get("place_rank") or 30)} for r in res]
    # Ranh giới tỉnh/thành (place_rank <= 12) xuống cuối: gõ "Phú Thọ" thường là muốn phường/khu vực ở TP.HCM, không phải tỉnh Phú Thọ.
    out.sort(key=lambda x: 1 if x["rank"] <= 12 else 0)
    return out[:limit]


import re as _re


def _parse_display(display):
    """display_name dạng '..., Phường X, Quận Y, Thành phố Z, 70000, Việt Nam' -> (ward, district, province)."""
    toks = [t.strip() for t in (display or "").split(",")]
    ward = next((t for t in toks if _re.match(r"^(Phường|Xã|Thị trấn)\s", t)), "")
    district = next((t for t in toks if _re.match(r"^(Quận|Huyện|Thị xã)\s", t)), "")
    province = next((t for t in reversed(toks) if _re.match(r"^(Thành phố|Tỉnh)\s", t)), "")
    if not district:    # thành phố thuộc tỉnh / thành phố thuộc thành phố (vd Thành phố Thủ Đức): lấy 'Thành phố' đầu tiên khác tỉnh
        district = next((t for t in toks if _re.match(r"^Thành phố\s", t) and t != province), "")
    return ward, district, province


def reverse(lat, lon, client=None):
    """Tỉnh/thành, quận/huyện, phường/xã tại 1 toạ độ (Nominatim). Lỗi mạng -> dict rỗng (không làm hỏng luồng)."""
    c = cfg()
    if time.time() < _nom_down[0]:
        try:
            return _photon_reverse(lat, lon, client)
        except GeoError:
            return {}
    try:
        r = _get(c["nominatim"] + "/reverse", {"lat": round(lat, 5), "lon": round(lon, 5), "format": "jsonv2", "zoom": 18,
                                                "addressdetails": 1, "accept-language": "vi"}, throttle=True, client=client)
    except GeoError:
        _nom_down[0] = time.time() + 300
        try:
            return _photon_reverse(lat, lon, client)
        except GeoError:
            return {}
    a = r.get("address") or {}
    dw, dd, dp = _parse_display(r.get("display_name", ""))
    province = a.get("state") or a.get("province") or a.get("city") or dp
    district = ""
    for k in ("city_district", "county", "district", "town", "municipality", "city"):
        if a.get(k) and a[k] != province:
            district = a[k]
            break
    district = district or dd
    ward = ""
    for k in ("suburb", "quarter", "neighbourhood", "village", "hamlet"):
        if a.get(k):
            ward = a[k]
            break
    ward = ward or dw
    return {"province": province, "district": district, "ward": ward, "display": r.get("display_name", "")}
