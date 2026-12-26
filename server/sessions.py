"""Phiên ẩn danh (không tài khoản): mỗi trình duyệt có 1 mã phiên; cookie Facebook của phiên được MÃ HÓA khi lưu."""
import hmac
import json
import os
import secrets
import shutil
import threading
import time
from pathlib import Path


def normalize_cookies(raw):
    """Nhận JSON từ tiện ích Chrome hoặc 'Cookie-Editor' -> danh sách cookie định dạng Playwright. Chỉ giữ facebook.com."""
    if isinstance(raw, str):
        raw = json.loads(raw)
    if isinstance(raw, dict) and "cookies" in raw:
        raw = raw["cookies"]
    if not isinstance(raw, list):
        raise ValueError("Cookie phải là một danh sách JSON.")
    out = []
    ss_map = {"no_restriction": "None", "none": "None", "lax": "Lax", "strict": "Strict"}
    for c in raw:
        if not isinstance(c, dict):
            continue
        name, value, dom = c.get("name"), c.get("value"), str(c.get("domain") or "").lower()
        if not name or value is None or not dom.endswith("facebook.com"):
            continue
        item = {"name": str(name), "value": str(value), "domain": dom, "path": c.get("path") or "/",
                "httpOnly": bool(c.get("httpOnly")), "secure": bool(c.get("secure", True))}
        exp = c.get("expires", c.get("expirationDate"))
        if isinstance(exp, (int, float)) and exp > 0:
            item["expires"] = float(exp)
        ss = ss_map.get(str(c.get("sameSite", "")).lower())
        if ss:
            item["sameSite"] = ss
        out.append(item)
    names = {c["name"] for c in out}
    if not {"c_user", "xs"} <= names:
        raise ValueError("Thiếu cookie c_user hoặc xs của facebook.com — hãy đăng nhập Facebook rồi xuất lại.")
    return out


class SessionStore:
    def __init__(self, data_dir):
        self.root = Path(data_dir) / "sessions"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._fernet = self._make_fernet(Path(data_dir))

    @staticmethod
    def _make_fernet(data_dir):
        from cryptography.fernet import Fernet
        key = os.environ.get("TIMTRO_SECRET", "").strip().encode()
        keyfile = data_dir / "secret.key"
        if not key:
            if keyfile.exists():
                key = keyfile.read_bytes().strip()
            else:
                key = Fernet.generate_key()
                keyfile.write_bytes(key)
                try:
                    os.chmod(keyfile, 0o600)
                except OSError:
                    pass
        return Fernet(key)

    # ---- phiên
    def _dir(self, sid):
        if not sid or not sid.replace("-", "").replace("_", "").isalnum():
            raise ValueError("sid không hợp lệ")
        return self.root / sid

    def new(self):
        sid = secrets.token_urlsafe(24)
        d = self._dir(sid)
        d.mkdir(parents=True)
        meta = {"created": time.time(), "last_seen": time.time(), "code": self._new_code(), "fb": None}
        self._write_meta(sid, meta)
        return sid

    def _new_code(self):
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return "".join(secrets.choice(alphabet) for _ in range(8))

    def exists(self, sid):
        try:
            return (self._dir(sid) / "meta.json").exists()
        except ValueError:
            return False

    def meta(self, sid):
        try:
            return json.loads((self._dir(sid) / "meta.json").read_text(encoding="utf-8"))
        except Exception:
            return None

    def _write_meta(self, sid, meta):
        p = self._dir(sid) / "meta.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)

    def touch(self, sid):
        with self._lock:
            m = self.meta(sid)
            if m:
                m["last_seen"] = time.time()
                self._write_meta(sid, m)

    def find_by_code(self, code):
        code = (code or "").strip().upper()
        if len(code) != 8:
            return None
        found = None
        for d in self.root.iterdir():
            try:
                m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except Exception:
                continue
            cand = str(m.get("code") or "")
            if cand and hmac.compare_digest(cand, code):
                found = d.name
        return found

    # ---- Facebook
    def save_fb(self, sid, cookies, ua=""):
        cookies = normalize_cookies(cookies)
        blob = self._fernet.encrypt(json.dumps({"cookies": cookies, "ua": ua or ""}).encode())
        p = self._dir(sid) / "fb.enc"
        p.write_bytes(blob)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        c_user = next(c["value"] for c in cookies if c["name"] == "c_user")
        with self._lock:
            m = self.meta(sid)
            m["fb"] = {"c_user": c_user[:3] + "•••" + c_user[-3:], "saved_at": time.time(), "ok": None, "checked_at": None}
            self._write_meta(sid, m)
        return m["fb"]

    def load_fb(self, sid):
        p = self._dir(sid) / "fb.enc"
        if not p.exists():
            return None
        try:
            d = json.loads(self._fernet.decrypt(p.read_bytes()))
            return d["cookies"], d.get("ua", "")
        except Exception:
            return None

    def set_fb_status(self, sid, ok):
        with self._lock:
            m = self.meta(sid)
            if m and m.get("fb"):
                m["fb"]["ok"], m["fb"]["checked_at"] = ok, time.time()
                self._write_meta(sid, m)

    def delete_fb(self, sid):
        p = self._dir(sid) / "fb.enc"
        if p.exists():
            p.unlink()
        with self._lock:
            m = self.meta(sid)
            if m:
                m["fb"] = None
                self._write_meta(sid, m)

    def delete_all(self, sid):
        shutil.rmtree(self._dir(sid), ignore_errors=True)

    def cleanup(self, ttl_days):
        cutoff = time.time() - ttl_days * 86400
        n = 0
        for d in list(self.root.iterdir()):
            m = None
            try:
                m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except Exception:
                pass
            if m is None or m.get("last_seen", 0) < cutoff:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        return n
