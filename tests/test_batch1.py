"""Test tái hiện lỗi ĐỢT 1 (chạy trước khi sửa để xác nhận lỗi)."""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TIMTRO_NO_AUTOAPP"] = "1"
ROOT = Path(__file__).resolve().parent.parent


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def _contrast(fg_rgb, bg_rgb):
    def _lum(c):
        x = c / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    l1 = 0.2126 * _lum(fg_rgb[0]) + 0.7152 * _lum(fg_rgb[1]) + 0.0722 * _lum(fg_rgb[2])
    l2 = 0.2126 * _lum(bg_rgb[0]) + 0.7152 * _lum(bg_rgb[1]) + 0.0722 * _lum(bg_rgb[2])
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


class TestBatch1UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(ROOT / "frontend")))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_item1_dark_mode_nav_contrast(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            for theme in ("light", "dark"):
                pg = b.new_page(viewport={"width": 360, "height": 780})
                pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
                pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
                pg.wait_for_selector("#themetoggle")
                if theme == "dark":
                    pg.click("#themetoggle")
                cols = pg.evaluate("""() => {
                    const parse = s => (s.match(/\\d+/g) || [0,0,0]).slice(0,3).map(Number);
                    const nav = getComputedStyle(document.querySelector('.nav'));
                    const logo = getComputedStyle(document.querySelector('.logo'));
                    const btn = getComputedStyle(document.querySelector('.navbtn'));
                    return { navBg: parse(nav.backgroundColor), logoFg: parse(logo.color), btnFg: parse(btn.color) };
                }""")
                cr = _contrast(cols["logoFg"], cols["navBg"])
                self.assertGreaterEqual(cr, 4.5, f"{theme} mode .nav/.logo contrast too low: {cr:.2f} cols={cols}")
                cr_btn = _contrast(cols["btnFg"], cols["navBg"])
                self.assertGreaterEqual(cr_btn, 4.5, f"{theme} mode .nav/.navbtn contrast too low: {cr_btn:.2f} cols={cols}")
                pg.close()
            b.close()

    def test_item3_cls_under_0_1_and_dock_not_clipped_with_wake(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 360, "height": 780})
            pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
            pg.add_init_script("""
                window.__cls = 0;
                try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; }).observe({type:'layout-shift', buffered:true}); } catch(e){}
            """)
            pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            pg.wait_for_selector("#navsaved")
            pg.wait_for_timeout(450)
            cls_360 = pg.evaluate("window.__cls || 0")
            self.assertLess(cls_360, 0.1, f"CLS at 360px too high: {cls_360:.4f}")
            pg.close()

            pg2 = b.new_page(viewport={"width": 1440, "height": 900})
            pg2.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
            pg2.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            pg2.wait_for_selector("#start")
            pg2.evaluate("document.getElementById('wake').hidden = false;")
            pg2.wait_for_timeout(150)
            box = pg2.locator("#start").bounding_box()
            self.assertIsNotNone(box)
            self.assertLessEqual(box["y"] + box["height"], 900, f"#start button clipped at 1440x900: bottom={box['y']+box['height']:.1f}")
            pg2.close()
            b.close()

    def test_item4_pastetext_label_and_delete_me_button(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 360, "height": 780})
            called = []
            pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
            pg.route("**/api/me", lambda r: (called.append(r.request.method), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')) if r.request.method == "DELETE" else r.fulfill(status=200, content_type="application/json", body='{}'))
            pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            pg.wait_for_selector("#pastetext", state="attached")
            has_lbl = pg.evaluate("""() => {
                const el = document.getElementById('pastetext');
                return Boolean(el.getAttribute('aria-label') || document.querySelector('label[for="pastetext"]'));
            }""")
            self.assertTrue(has_lbl, "#pastetext is missing label / aria-label")
            pg.click("#navstatus")
            pg.wait_for_selector("#st_delme", state="visible")
            pg.once("dialog", lambda d: d.accept())
            pg.click("#st_delme")
            pg.wait_for_timeout(200)
            self.assertIn("DELETE", called, "Expected DELETE /api/me to be called after confirmation")
            pg.close()
            b.close()

    def test_item5_docs_and_fbmodal_have_no_old_cookie_instructions(self):
        guide = (ROOT / "frontend" / "huong-dan.html").read_text(encoding="utf-8")
        index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        modal_part = index_html[index_html.index('id="fbmodal"'):index_html.index('id="view-saved"')]
        for name, txt in (("huong-dan.html", guide), ("fbmodal", modal_part)):
            for forbidden in ("Cookie-Editor", "Gửi phiên Facebook", "Dán cookie JSON", "c_user", "Export → JSON", "tài khoản Facebook phụ"):
                self.assertNotIn(forbidden, txt, f"{name} still contains old cookie instruction: {forbidden}")
            self.assertIn("activeTab", txt, f"{name} should describe v2 minimal permission activeTab")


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


class TestBatch1PhongtroAndCache(unittest.TestCase):
    def test_item2_negative_cache_404_only_not_403_429_5xx(self):
        now = [1000.0]
        cache = nguon_web.TTLCache(max_items=20, ttl=1200, clock=lambda: now[0])
        neg_cache = nguon_web.TTLCache(max_items=20, ttl=1800, clock=lambda: now[0])
        seq = {"/404": 404, "/500": 500}

        def handler(url):
            if url.endswith("/404"):
                return _FakeResp(404, "")
            return _FakeResp(500, "")

        client = _FakeClient(handler)
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=cache, neg_cache=neg_cache,
                              validate_dns=False, max_retries=0)
        r1 = f.get("https://phongtro.vn/404")
        self.assertEqual(r1.status, 404)
        r2 = f.get("https://phongtro.vn/404")
        self.assertEqual(r2.status, 404)
        self.assertTrue(r2.cached)
        self.assertEqual(client.calls.count("https://phongtro.vn/404"), 1)  # 404 được negative-cache
        # Sau 30 phút (1801s) phải hết hạn
        now[0] += 1801.0
        f.get("https://phongtro.vn/404")
        self.assertEqual(client.calls.count("https://phongtro.vn/404"), 2)
        # 500 KHÔNG được negative-cache
        f.get("https://phongtro.vn/500")
        f.get("https://phongtro.vn/500")
        self.assertEqual(client.calls.count("https://phongtro.vn/500"), 2)

    def test_item2_phongtro_uses_single_verified_tp_slug_and_max_1_404(self):
        urls = nguon_web._phongtro({"province": "Thành phố Hồ Chí Minh", "full": "Phường 14", "name": "14"}, 1)
        self.assertEqual(urls, ["https://phongtro.vn/cho-thue-phong-tro-phuong-14-tp-ho-chi-minh"])
        purls = nguon_web._p_phongtro("Đà Nẵng", 1)
        self.assertEqual(purls, ["https://phongtro.vn/cho-thue-phong-tro-tp-da-nang"])

        # Giả lập mọi ward URL đều 404, chỉ province URL trả 200 -> tối đa 1 request 404!
        sample_ok = (
            '<html><body><div class="card"><a href="https://phongtro.vn/cho-thue-phong-tro/11111">Phòng trọ</a>'
            '<p>2.5 triệu/tháng 20m2 Phường 14, TP.HCM Hôm nay</p></div></body></html>'
        )
        n404 = [0]

        def handler(url):
            if "phuong-" in url:
                n404[0] += 1
                return _FakeResp(404, "")
            return _FakeResp(200, sample_ok)

        client = _FakeClient(handler)
        f = nguon_web.Fetcher(min_interval=0, respect_robots=False, client=client, sleep=lambda _: None,
                              cb=nguon_web.CircuitBreaker(), cache=nguon_web.TTLCache(),
                              neg_cache=nguon_web.TTLCache(), validate_dns=False)
        gu = {"province": "Thành phố Hồ Chí Minh", "wards": ["14", "15"], "districts": ["Quận 10"]}
        cfg = {"areas": [{"label": "Bách Khoa", "names": ["14"], "aliases": [], "queries": []}],
               "keywords": [], "pmin": 1_000_000, "pmax": 4_000_000, "_count": lambda: 0}
        list(nguon_web.crawl_web_gen(f, "phongtro.vn", gu, cfg, set(), lambda *a: None, lambda *a: None, lambda: False, max_pages=1))
        self.assertLessEqual(n404[0], 1, f"Expected <=1 404 request, got {n404[0]}: {client.calls}")


if __name__ == "__main__":
    unittest.main()
