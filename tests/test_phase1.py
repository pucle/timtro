"""Bộ test offline cho Phase 1 (chạy bằng: python -m unittest discover -s tests -v)."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ["TIMTRO_NO_AUTOAPP"] = "1"
os.environ["TIMTRO_ENABLE_FB_SERVER"] = "0"
os.environ["TIMTRO_SAVE_IMAGES_WEB"] = "0"

import baocao
import engine
import netsec
import nguon_web


class _FakeResp:
    def __init__(self, status_code=200, text="", headers=None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self.encoding = "utf-8"

    def iter_bytes(self):
        yield self.text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeClient:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        return self.handler(url)

    def stream(self, method, url, **kw):
        self.calls.append(url)
        return self.handler(url)


class TestSecurityHelpers(unittest.TestCase):
    def test_ssrf_blocks_bad_schemes_and_private_hosts(self):
        bad = [
            "file:///etc/passwd",
            "javascript:alert(1)",
            "http://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/",
            "http://localhost:8000/api/health",
            "https://user:pass@phongtro.vn/",
            "https://evil.example.com/",
        ]
        for u in bad:
            ok, _ = netsec.validate_url(u, allow_hosts=netsec.ALLOWED_WEB_HOSTS, resolve_dns=False)
            self.assertFalse(ok, f"Should block: {u}")

    def test_ssrf_allows_whitelisted_host(self):
        ok, reason = netsec.validate_url("https://phongtro.vn/cho-thue", allow_hosts=netsec.ALLOWED_WEB_HOSTS, resolve_dns=False)
        self.assertTrue(ok, reason)

    def test_safe_href(self):
        self.assertEqual(netsec.safe_href("https://phongtro.vn/a"), "https://phongtro.vn/a")
        self.assertEqual(netsec.safe_href("http://muaban.net/b"), "http://muaban.net/b")
        self.assertEqual(netsec.safe_href("javascript:alert(1)"), "")
        self.assertEqual(netsec.safe_href("data:text/html,<script>alert(1)</script>"), "")

    def test_csv_formula_injection(self):
        self.assertEqual(netsec.csv_safe("=cmd|' /C calc'!A0"), "'=cmd|' /C calc'!A0")
        self.assertEqual(netsec.csv_safe("+1234"), "'+1234")
        self.assertEqual(netsec.csv_safe("-1234"), "'-1234")
        self.assertEqual(netsec.csv_safe("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(netsec.csv_safe("\tfoo"), "'\tfoo")
        self.assertEqual(netsec.csv_safe("Phòng trọ Bách Khoa"), "Phòng trọ Bách Khoa")

    def test_redact_log(self):
        raw = "LH 0912345678 hoặc +84987654321, xs=secret123; api_key=ABCDEF"
        red = netsec.redact_log(raw)
        self.assertNotIn("0912345678", red)
        self.assertNotIn("987654321", red)
        self.assertNotIn("secret123", red)
        self.assertNotIn("ABCDEF", red)

    def test_baocao_html_escapes_xss_and_bad_schemes(self):
        row = {
            "id": 1, "nguon": "phongtro.vn", "gia": "2.500.000", "gia_so": 2500000,
            "khu_vuc": "Hà Nội", "noi": "Bách Khoa", "dia_chi": "<img src=x onerror=alert(1)>",
            "tieu_de": "<b>bad</b>", "noi_dung": "</script><script>alert(1)</script>",
            "link": "javascript:alert(2)", "links_khac": [{"nguon": "x", "link": "javascript:alert(3)"}],
            "sdt": "0912345678", "diem": 80, "anh": [], "canh_bao": [], "uu_diem": [], "nhuoc_diem": [],
            "tien_ich": [], "so_nguon": 1,
        }
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "baocao.html"
            baocao.export_html([row], {"n": 1, "n_trung": 0, "co_sdt": 1, "co_anh": 0}, {}, td, out)
            html = out.read_text(encoding="utf-8")
            self.assertNotIn("</script><script>alert(1)</script>", html)
            self.assertNotIn("javascript:alert(2)", html)
            self.assertNotIn("javascript:alert(3)", html)
            self.assertIn("safeUrl", html)
            self.assertIn("safeImg", html)


class TestResilience(unittest.TestCase):
    def test_circuit_breaker_and_cooldown(self):
        now = [100.0]
        cb = nguon_web.CircuitBreaker(fail_threshold=2, cooldown=60.0, clock=lambda: now[0])
        self.assertTrue(cb.allow("a.vn")[0])
        cb.record_fail("a.vn", "err1")
        self.assertTrue(cb.allow("a.vn")[0])
        cb.record_fail("a.vn", "err2")
        self.assertFalse(cb.allow("a.vn")[0])
        now[0] += 61.0
        self.assertTrue(cb.allow("a.vn")[0])

    def test_ttl_cache_eviction_and_expiry(self):
        now = [0.0]
        cache = nguon_web.TTLCache(max_items=2, ttl=10.0, clock=lambda: now[0])
        cache.set("k1", "v1")
        cache.set("k2", "v2")
        self.assertEqual(cache.get("k1"), "v1")
        cache.set("k3", "v3")
        self.assertIsNone(cache.get("k2"))  # LRU bị đuổi
        self.assertEqual(cache.get("k1"), "v1")
        now[0] += 11.0
        self.assertIsNone(cache.get("k1"))

    def test_fetcher_403_no_retry_and_opens_cb(self):
        cb = nguon_web.CircuitBreaker(cooldown=120)
        cache = nguon_web.TTLCache(ttl=60)
        client = _FakeClient(lambda u: _FakeResp(403, "Access denied"))
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None, cb=cb, cache=cache, validate_dns=False)
        res = f.get("https://phongtro.vn/test-403")
        self.assertTrue(res.blocked)
        self.assertEqual(len(client.calls), 1)  # không retry 403
        res2 = f.get("https://phongtro.vn/test-403-2")
        self.assertTrue(res2.blocked)
        self.assertEqual(len(client.calls), 1)  # bị circuit breaker ngắt

    def test_fetcher_429_respects_retry_after(self):
        sleeps = []
        seq = [_FakeResp(429, "", {"retry-after": "2"}), _FakeResp(200, "<html>ok</html>")]
        client = _FakeClient(lambda u: seq.pop(0))
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=sleeps.append,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(), validate_dns=False)
        res = f.get("https://muaban.net/test-429")
        self.assertTrue(res.ok)
        self.assertIn(2.0, sleeps)

    def test_fetcher_500_retries_then_succeeds(self):
        seq = [_FakeResp(502, ""), _FakeResp(200, "<html>recovered</html>")]
        client = _FakeClient(lambda u: seq.pop(0))
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(), validate_dns=False)
        res = f.get("https://guland.vn/test-500")
        self.assertTrue(res.ok)
        res2 = f.get("https://guland.vn/test-500")
        self.assertTrue(res2.cached)
        self.assertEqual(len(client.calls), 2)  # lần 3 lấy từ cache

    def test_fetcher_blocks_redirect_to_evil_host(self):
        client = _FakeClient(lambda u: _FakeResp(302, "", {"location": "http://127.0.0.1/secret"}))
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(), validate_dns=False)
        res = f.get("https://phongtro.vn/redir")
        self.assertTrue(res.blocked)
        self.assertEqual(len(client.calls), 1)

    def test_fetcher_rejects_oversized_body(self):
        client = _FakeClient(lambda u: _FakeResp(200, "A" * 5000))
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(), validate_dns=False, max_bytes=1024)
        res = f.get("https://phongtro.vn/big")
        self.assertFalse(res.ok)

    def test_engine_parallel_isolates_failing_source(self):
        sample_html = (
            '<html><body>'
            '<div class="card"><a href="https://phongtro.vn/cho-thue-phong-tro/12345">Phòng trọ Bách Khoa 20m2</a>'
            '<p>2.5 triệu/tháng · 20m2 · Khép kín · Điều hòa · Bạch Mai, Hai Bà Trưng, Hà Nội · Hôm nay</p></div>'
            '</body></html>'
        )
        def handler(url):
            if "muaban.net" in url:
                return _FakeResp(403, "Access denied")
            return _FakeResp(200, sample_html)

        client = _FakeClient(handler)
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(), validate_dns=False)
        cfg = {
            "areas": [{"label": "Bách Khoa", "names": ["Bạch Mai"], "aliases": ["bach khoa"], "queries": ["Bách Khoa"]}],
            "pmin": 1_000_000, "pmax": 4_000_000, "keywords": [], "save_images": False,
            "use_web": True, "web_sites": ["phongtro.vn", "muaban.net"],
            "geo_units": {"province": "Hà Nội", "wards": ["Bạch Mai"], "districts": ["Quận Hai Bà Trưng"]},
            "wards": ["Bạch Mai"], "web_pages": 1, "max_bai": 20, "che_do": "nhanh", "max_phut": 1,
        }
        eng = engine.Engine(cfg, log=lambda _: None, fetcher=f)
        rows = eng.run()
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(eng.notes.get("muaban.net"), "bị chặn bot")


class TestServerSecurity(unittest.TestCase):
    def test_endpoints_csp_cors_and_fb_disabled(self):
        from fastapi.testclient import TestClient
        import server.main as sm

        with tempfile.TemporaryDirectory() as td:
            app = sm.create_app(data_dir=td)
            c = TestClient(app)
            r = c.get("/api/health")
            self.assertEqual(r.status_code, 200)
            self.assertIn("Content-Security-Policy", r.headers)
            self.assertEqual(r.headers.get("X-Frame-Options"), "SAMEORIGIN")

            rr = c.get("/api/ready")
            self.assertEqual(rr.status_code, 200)
            self.assertFalse(rr.json()["fb_server_enabled"])

            rc = c.get("/api/config")
            self.assertEqual(rc.status_code, 200)
            self.assertFalse(rc.json()["fb_server_enabled"])
            nhatot = next(s for s in rc.json()["sites"] if s["id"] == "nhatot.com")
            self.assertFalse(nhatot["verified"])

            # CORS không mở cho extension lạ
            ro = c.options("/api/config", headers={"Origin": "chrome-extension://evilid", "Access-Control-Request-Method": "GET"})
            self.assertNotEqual(ro.headers.get("access-control-allow-origin"), "chrome-extension://evilid")

            # FB cookies endpoint bị tắt mặc định
            rfb = c.post("/api/fb/cookies", json={"cookies": []})
            self.assertEqual(rfb.status_code, 403)

            # Input quá lớn bị chặn 413
            rbig = c.post("/api/jobs", content="x" * 130_000, headers={"Content-Type": "application/json"})
            self.assertEqual(rbig.status_code, 413)


if __name__ == "__main__":
    unittest.main()
