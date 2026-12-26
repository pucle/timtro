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


if __name__ == "__main__":
    unittest.main()
