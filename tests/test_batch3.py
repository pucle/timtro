"""Test tái hiện lỗi ĐỢT 3 (báo nguồn bị chặn + gợi ý dán bài; phân trang 30 tin & debounce 150ms ở Đã lưu)."""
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


class TestBatch3UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(ROOT / "frontend")))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_item12_blocked_sources_banner_and_paste_suggestion(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 360, "height": 780})
            pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
            pg.route("**/api/health", lambda r: r.fulfill(status=200, content_type="application/json", body='{"ok":true}'))
            pg.route("**/api/ready", lambda r: r.fulfill(status=200, content_type="application/json",
                     body='{"ok":true,"running":0,"queued":0,"max_jobs":1,"max_queue":8,"cache_items":2,"sources_cb":{"phongtro.vn":{"open":true,"retry_in":400,"reason":"bị chặn (HTTP 403)"}}}'))
            pg.route("**/api/config", lambda r: r.fulfill(status=200, content_type="application/json",
                     body='{"need_code":false,"fb_server_enabled":false,"save_images_web":false,"map":{"tile_url":"https://tile.openstreetmap.org/{z}/{x}/{y}.png","attribution":"© OSM","provider":"nominatim"},"tiles":[],"sites":[{"id":"phongtro.vn","verified":true,"note":"web"}],"limits":{"max_bai":100,"max_minutes":20}}'))
            pg.route("**/api/me", lambda r: r.fulfill(status=200, content_type="application/json", body='{"code":"TEST1234","fb":null,"active_job":null,"recent":[]}'))
            pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            pg.wait_for_selector("#blockedwarn", state="visible", timeout=5000)
            txt = pg.inner_text("#blockedwarn")
            self.assertIn("phongtro.vn", txt)
            self.assertIn("Đã lưu", txt)
            pg.close()
            b.close()

    def test_item13_saved_pagination_30_and_debounce_filter(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith(f"http://127.0.0.1:{self.port}") else r.continue_())
            pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            pg.evaluate("""() => {
                const arr = [];
                for (let i = 0; i < 75; i++) {
                    arr.push({id:'s'+i, nguon:'muaban.net', gia_so:2000000+(i%10)*100000, m2:20, dia_chi:'Số '+i+' Bạch Mai',
                        sdt:'09xx****'+String(i).padStart(3,'0'), noi_dung:'Phòng '+i, tien_ich_tt:{}, canh_bao:[], trang_thai:'chua_goi', saved_at:Date.now()-i});
                }
                localStorage.setItem('timtro.saved.v2', JSON.stringify(arr));
            }""")
            pg.reload(wait_until="domcontentloaded")
            pg.click("#navsaved")
            pg.wait_for_selector("#sv_list .sv-card")
            # Chỉ render 30 tin đầu thay vì cả 75!
            self.assertEqual(pg.locator("#sv_list .sv-card").count(), 30)
            pg.wait_for_selector("#sv_more", state="visible")
            pg.click("#sv_more")
            self.assertEqual(pg.locator("#sv_list .sv-card").count(), 60)
            # Lọc áp dụng trên TOÀN BỘ 75 tin (có debounce 150ms)
            pg.fill("#sv_q", "Số 74")
            pg.wait_for_timeout(250)
            self.assertEqual(pg.locator("#sv_list .sv-card").count(), 1)
            pg.close()
            b.close()


if __name__ == "__main__":
    unittest.main()
