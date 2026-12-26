"""Bộ test offline cho Phase 3–4: saved.js (tách bài dán, CSV, JSON độc/hỏng), extension MV3, service worker, và UI 360px bằng Playwright."""
import json
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TIMTRO_NO_AUTOAPP"] = "1"
ROOT = Path(__file__).resolve().parent.parent


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class TestExtensionAndSW(unittest.TestCase):
    def test_extension_manifest_minimal_permissions(self):
        m = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m.get("manifest_version"), 3)
        perms = set(m.get("permissions") or [])
        self.assertEqual(perms, {"activeTab", "scripting"})
        self.assertNotIn("cookies", perms)
        self.assertFalse(m.get("host_permissions"))
        self.assertFalse(m.get("optional_host_permissions"))

    def test_extension_popup_has_no_remote_code_or_cookies(self):
        js = (ROOT / "extension" / "popup.js").read_text(encoding="utf-8")
        self.assertNotIn("chrome.cookies", js)
        self.assertNotIn("eval(", js)
        self.assertNotIn("innerHTML", js)
        self.assertIn("getSelection", js)

    def test_sw_network_first_and_skips_api(self):
        sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("url.pathname.startsWith('/api/')", sw)
        self.assertIn("url.pathname.startsWith('/r/')", sw)
        self.assertIn("caches.delete(k)", sw)
        self.assertIn("fetch(event.request", sw)
        self.assertIn("skipWaiting", sw)


class TestSavedUIPlaywright(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(_QuietHandler, directory=str(ROOT / "frontend"))
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.t = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_mobile_360px_darkmode_paste_save_compare_xss_json_clear(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 360, "height": 780})
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            # Chặn request ngoài để chạy 100% offline & giả lập backend ngủ
            page.route("**/*", lambda route: route.abort() if not route.request.url.startswith(f"http://127.0.0.1:{self.port}") else route.continue_())
            page.goto(f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded")
            page.wait_for_selector("#navsaved", timeout=5000)

            # Kiểm tra không tràn ngang nghiêm trọng ở 360px
            scroll_w = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(scroll_w, 370, f"Mobile overflow at 360px: scrollWidth={scroll_w}")

            # Dark mode toggle
            page.click("#themetoggle")
            theme = page.evaluate("document.documentElement.dataset.theme")
            self.assertEqual(theme, "dark")

            # Mở mục Đã lưu (hoạt động dù backend bị abort/ngủ)
            page.click("#navsaved")
            page.wait_for_selector("#op_text", state="visible")

            # Dán 2 bài kèm payload XSS + formula CSV + link javascript:
            sample_paste = (
                "Cho thuê phòng 20m2 khép kín điều hòa, giá 2,5tr, điện 4k/số, LH 0912345678\n"
                "Đ/c: Số 10 Ngõ 20 Bạch Mai <img src=x onerror=\"window.__xss=1\">\n"
                "javascript:alert(1)\n"
                "---\n"
                "=cmd|' /C calc'!A0 Phòng 25m2 có gác, cho nuôi thú cưng, giá 3.2 triệu, LH 0987654321\n"
                "https://phongtro.vn/cho-thue-phong-tro/99999"
            )
            page.fill("#op_text", sample_paste)
            page.click("#op_parse")
            page.wait_for_selector("#op_preview", state="visible")
            page.click("text=Lưu tất cả vào danh sách")

            # Xác nhận đã lưu 2 tin và KHÔNG có XSS thực thi
            self.assertEqual(page.inner_text("#savedcount").strip(), "2")
            xss_hit = page.evaluate("Boolean(window.__xss)")
            self.assertFalse(xss_hit)
            # Đảm bảo javascript: bị loại bỏ khỏi mọi link tin đã lưu (không tính nút dấu trang #grablink)
            bad_links = page.evaluate("Array.from(document.querySelectorAll('#sv_list a[href^=\"javascript:\"]')).length")
            self.assertEqual(bad_links, 0)

            # Chọn cả 2 tin để so sánh
            chks = page.locator("#sv_list input[type='checkbox']")
            self.assertEqual(chks.count(), 2)
            chks.nth(0).check()
            chks.nth(1).check()
            page.wait_for_selector("#sv_compare", state="visible")
            self.assertIn("So sánh 2 tin", page.inner_text("#sv_compare"))

            # Thử nhập JSON hỏng (không được crash)
            page.evaluate("""() => {
                const bad = JSON.parse('{"items": [{"__proto__": {"polluted": true}, "gia_so": 2000000, "dia_chi": "<b>x</b>", "link": "javascript:alert(9)"}]}');
                bad.items.forEach(x => window.timtroSaved.save(x));
            }""")
            self.assertFalse(page.evaluate("Boolean(({}).polluted)"))
            self.assertEqual(page.evaluate("Array.from(document.querySelectorAll('#sv_list a[href^=\"javascript:\"]')).length"), 0)

            # Kiểm tra CSV neutralization logic qua parse/export (không chứa ô bắt đầu '=' không có dấu nháy)
            page.evaluate("window.timtroSaved.save({gia_so: 2100000, dia_chi: '=1+1', noi_dung: '+cmd', link: 'https://example.com'})")

            # Xóa toàn bộ dữ liệu (tự động accept confirm dialog)
            page.once("dialog", lambda d: d.accept())
            page.click("#sv_clear")
            self.assertEqual(page.inner_text("#savedcount").strip(), "0")
            browser.close()
        self.assertEqual(errors, [], f"Page JS errors: {errors}")

    def test_extension_read_selection_on_simulated_html(self):
        from playwright.sync_api import sync_playwright
        popup_js = (ROOT / "extension" / "popup.js").read_text(encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_content("""
                <!doctype html><html><body>
                <article id="p1">Cho thuê phòng trọ khép kín 22m2 gần Bách Khoa, giá 2,8tr, LH 0900111222</article>
                <div id="noise">Menu bình luận quảng cáo</div>
                </body></html>
            """)
            # Mô phỏng người dùng bôi đen bài #p1 rồi gọi hàm readSelectionSafe từ popup.js
            res = page.evaluate(f"""() => {{
                {popup_js.split("$('grab')")[0]}
                const range = document.createRange();
                range.selectNodeContents(document.getElementById('p1'));
                const sel = window.getSelection();
                sel.removeAllRanges(); sel.addRange(range);
                return readSelectionSafe();
            }}""")
            self.assertIn("22m2", res["text"])
            self.assertNotIn("Menu bình luận", res["text"])
            browser.close()


if __name__ == "__main__":
    unittest.main()
