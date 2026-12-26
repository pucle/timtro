"""
Tiện ích bảo mật dùng chung (chỉ stdlib — 0 thư viện ngoài):
- Chặn SSRF: chỉ cho phép http/https tới danh sách host cho phép; phân giải DNS chặn IP nội bộ/loopback/link-local; kiểm tra lại sau redirect.
- An toàn URL hiển thị (chống javascript:/data: XSS) và an toàn ô CSV (chống Formula Injection).
- Che SĐT/cookie/token trước khi ghi log.
"""
import ipaddress
import re
import socket
import urllib.parse

ALLOWED_WEB_HOSTS = frozenset({
    "phongtro.vn", "www.phongtro.vn",
    "muaban.net", "www.muaban.net",
    "guland.vn", "www.guland.vn",
    "www.nhatot.com", "nhatot.com",
    "batdongsan.com.vn", "www.batdongsan.com.vn",
})

ALLOWED_GEO_HOSTS = frozenset({
    "nominatim.openstreetmap.org",
    "photon.komoot.io",
    "rsapi.goong.io",
    "maps.googleapis.com",
    "overpass-api.de",
    "overpass.kumi.systems",
    "maps.mail.ru",
})

ALLOWED_IMAGE_SUFFIXES = (
    ".phongtro.vn", ".muaban.net", ".guland.vn", ".nhatot.com", ".chotot.com", ".batdongsan.com.vn",
    ".fbcdn.net", ".cdn.chotot.com", ".static.chotot.com",
)

_PHONE_RX = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]*\d){8,10}(?!\d)")
_SECRET_RX = re.compile(r"(?i)(c_user|xs|fr|datr|sb|tt_sid|tt_access|cookie|authorization|api_key|key)=([^;&\s]+)")
_CSV_DANGER = ("=", "+", "-", "@", "\t", "\r")


def is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified)


def _host_allowed(host: str, allow_hosts=None, allow_suffixes=None) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return False
    if allow_hosts is not None and h in {x.lower().rstrip(".") for x in allow_hosts}:
        return True
    if allow_suffixes is not None:
        return any(h == s.lstrip(".") or h.endswith(s) for s in allow_suffixes)
    return False


def validate_url(url: str, allow_hosts=None, allow_suffixes=None, resolve_dns: bool = True) -> tuple[bool, str]:
    """Kiểm tra URL an toàn chống SSRF. Trả về (ok, lý do lỗi)."""
    if not isinstance(url, str) or not url.strip():
        return False, "URL trống"
    try:
        p = urllib.parse.urlsplit(url.strip())
    except Exception:
        return False, "URL không hợp lệ"
    if p.scheme.lower() not in ("http", "https"):
        return False, f"scheme không cho phép: {p.scheme}"
    if p.username or p.password:
        return False, "không cho phép thông tin đăng nhập trong URL"
    host = (p.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "thiếu tên miền"
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        return False, f"chặn host nội bộ: {host}"
    if allow_hosts is not None or allow_suffixes is not None:
        if not _host_allowed(host, allow_hosts, allow_suffixes):
            return False, f"host không nằm trong danh sách cho phép: {host}"
    # Nếu host là IP trực tiếp, chặn ngay IP nội bộ
    try:
        ip = ipaddress.ip_address(host)
        if not is_public_ip(str(ip)):
            return False, f"chặn IP nội bộ: {host}"
        return True, ""
    except ValueError:
        pass
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as e:
            return False, f"không phân giải được DNS: {e}"
        if not infos:
            return False, "DNS không trả về địa chỉ IP"
        for info in infos:
            ip_str = info[4][0]
            if not is_public_ip(ip_str):
                return False, f"DNS trỏ tới IP nội bộ ({ip_str})"
    return True, ""


def safe_href(url: str) -> str:
    """Chỉ giữ URL có scheme http/https để chèn vào href; tránh javascript:/data:/vbscript:."""
    u = (url or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
    except Exception:
        return ""
    if p.scheme.lower() in ("http", "https") and p.netloc:
        return u
    return ""


def csv_safe(val) -> str:
    """Chống CSV Formula Injection khi mở bằng Excel/Google Sheets."""
    s = "" if val is None else str(val)
    if s and s[0] in _CSV_DANGER:
        return "'" + s
    return s


def csv_safe_row(row: dict) -> dict:
    return {k: csv_safe(v) for k, v in row.items()}


def redact_log(msg: str) -> str:
    """Che SĐT, cookie, token khỏi chuỗi trước khi ghi log hoặc trả về người dùng."""
    s = str(msg or "")
    s = _SECRET_RX.sub(lambda m: f"{m.group(1)}=***", s)
    s = _PHONE_RX.sub(lambda m: (lambda d: d[:3] + "****" + d[-3:] if len(d) >= 9 else "***")(re.sub(r"\D", "", m.group(0))), s)
    return s
