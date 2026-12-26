"""Quản lý lượt quét chạy nền (mỗi lượt 1 luồng), trạng thái cho giao diện, xuất báo cáo, dọn dẹp."""
import contextlib
import json
import os
import re
import secrets
import shutil
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import diadiem
import fblink
import phantich
import vnplace
import engine
import geo_provider
import netsec
import nguon_web
import nhatro_scraper as core

from . import config

_fb_sem = threading.BoundedSemaphore(config.MAX_FB_BROWSERS)
REPORT_FILES = ("baocao.html", "baocao.pdf", "ketqua.csv", "bi_loai.csv", "baocao.zip")
DEBUG_RX = re.compile(r"^fb_debug_\d+\.jpg$")
STEALTH = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || {runtime: {}};
Object.defineProperty(navigator, 'languages', {get: () => ['vi-VN', 'vi', 'en-US', 'en']});
"""
BROWSER_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled", "--lang=vi-VN",
                "--disable-gpu", "--disable-extensions", "--mute-audio"]
FB_HOME = os.environ.get("TIMTRO_FB_HOME", "https://www.facebook.com/")
FB_NAV_MS = int(os.environ.get("TIMTRO_FB_NAV_MS", "60000"))          # chờ Facebook phản hồi tối đa (máy chủ yếu/IP trung tâm dữ liệu thường chậm)


def _block_heavy(route):
    """Không tải media/font khi mở Facebook: nhanh hơn nhiều trên máy chủ yếu, không ảnh hưởng chữ/bài viết."""
    try:
        if route.request.resource_type in ("media", "font"):
            route.abort()
        else:
            route.continue_()
    except Exception:
        pass


def net_probe(url, timeout=10):
    """Máy chủ có tới được Facebook không (không dùng trình duyệt)? -> (mô tả ngắn, ok)"""
    import httpx
    t0 = time.time()
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        return f"HTTP {r.status_code} sau {time.time() - t0:.1f}s", True
    except Exception as e:  # noqa
        return f"{type(e).__name__} sau {time.time() - t0:.1f}s", False


def open_fb_home(page, url=None, nav_ms=None):
    """Mở Facebook kiên nhẫn: chờ phản hồi đầu (commit) rồi cho DOM thêm thời gian, không coi 'chưa load xong' là lỗi. -> (ok, lỗi, giây)"""
    url, nav_ms = url or FB_HOME, nav_ms or FB_NAV_MS
    t0 = time.time()
    try:
        page.goto(url, wait_until="commit", timeout=nav_ms)
    except Exception as e:  # noqa
        return False, f"{type(e).__name__}", time.time() - t0
    try:
        page.wait_for_load_state("domcontentloaded", timeout=max(10000, nav_ms // 2))
    except Exception:
        pass            # trang đã bắt đầu trả về; đọc trạng thái với những gì đã có
    return True, "", time.time() - t0


def make_ctx_factory(cookies, ua=""):
    """Trình duyệt ẩn (headless) mang cookie Facebook của PHIÊN này. Chỉ chạy tối đa MAX_FB_BROWSERS cái cùng lúc."""
    @contextlib.contextmanager
    def factory():
        from playwright.sync_api import sync_playwright
        if not _fb_sem.acquire(timeout=600):
            raise engine.FBNotConnected("Máy chủ đang bận quét cho người khác, hãy thử lại sau ít phút.")
        try:
            with sync_playwright() as p:
                try:      # "new headless" = Chromium đầy đủ, ít dấu hiệu "headless" hơn (Facebook nhạy với việc này)
                    browser = p.chromium.launch(channel="chromium", headless=True, args=BROWSER_ARGS)
                except Exception:
                    browser = p.chromium.launch(headless=True, args=BROWSER_ARGS)
                try:
                    ctx = browser.new_context(user_agent=ua or None, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh",
                                              viewport={"width": 1366, "height": 900},
                                              extra_http_headers={"Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.6,en;q=0.5"})
                    ctx.add_init_script(STEALTH)
                    ctx.set_default_navigation_timeout(FB_NAV_MS)
                    ctx.route("**/*", _block_heavy)
                    ctx.add_cookies(cookies)
                    yield ctx
                finally:
                    browser.close()
        finally:
            _fb_sem.release()
    return factory


def compact(r):
    link, kind = fblink.resolve(r)
    others = [{"nguon": o.get("nguon") or "", "link": netsec.safe_href(o.get("link", ""))}
              for o in (r.get("links_khac") or []) if netsec.safe_href(o.get("link", ""))]
    return {"nguon": r.get("nguon", "Facebook"), "gia": r.get("gia", ""), "gia_so": r.get("gia_so", 0),
            "loai_phong": r.get("loai_phong", "Phòng trọ"), "noi": r.get("noi") or r.get("gan") or r.get("khu_vuc", ""),
            "khu_vuc": r.get("khu_vuc", ""), "dia_chi": r.get("dia_chi", ""), "sdt": r.get("sdt", ""),
            "link": netsec.safe_href(link), "link_kind": kind, "links_khac": others[:5],
            "so_nguon": r.get("so_nguon", 1), "diem": r.get("diem"), "giai_thich_diem": r.get("giai_thich_diem"),
            "km": r.get("km"), "lat": r.get("lat"), "lon": r.get("lon"), "tuoi": r.get("tuoi", ""),
            "age_days": r.get("age_days"), "nhom": r.get("nhom", ""), "m2": r.get("m2"),
            "gia_m2": r.get("gia_m2"), "so_sanh_trung_vi": r.get("so_sanh_trung_vi"),
            "chi_phi_uoc_tinh": r.get("chi_phi_uoc_tinh"),
            "dien": r.get("dien", ""), "nuoc": r.get("nuoc", ""), "net": r.get("net", ""),
            "dich_vu": r.get("dich_vu", ""), "coc": r.get("coc", ""),
            "tien_ich": (r.get("tien_ich") or [])[:8], "tien_ich_tt": r.get("tien_ich_tt") or {},
            "canh_bao": (r.get("canh_bao") or [])[:4], "tieu_de": (r.get("tieu_de") or "")[:160],
            "noi_dung": (r.get("noi_dung") or "")[:360]}


class Job:
    def __init__(self, jid, sid, payload):
        self.id, self.sid, self.payload = jid, sid, payload
        self.status, self.created, self.started, self.finished = "queued", time.time(), None, None
        self.progress = {"unique": 0, "target": 0, "stop_at": 0, "per_source": {}, "phase": "Đang chờ tới lượt...", "elapsed": 0}
        self.logs, self.results = deque(maxlen=200), []
        self.stop_event = threading.Event()
        self.summary, self.error, self.token, self.run_dir = None, None, None, None
        self.geo = None
        self.lock = threading.Lock()

    def log(self, msg):
        clean = netsec.redact_log(str(msg)[:220])
        with self.lock:
            self.logs.append({"t": int(time.time() - self.created), "m": clean})

    def on_result(self, row):
        with self.lock:
            if len(self.results) < 1500:
                self.results.append(compact(row))

    def on_progress(self, p):
        self.progress = p

    def state(self, since=0):
        with self.lock:
            fin = self.status in ("done", "error", "stopped")
            return {"id": self.id, "status": self.status, "elapsed": int((self.finished or time.time()) - (self.started or self.created)),
                    "progress": self.progress, "log": list(self.logs)[-25:], "results": self.results[since:since + 200],
                    "next": min(len(self.results), since + 200), "total_results": len(self.results),
                    "summary": self.summary, "error": self.error, "geo": self.geo,
                    "report": ({"base": f"/r/{self.token}", "files": [f for f in REPORT_FILES if self._has(f)] + self._debug()}
                                if fin and self.token else None)}

    def _debug(self):
        return sorted(p.name for p in self.run_dir.glob("fb_debug_*.jpg")) if self.run_dir and self.run_dir.exists() else []

    def _has(self, f):
        if f == "baocao.zip":
            return self.run_dir is not None and self.run_dir.with_suffix(".zip").exists()
        return self.run_dir is not None and (self.run_dir / f).exists()


class JobManager:
    def __init__(self, data_dir, sessions, ctx_builder=None, fetcher_factory=None, geo_resolver=None):
        self.root = Path(data_dir) / "reports"
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions = sessions
        self.ctx_builder = ctx_builder or make_ctx_factory
        self.fetcher_factory = fetcher_factory or nguon_web.Fetcher
        self.geo_resolver = geo_resolver or self._default_geo
        self.pool = ThreadPoolExecutor(max_workers=config.MAX_JOBS, thread_name_prefix="job")
        self.jobs, self.tokens, self.recent = {}, {}, {}
        self._lock = threading.Lock()
        self._geo_cache = {}
        self._reload_tokens()

    # ---- khu vực
    @staticmethod
    def _default_geo(lat, lon, radius, name, admin=None, hint=None):
        rev = geo_provider.reverse(lat, lon) or {}
        if hint and not rev.get("province"):            # dịch vụ bản đồ không tra được: dùng tỉnh/thành mà giao diện đã biết (từ kết quả tìm kiếm/trường chọn nhanh)
            rev = dict(rev, province=hint)
        return diadiem.resolve_area(lat, lon, radius, name, rev=rev, admin=admin)

    def resolve(self, lat, lon, radius, name, admin=None, hint=None):
        key = (round(lat, 4), round(lon, 4), round(radius, 1), name, json.dumps(admin, sort_keys=True, ensure_ascii=False) if admin else "", hint or "")
        hit = self._geo_cache.get(key)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        info = self.geo_resolver(lat, lon, radius, name, admin, hint) if self.geo_resolver == self._default_geo else self.geo_resolver(lat, lon, radius, name, admin)
        self._geo_cache[key] = (time.time(), info)
        if len(self._geo_cache) > 200:
            self._geo_cache.pop(next(iter(self._geo_cache)))
        return info

    # ---- tạo / dừng
    def create(self, sid, payload):
        cfg_check(payload)
        with self._lock:
            now = time.time()
            dq = self.recent.setdefault(sid, deque())
            while dq and now - dq[0] > 3600:
                dq.popleft()
            if len(dq) >= config.MAX_JOBS_PER_HOUR:
                raise ValueError(f"Bạn đã chạy {config.MAX_JOBS_PER_HOUR} lượt trong 1 giờ qua. Hãy thử lại sau.")
            if any(j.sid == sid and j.status in ("queued", "running") for j in self.jobs.values()):
                raise ValueError("Bạn đang có một lượt quét đang chạy. Hãy đợi xong hoặc bấm Dừng.")
            active_total = sum(1 for j in self.jobs.values() if j.status in ("queued", "running"))
            if active_total >= config.MAX_JOBS + config.MAX_QUEUE:
                raise ValueError("Hàng đợi máy chủ đang đầy. Hãy thử lại sau ít phút.")
            dq.append(now)
            jid = secrets.token_urlsafe(16)
            job = Job(jid, sid, payload)
            job.run_dir = self.root / jid
            self.jobs[jid] = job
        self.pool.submit(self._run, job)
        return job

    def stats(self):
        with self._lock:
            running = sum(1 for j in self.jobs.values() if j.status == "running")
            queued = sum(1 for j in self.jobs.values() if j.status == "queued")
            return {"running": running, "queued": queued, "max_jobs": config.MAX_JOBS,
                    "max_queue": config.MAX_QUEUE, "cache_items": len(nguon_web.GLOBAL_HTTP_CACHE),
                    "sources_cb": nguon_web.GLOBAL_CB.snapshot()}

    def get(self, jid):
        return self.jobs.get(jid)

    def for_sid(self, sid):
        return [j for j in self.jobs.values() if j.sid == sid]

    def stop(self, job):
        job.stop_event.set()

    # ---- chạy
    def _build(self, job):
        p = job.payload
        pl = p["place"]
        lat, lon, radius = float(pl["lat"]), float(pl["lon"]), float(pl.get("radius") or 2)
        name = (pl.get("name") or "khu vực đã chọn").strip()[:80]
        job.log("Đang xác định khu vực quanh vị trí bạn chọn...")
        info = self.resolve(lat, lon, radius, name, p.get("admin") or None)
        keep = set(pl.get("units") or [])
        wards = [w for w in info["wards"] if not keep or w["name"] in keep]
        area = dict(info["area"])
        tag = vnplace.city_tag(info["province"])          # gắn tên thành phố vào câu tìm kiếm để khỏi lẫn "Bách khoa" Hà Nội/Đà Nẵng/TP.HCM
        if tag:
            for k in ("queries", "group_queries", "search_terms"):
                area[k] = [q if vnplace.mentioned(q) else f"{q} {tag}" for q in area.get(k, [])]
        gu = dict(info["geo_units"])
        gu["wards"] = [w["name"] for w in wards]
        job.geo = {"province": info["province"], "wards": [w["name"] for w in wards], "districts": info["districts"],
                   "streets": len(info["names"]), "warnings": info.get("warnings", []), "source": info.get("source", "")}
        fb = p.get("facebook") or {}
        use_fb = bool(fb.get("on")) and config.ENABLE_FB_SERVER
        sites = [s for s in (p.get("web_sites") or []) if s in nguon_web.SITES]
        kws = [k.strip().lower() for k in str(p.get("keywords") or "").split(",") if k.strip()][:6]
        price = p.get("price") or {}
        pmin, pmax = int(float(price.get("min", 1)) * 1_000_000), int(float(price.get("max", 4)) * 1_000_000)
        cfg = {"areas": [area], "pmin": pmin, "pmax": pmax, "keywords": kws, "with_comments": bool(p.get("with_comments", True)),
               "save_images": bool(p.get("save_images", False)) and config.SAVE_IMAGES_WEB, "scrolls": 30, "use_web": bool(sites), "web_sites": sites,
               "geo_units": gu, "wards": gu["wards"], "web_pages": 4, "max_age_days": int(p.get("max_age_days") or 0),
               "use_search": use_fb and fb.get("search", True), "use_groups": use_fb and fb.get("groups", True),
               "use_joined": use_fb and fb.get("joined", True), "max_groups": 10, "city": info["province"],
               "area_strict": False, "province_key": vnplace.canon(info["province"]),
               "deep_posts": {"nhanh": 12, "can_bang": 30, "ky": 60}.get(p.get("che_do"), 30), "coords": area.get("coords", {}), "radius": radius, "center": [lat, lon], "province_name": info["province"],
               "prefs": {k: v for k, v in (p.get("prefs") or {}).items() if v in ("bat_buoc", "uu_tien")},
               "bao_gom_nguoi_tim": bool(p.get("bao_gom_nguoi_tim")), "max_bai": int(p["max_bai"]),
               "paste_text": str(p.get("paste_text") or "")[:60000],
               "loai_hinh": [x for x in (p.get("loai_hinh") or []) if x in phantich.LOAI_TUY_CHON] or phantich.LOAI_MAC_DINH,
               "che_do": p.get("che_do") if p.get("che_do") in ("nhanh", "can_bang", "ky") else "can_bang",
               "max_phut": min(float(p.get("max_phut") or 20), config.MAX_MINUTES_LIMIT)}
        src = sites + (["Facebook"] if use_fb else []) + (["Dán tay"] if cfg["paste_text"].strip() else [])
        meta = {"areas": [area["label"]] + ([f"{info['province']}: " + ", ".join(gu["wards"][:8])] if gu["wards"] else []),
                "pmin": pmin, "pmax": pmax, "keywords": kws, "sources": ", ".join(src), "coords": cfg["coords"],
                "radius": radius, "center": [lat, lon], "center_name": name, "max_bai": cfg["max_bai"], "prefs": cfg["prefs"],
                "tiles": geo_provider.tiles()}
        return cfg, meta

    def _run(self, job):
        job.status, job.started = "running", time.time()
        try:
            cfg, meta = self._build(job)
            ctx_factory = None
            if cfg["use_search"] or cfg["use_groups"] or cfg["use_joined"]:
                fb = self.sessions.load_fb(job.sid)
                if fb:
                    ctx_factory = self.ctx_builder(fb[0], fb[1])
            eng = engine.Engine(cfg, log=job.log, on_result=job.on_result, on_progress=job.on_progress,
                                should_stop=job.stop_event.is_set, run_dir=job.run_dir, ctx_factory=ctx_factory,
                                fetcher=self.fetcher_factory())
            rows = eng.run()
            n_nolink = sum(1 for r in rows if (r.get("nguon") or "Facebook") == "Facebook" and not fblink.resolve(r)[0])
            if n_nolink:
                eng.notes["Facebook (link)"] = (f"{n_nolink} tin Facebook chưa lấy được link chính xác tới bài/bình luận "
                                                "dù đã thử rê chuột vào mốc thời gian, bấm ảnh và mở bài. Báo cáo ghi rõ 'Chưa lấy được link' thay vì dùng link sai.")
            job.summary = eng.summary()
            job.progress = dict(job.progress, phase="Đang tạo báo cáo...")
            meta["ghi_chu"] = f"Đã quét: {job.summary['reason_text']}. {job.summary['stats_text']}".strip()
            core.export(rows, job.run_dir, meta, make_zip=True)
            job.token = secrets.token_urlsafe(18)
            (job.run_dir / "job.json").write_text(json.dumps({"token": job.token, "created": job.created,
                                                              "summary": job.summary}, ensure_ascii=False), encoding="utf-8")
            with self._lock:
                self.tokens[job.token] = job.run_dir
            job.status = "stopped" if job.summary["reason"] == "nguoi_dung" else "done"
        except Exception as e:  # noqa
            job.status, job.error = "error", netsec.redact_log(f"{type(e).__name__}: {e}"[:240])
        finally:
            job.finished = time.time()

    # ---- Facebook: kiểm tra phiên
    def check_facebook(self, sid):
        """Mở thử trang tìm kiếm bài viết bằng phiên đã lưu và cho biết Facebook thực sự hiển thị gì (kèm ảnh chụp màn hình)."""
        import base64
        fb = self.sessions.load_fb(sid)
        if not fb:
            return {"ok": False, "code": "none", "message": "Chưa kết nối Facebook."}
        ctx_factory = self.ctx_builder(fb[0], fb[1])
        shot, st, code, msg = None, {}, "empty", ""
        try:
            with ctx_factory() as ctx:
                page = ctx.new_page()
                opened, err, secs = open_fb_home(page)
                if not opened:
                    net, net_ok = net_probe(FB_HOME)
                    why = ("Máy chủ tới được Facebook (" + net + ") nhưng trình duyệt trên máy chủ mở quá chậm — thường do máy chủ yếu (gói Free 512 MB) "
                           "hoặc Facebook làm chậm IP trung tâm dữ liệu. Phiên của bạn chưa bị đánh giá là lỗi."
                           if net_ok else "Máy chủ không tới được Facebook (" + net + ") — mạng của máy chủ đang chặn hoặc quá chậm.")
                    return {"ok": False, "code": "timeout", "message": f"Facebook không phản hồi trong {int(secs)} giây. {why}",
                            "detail": "Gợi ý: dùng gói máy chủ mạnh hơn (≥2 GB RAM) hoặc chạy tool ngay trên máy bạn; hoặc bỏ qua Facebook, vẫn quét được các web tin đăng và ô dán bài."}
                time.sleep(2.5)
                if core.is_login_page(page) or "checkpoint" in page.url:
                    st = core.fb_state(page)
                    code = core.classify_fb(st)
                    msg = core.FB_MSG.get(code, "")
                else:
                    code, msg, st = core.fb_probe(page, timeout=18)
                try:
                    shot = "data:image/jpeg;base64," + base64.b64encode(page.screenshot(type="jpeg", quality=45)).decode()
                except Exception:
                    shot = None
                page.close()
        except engine.FBNotConnected as e:
            return {"ok": False, "code": "busy", "message": str(e)}
        except Exception as e:  # noqa
            return {"ok": False, "code": "error", "message": f"Không kiểm tra được ({type(e).__name__}: {str(e)[:100]})."}
        self.sessions.set_fb_status(sid, code in ("ok", "empty"))
        detail = f"bài thấy: {st.get('articles', 0)}/{st.get('messages', 0)} · tiêu đề: {str(st.get('title', ''))[:50]}"
        return {"ok": code == "ok", "code": code, "message": msg, "detail": detail, "screenshot": shot}

    # ---- báo cáo công khai + dọn dẹp
    def _reload_tokens(self):
        for d in self.root.iterdir():
            try:
                tok = json.loads((d / "job.json").read_text(encoding="utf-8"))["token"]
                self.tokens[tok] = d
            except Exception:
                pass

    def report_path(self, token, name):
        d = self.tokens.get(token)
        if not d or not (name in REPORT_FILES or DEBUG_RX.match(name)):
            return None
        p = d.with_suffix(".zip") if name == "baocao.zip" else d / name
        return p if p.exists() else None

    def cleanup(self):
        cutoff = time.time() - config.REPORT_TTL_DAYS * 86400
        n = 0
        for d in list(self.root.iterdir()):
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
                d.with_suffix(".zip").unlink(missing_ok=True)
                self.tokens = {k: v for k, v in self.tokens.items() if v != d}
                n += 1
        for jid in [j for j, job in self.jobs.items() if job.finished and job.finished < cutoff]:
            self.jobs.pop(jid, None)
        return n


def cfg_check(p):
    """Kiểm tra dữ liệu người dùng gửi lên (thông báo lỗi bằng tiếng Việt)."""
    pl = p.get("place") or {}
    try:
        lat, lon = float(pl["lat"]), float(pl["lon"])
    except Exception:
        raise ValueError("Hãy chọn một vị trí trên bản đồ (tìm tên trường rồi chọn kết quả) trước khi quét.")
    if not (7.5 <= lat <= 24 and 102 <= lon <= 110):
        raise ValueError("Vị trí nằm ngoài Việt Nam.")
    try:
        rad = float(pl.get("radius") or 2)
    except Exception:
        raise ValueError("Bán kính không hợp lệ.")
    if not 0.3 <= rad <= 10:
        raise ValueError("Bán kính phải từ 0,3 đến 10 km.")
    price = p.get("price") or {}
    try:
        a, b = float(price.get("min", 1)), float(price.get("max", 4))
    except Exception:
        raise ValueError("Giá không hợp lệ.")
    if not (0 <= a < b <= 100):
        raise ValueError("Khoảng giá không hợp lệ (giá thấp nhất phải nhỏ hơn giá cao nhất, đơn vị triệu đồng).")
    try:
        n = int(p.get("max_bai"))
    except Exception:
        raise ValueError("Hãy nhập số tin tối đa trong báo cáo.")
    if not 5 <= n <= config.MAX_BAI_LIMIT:
        raise ValueError(f"Số tin tối đa phải từ 5 đến {config.MAX_BAI_LIMIT}.")
    fb = (p.get("facebook") or {}).get("on") and config.ENABLE_FB_SERVER
    sites = [s for s in (p.get("web_sites") or []) if s in nguon_web.SITES]
    if not fb and not sites and not str(p.get("paste_text") or "").strip():
        raise ValueError("Hãy bật ít nhất một nguồn: một web tin đăng hoặc dán nội dung bài bạn tự thấy.")
