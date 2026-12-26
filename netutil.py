"""Tải file qua mạng an toàn: xác thực chứng chỉ SSL (mặc định strict), chống SSRF, kiểm tra redirect & giới hạn kích thước.
Có Referer vì nhiều web chặn tải ảnh trực tiếp (hotlink)."""
import os
import ssl
import urllib.parse
import urllib.request

import netsec

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_BYTES = int(os.environ.get("TIMTRO_MAX_IMAGE_BYTES", str(3 * 1024 * 1024)))   # 3 MB/ảnh
MAX_REDIRECTS = 3


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_hosts, allow_suffixes):
        self.allow_hosts = allow_hosts
        self.allow_suffixes = allow_suffixes
        self.count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        if self.count > MAX_REDIRECTS:
            raise urllib.error.URLError("quá nhiều redirect")
        target = urllib.parse.urljoin(req.full_url, newurl)
        ok, reason = netsec.validate_url(target, allow_hosts=self.allow_hosts, allow_suffixes=self.allow_suffixes)
        if not ok:
            raise urllib.error.URLError(f"redirect bị chặn: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, target)


def ssl_contexts(insecure_ok=False):
    out = []
    try:
        import certifi
        out.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    out.append(ssl.create_default_context())
    # Mặc định KHÔNG bao giờ tắt xác thực TLS. Chỉ bật khi chủ máy đặt rõ TIMTRO_ALLOW_INSECURE_SSL=1.
    if insecure_ok and os.environ.get("TIMTRO_ALLOW_INSECURE_SSL", "") == "1":
        bad = ssl.create_default_context()
        bad.check_hostname, bad.verify_mode = False, ssl.CERT_NONE
        out.append(bad)
    return out


def is_ssl_error(e):
    return isinstance(e, ssl.SSLError) or isinstance(getattr(e, "reason", None), ssl.SSLError)


def fetch_bytes(url, referer="", timeout=15, insecure_ok=False, allow_hosts=None, allow_suffixes=None, max_bytes=MAX_BYTES):
    """(bytes, content-type) hoặc (None, ""). Chặn SSRF, kiểm tra lại sau redirect, giới hạn dung lượng."""
    if allow_hosts is None and allow_suffixes is None:
        allow_suffixes = netsec.ALLOWED_IMAGE_SUFFIXES
    ok, _ = netsec.validate_url(url, allow_hosts=allow_hosts, allow_suffixes=allow_suffixes)
    if not ok:
        return None, ""
    p = urllib.parse.urlsplit(url)
    headers = {"User-Agent": UA, "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8", "Accept-Language": "vi,en;q=0.8",
               "Referer": referer or f"{p.scheme}://{p.netloc}/"}
    for ctx in ssl_contexts(insecure_ok):
        try:
            opener = urllib.request.build_opener(
                _SafeRedirectHandler(allow_hosts, allow_suffixes),
                urllib.request.HTTPSHandler(context=ctx),
            )
            with opener.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
                cl = r.headers.get("Content-Length")
                if cl and cl.isdigit() and int(cl) > max_bytes:
                    return None, ""
                data = r.read(max_bytes + 1)
                if len(data) > max_bytes:
                    return None, ""
                return data, r.headers.get("Content-Type", "")
        except Exception as e:  # noqa
            if is_ssl_error(e):
                continue
            return None, ""
    return None, ""
