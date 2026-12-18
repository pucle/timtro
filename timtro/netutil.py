"""Tải file qua mạng bền hơn: thử kho chứng chỉ certifi, kho hệ điều hành; với ẢNH công khai mới cho phép bỏ qua xác thực chứng chỉ
(đặt TIMTRO_SSL_STRICT=1 để không bao giờ bỏ qua). Có Referer vì nhiều web chặn tải ảnh trực tiếp (hotlink)."""
import os
import ssl
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def ssl_contexts(insecure_ok=False):
    out = []
    try:
        import certifi
        out.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    out.append(ssl.create_default_context())
    if insecure_ok and os.environ.get("TIMTRO_SSL_STRICT", "") not in ("1", "true"):
        bad = ssl.create_default_context()
        bad.check_hostname, bad.verify_mode = False, ssl.CERT_NONE
        out.append(bad)
    return out


def is_ssl_error(e):
    return isinstance(e, ssl.SSLError) or isinstance(getattr(e, "reason", None), ssl.SSLError)


def fetch_bytes(url, referer="", timeout=20, insecure_ok=True):
    """(bytes, content-type) hoặc (None, "")."""
    p = urllib.parse.urlsplit(url)
    headers = {"User-Agent": UA, "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8", "Accept-Language": "vi,en;q=0.8",
               "Referer": referer or f"{p.scheme}://{p.netloc}/"}
    for ctx in ssl_contexts(insecure_ok):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout, context=ctx) as r:
                return r.read(), r.headers.get("Content-Type", "")
        except Exception as e:  # noqa
            if is_ssl_error(e):
                continue
            return None, ""
    return None, ""
