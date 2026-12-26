"""
Bộ máy quét dùng chung cho ứng dụng máy tính và web.

- Điều phối nhiều NGUỒN (từng web tin đăng + Facebook) chạy XEN KẼ: mỗi lượt mỗi nguồn làm 1 bước (1 trang web / 1 bước cuộn).
- Gộp trùng NGAY KHI TÌM THẤY: số tin được đếm là số tin DUY NHẤT trong báo cáo, không phải số lượt trúng.
- Dừng khi: đủ số tin báo cáo (max_bai) | hết nguồn | hết thời gian | người dùng bấm dừng.
- Mỗi nguồn có hạn mức ~40% mục tiêu (khi còn nguồn khác) để kết quả đa dạng, không bị một nguồn lấn át.
"""
import contextlib
import math
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import netsec
import nguon_web
import nhatro_scraper as core
import phantich


class FBNotConnected(Exception):
    """Chưa có phiên Facebook / phiên hết hạn / Facebook yêu cầu xác minh."""


REASONS = {"du": "đã đủ số tin yêu cầu", "het_nguon": "đã quét hết các nguồn", "het_gio": "hết thời gian tối đa",
           "nguoi_dung": "bạn đã dừng"}


class Engine:
    def __init__(self, cfg, log=print, on_result=None, on_progress=None, should_stop=lambda: False, run_dir=None,
                 ctx_factory=None, fetcher=None, login_wait=0):
        self.cfg = dict(cfg)
        self.cfg.setdefault("keywords", [])
        self.cfg.setdefault("scrolls", 40)
        self.cfg.setdefault("web_pages", 4)
        self._log, self.on_result, self.on_progress = log, on_result, on_progress
        self.should_stop, self.run_dir = should_stop, run_dir
        self.ctx_factory, self.fetcher, self.login_wait = ctx_factory, fetcher, login_wait
        self.target = int(self.cfg.get("max_bai") or 0)
        mult = {"nhanh": 1.0, "can_bang": 2.0, "ky": 3.0}.get(self.cfg.get("che_do"), 1.5 if self.cfg.get("quet_du") else 1.0)
        self.pool_mult = mult
        self.stop_at = min(math.ceil(self.target * mult), 900) if self.target else 0
        mins = float(self.cfg.get("max_phut") or 0)
        self.deadline = time.monotonic() + mins * 60 if mins else None
        self.index = phantich.GopTrung()
        self.dedup, self.group_names = set(), {}
        self.cfg["_count"] = lambda: self.index.count
        self.cfg["_deep"] = {}
        self.cfg["_states"] = {}
        self.src_counts, self.cur_src, self.ctx = Counter(), "", None
        self.far = None
        self.loai_bo = Counter()
        self.notes, self.errors, self.reason, self.phase = {}, {}, "", ""
        self.debug_files = []
        self._lock = threading.RLock()
        self.parallel_web = os.environ.get("TIMTRO_PARALLEL_WEB", "1").lower() not in ("0", "false", "no")
        self.cfg["_diag"] = self.diag
        self.started = time.monotonic()

    # ---- tiện ích gọi từ các nguồn
    def log(self, msg):
        clean = netsec.redact_log(str(msg))
        self.phase = clean[:160]
        try:
            self._log(clean)
        except Exception:
            pass

    def stop(self):
        if self.should_stop():
            self.reason = self.reason or "nguoi_dung"
            return True
        if self.stop_at and self.index.count >= self.stop_at:
            self.reason = self.reason or "du"
            return True
        if self.deadline and time.monotonic() > self.deadline:
            self.reason = self.reason or "het_gio"
            return True
        return False

    def progress(self):
        if self.on_progress:
            try:
                with self._lock:
                    snap = {"unique": self.index.count, "target": self.target, "stop_at": self.stop_at,
                            "per_source": dict(self.src_counts), "phase": self.phase,
                            "elapsed": int(time.monotonic() - self.started)}
                self.on_progress(snap)
            except Exception:
                pass

    def add(self, kind, prices, text, link, imgs, areas_hit, nhom, tuoi, places=None, extra=None, _src=None):
        if self.stop_at and self.index.count >= self.stop_at:
            return
        cfg = self.cfg
        if self.far is None and cfg.get("center") and cfg.get("radius"):
            with self._lock:
                if self.far is None:
                    try:
                        import vitri_xa
                        self.far = vitri_xa.FarDistrict(cfg["center"][0], cfg["center"][1], cfg["radius"], cfg.get("province_name", ""))
                    except Exception:
                        self.far = False
        if self.far and self.far.is_far(text):
            with self._lock:
                self.n_far = getattr(self, "n_far", 0) + 1
                self.notes["Vị trí xa"] = f"đã loại {self.n_far} tin ghi rõ quận/huyện cách tâm tìm kiếm quá xa (ngoài bán kính {cfg['radius']} km)"
            return
        row = core._row(kind, prices, text, link, areas_hit, nhom, tuoi, places, extra)
        try:
            phantich.phan_tich_tin(row)
        except Exception:
            pass
        allowed = cfg.get("loai_hinh") or phantich.LOAI_MAC_DINH
        if row.get("loai_phong") and row["loai_phong"] not in allowed:
            with self._lock:
                self.loai_bo[row["loai_phong"]] += 1
                self.notes["Loại hình"] = "đã loại " + ", ".join(f"{n} {k}" for k, n in self.loai_bo.most_common()) + " tin không đúng loại hình bạn chọn"
            return
        try:
            phantich.uoc_luong_km(row, cfg.get("coords") or {})
            phantich.cham_diem(row, cfg["pmin"], cfg["pmax"], cfg.get("radius"), cfg.get("prefs"))
        except Exception:
            pass
        src_key = _src or self.cur_src
        with self._lock:
            if self.stop_at and self.index.count >= self.stop_at:
                return
            is_new, rep = self.index.them(row)
            if is_new:
                self.src_counts[src_key] += 1
                cur_cnt = self.index.count
        if is_new:
            if cfg.get("save_images") and imgs and self.run_dir:
                try:
                    (self.run_dir / "anh").mkdir(parents=True, exist_ok=True)
                    row["anh"] = core.download_images(self.ctx, imgs, self.run_dir / "anh", f"{cur_cnt:04d}")
                    phantich.cham_diem(row, cfg["pmin"], cfg["pmax"], cfg.get("radius"), cfg.get("prefs"))
                except Exception:
                    pass
            if self.on_result:
                self.on_result(row)
        self.progress()

    # ---- các nguồn (generator)
    def _add_for(self, src_name):
        def _fn(kind, prices, text, link, imgs, areas_hit, nhom, tuoi, places=None, extra=None):
            return self.add(kind, prices, text, link, imgs, areas_hit, nhom, tuoi, places, extra, _src=src_name)
        return _fn

    def _run_web_worker(self, site, fetcher, quota):
        name = "web:" + site
        local_notes = {}
        try:
            def _stop_or_quota():
                if self.stop():
                    return True
                if quota:
                    with self._lock:
                        mine = self.src_counts[name]
                        others_running = getattr(self, "_active_web", 1) > 1
                    if others_running and mine >= quota:
                        return True
                return False

            for _ in nguon_web.crawl_web_gen(
                fetcher, site, nguon_web.units_from_cfg(self.cfg), self.cfg, self.dedup,
                self._add_for(name), self.log, _stop_or_quota, self.cfg.get("web_pages", 4), local_notes
            ):
                if _stop_or_quota():
                    break
            self.log(f"Xong nguồn {name}")
        except Exception as e:  # noqa
            msg = netsec.redact_log(f"{type(e).__name__}: {e}"[:200])
            with self._lock:
                self.errors[name] = msg
            self.log(f"⚠ Nguồn {name} gặp lỗi và bị bỏ qua: {msg}")
        finally:
            with self._lock:
                for k, v in local_notes.items():
                    self.notes[k] = v
                self._active_web = max(0, getattr(self, "_active_web", 1) - 1)
            self.progress()

    def _web_task(self, site):
        with self._lock:
            fetcher = self.fetcher or nguon_web.Fetcher()
            self.fetcher = fetcher
        yield from nguon_web.crawl_web_gen(fetcher, site, nguon_web.units_from_cfg(self.cfg), self.cfg, self.dedup,
                                           self._add_for("web:" + site), self.log, self.stop,
                                           self.cfg.get("web_pages", 4), self.notes)

    def _paste_task(self):
        """Bài người dùng tự dán (không cần đăng nhập): chỉ lọc theo giá/hết phòng, rồi chấm điểm + gộp trùng như các nguồn khác."""
        import paste
        cfg = self.cfg
        blocks = paste.parse_blocks(cfg.get("paste_text", ""))
        used = bad_price = link_only = 0
        for b in blocks:
            if self.stop():
                return
            if b["only_link"]:
                link_only += 1
                yield
                continue
            text = b["text"]
            prices = [v for v in core.extract_prices(core.clean_text(text)) if cfg["pmin"] <= v <= cfg["pmax"]]
            if not prices or phantich.het_phong(text):
                bad_price += 1
                yield
                continue
            extra = {} if b["is_fb"] else {"nguon": "Dán tay"}
            self.add("Caption", prices, text, b["link"], [], ["Dán tay"], "Dán tay", "", None, extra)
            used += 1
            yield
        msg = [f"đọc {len(blocks)} bài dán: nhận {used}"]
        if bad_price:
            msg.append(f"loại {bad_price} (giá ngoài khoảng/không thấy giá/đã hết phòng)")
        if link_only:
            msg.append(f"bỏ {link_only} mục chỉ có link, không kèm nội dung (Facebook cần đăng nhập mới đọc được từ link)")
        if bad_price or link_only:
            self.notes["Dán tay"] = "; ".join(msg)
        self.log("[Dán tay] " + "; ".join(msg))

    def diag(self, page, label=""):
        """Chụp ảnh màn hình + ghi trạng thái trang Facebook để biết nó thực sự hiển thị gì (tối đa 6 ảnh/lượt)."""
        st = core.fb_state(page)
        code = core.classify_fb(st)
        self.log(f"[Chẩn đoán FB · {label}] mã={code} · bài={st.get('articles', 0)}/{st.get('messages', 0)} · tiêu đề='{str(st.get('title', ''))[:40]}' · url={str(st.get('url', ''))[:90]}")
        if self.run_dir and len(self.debug_files) < 6:
            try:
                self.run_dir.mkdir(parents=True, exist_ok=True)
                name = f"fb_debug_{len(self.debug_files) + 1}.jpg"
                (self.run_dir / name).write_bytes(page.screenshot(type="jpeg", quality=50))
                self.debug_files.append(name)
            except Exception:
                pass
        return code

    def _ensure_login(self, page):
        waited = 0
        while (core.is_login_page(page) or "checkpoint" in page.url) and not self.should_stop():
            if self.login_wait <= 0 or waited >= self.login_wait:
                if "checkpoint" in page.url:
                    raise FBNotConnected("Facebook đang yêu cầu xác minh (checkpoint). Hãy mở tài khoản đó trên điện thoại/"
                                         "máy tính, xác minh xong rồi kết nối lại.")
                raise FBNotConnected("Phiên Facebook đã hết hạn hoặc chưa đăng nhập. Hãy kết nối lại Facebook.")
            self.log(f"Hãy đăng nhập Facebook trong cửa sổ Chrome vừa mở. Đang chờ... {waited}s")
            time.sleep(2)
            waited += 2

    def _fb_task(self):
        if self.ctx_factory is None:
            raise FBNotConnected("Chưa kết nối Facebook.")
        with self.ctx_factory() as ctx:
            self.ctx = ctx
            page = ctx.new_page()
            try:
                page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
                time.sleep(3)
                self._ensure_login(page)
                code, msg, st = core.fb_probe(page)
                self.log(f"Kiểm tra Facebook: {code} — {msg}")
                if code != "ok":
                    self.diag(page, "kiểm tra trước khi quét")
                if code in ("login", "checkpoint", "blocked", "unsupported"):
                    raise FBNotConnected(msg)
                yield from core.fb_pipeline_gen(page, self)
            finally:
                try:
                    page.close()
                except Exception:
                    pass
                self.ctx = None

    # ---- chạy
    def run(self):
        cfg = self.cfg
        web_sites = [s for s in (cfg.get("web_sites", []) if cfg.get("use_web") else []) if s in nguon_web.SITES]
        tasks = {}
        if (cfg.get("paste_text") or "").strip():
            tasks["paste"] = self._paste_task()
        if cfg.get("use_search") or cfg.get("use_groups") or cfg.get("use_joined") or cfg.get("group_urls"):
            tasks["facebook"] = self._fb_task()
        if not web_sites and not tasks:
            self.log("Chưa chọn nguồn nào để quét.")
        total_sources = len(web_sites) + len(tasks)
        quota = math.ceil(0.45 * self.stop_at) if (self.stop_at and total_sources > 1) else 0

        # Chạy song song giữa các HOST web khác nhau (vẫn giữ min_interval riêng từng host trong Fetcher)
        if web_sites and self.parallel_web and len(web_sites) > 1:
            with self._lock:
                fetcher = self.fetcher or nguon_web.Fetcher()
                self.fetcher = fetcher
            self._active_web = len(web_sites)
            pool = ThreadPoolExecutor(max_workers=min(len(web_sites), 5), thread_name_prefix="web")
            futs = [pool.submit(self._run_web_worker, s, fetcher, quota) for s in web_sites]
            try:
                # Nếu có paste/facebook, chạy xen kẽ ở luồng chính song song với web pool
                if tasks:
                    self._run_generators(tasks, quota)
                for f in futs:
                    f.result()
            finally:
                pool.shutdown(wait=False)
        else:
            for site in web_sites:
                tasks["web:" + site] = self._web_task(site)
            self._run_generators(tasks, quota)

        if not self.reason:
            self.reason = "du" if (self.stop_at and self.index.count >= self.stop_at) else "het_nguon"
        states = self.cfg.get("_states", {})
        core.LAST_STATS["text"] = core.summarize_states(states) + (
            f". Báo cáo có {self.index.count} tin duy nhất từ {len([k for k, v in self.src_counts.items() if v])} nguồn." if self.index.count else "")
        if self.run_dir:
            try:
                self.run_dir.mkdir(parents=True, exist_ok=True)
                core.save_rejected(states, self.run_dir)
            except Exception:
                pass
        for r in self.index.rows:
            gid = core.group_id_from_url(r["link"])
            if gid in self.group_names and self.group_names[gid] and str(r.get("nhom", "")).startswith("group "):
                r["nhom"] = self.group_names[gid]
        self.progress()
        return self.index.rows

    def _run_generators(self, tasks, quota):
        active = list(tasks)
        while active and not self.stop():
            runnable = [n for n in active if not quota or self.src_counts[n] < quota] or active
            runnable.sort(key=lambda n: self.src_counts[n])
            for name in runnable:
                if self.stop():
                    break
                self.cur_src = name
                try:
                    next(tasks[name])
                except StopIteration:
                    active.remove(name)
                    self.log(f"Xong nguồn {name}")
                except FBNotConnected as e:
                    with self._lock:
                        self.errors[name] = str(e)
                    self.log("⚠ " + str(e))
                    active.remove(name)
                except Exception as e:  # noqa
                    msg = netsec.redact_log(f"{type(e).__name__}: {e}"[:200])
                    with self._lock:
                        self.errors[name] = msg
                    self.log(f"⚠ Nguồn {name} gặp lỗi và bị bỏ qua: {msg}")
                    active.remove(name)
            self.progress()
        for g in tasks.values():
            try:
                g.close()
            except Exception:
                pass

    def summary(self):
        return {"reason": self.reason, "reason_text": REASONS.get(self.reason, self.reason), "unique": self.index.count,
                "target": self.target, "per_source": dict(self.src_counts), "notes": dict(self.notes),
                "errors": dict(self.errors), "debug": list(self.debug_files), "stats_text": core.LAST_STATS.get("text", ""),
                "elapsed": int(time.monotonic() - self.started)}


@contextlib.contextmanager
def _cdp_ctx(log):
    from playwright.sync_api import sync_playwright
    core.open_browser("https://www.facebook.com/", log)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{core.DEBUG_PORT}")
        yield browser.contexts[0] if browser.contexts else browser.new_context()


def run_desktop(cfg, log=print, on_result=None, should_stop=lambda: False, login_wait=300, run_dir=None,
                ctx_factory=None, fetcher=None, on_progress=None):
    """Ứng dụng máy tính: dùng Chrome thật (CDP), người dùng tự đăng nhập Facebook trong cửa sổ đó."""
    cfg = dict(cfg)
    if cfg.get("save_images") and run_dir is None:
        run_dir = core.new_run_dir()
    eng = Engine(cfg, log=log, on_result=on_result, on_progress=on_progress, should_stop=should_stop, run_dir=run_dir,
                 ctx_factory=ctx_factory or (lambda: _cdp_ctx(log)), fetcher=fetcher, login_wait=login_wait)
    rows = eng.run()
    run_desktop.last = eng
    return rows
