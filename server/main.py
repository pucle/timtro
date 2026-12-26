"""Ứng dụng web Tìm Trọ (FastAPI). Không có tài khoản website: mỗi trình duyệt là 1 phiên ẩn danh; chỉ cần kết nối Facebook."""
import hashlib
import hmac
import io
import threading
import time
import zipfile
from pathlib import Path

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import geo_provider
import nguon_web

from . import config
from .jobs import JobManager
from .sessions import SessionStore, normalize_cookies

STATIC = config.ROOT / "frontend"
EXT_DIR = config.ROOT / "extension"
COOKIE = "tt_sid"


def create_app(data_dir=None, ctx_builder=None, fetcher_factory=None, geo_resolver=None):
    data_dir = Path(data_dir or config.DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    sessions = SessionStore(data_dir)
    jobs = JobManager(data_dir, sessions, ctx_builder, fetcher_factory, geo_resolver)
    app = FastAPI(title="Tìm Trọ", docs_url=None, redoc_url=None)
    app.state.sessions, app.state.jobs = sessions, jobs
    # CORS: chỉ cho domain của dự án (FRONTEND_ORIGINS) và danh sách extension cụ thể (nếu chủ máy cấu hình).
    _origins = list(config.FRONTEND_ORIGINS) + list(config.ALLOWED_EXT_ORIGINS)
    app.add_middleware(CORSMiddleware, allow_origins=_origins,
                       allow_methods=["GET", "POST", "DELETE", "OPTIONS"], allow_headers=["Content-Type"],
                       allow_credentials=bool(config.FRONTEND_ORIGINS))

    secret = hashlib.sha256((str(data_dir) + config.ACCESS_CODE).encode()).hexdigest()

    def access_token():
        return hmac.new(secret.encode(), config.ACCESS_CODE.encode(), hashlib.sha256).hexdigest()

    def gate(request: Request):
        if config.ACCESS_CODE and not hmac.compare_digest(request.cookies.get("tt_access", ""), access_token()):
            raise HTTPException(401, {"need_code": True, "message": "Cần mã truy cập."})

    def get_sid(request: Request, response: Response, _=Depends(gate)):
        sid = request.cookies.get(COOKIE)
        if not sid or not sessions.exists(sid):
            sid = sessions.new()
            response.set_cookie(COOKIE, sid, max_age=config.SESSION_TTL_DAYS * 86400, httponly=True, samesite=config.COOKIE_SAMESITE,
                                secure=config.SECURE_COOKIE)
        else:
            sessions.touch(sid)
        return sid

    def client_ip(request: Request) -> str:
        if request is None:
            return "?"
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
        return (request.client.host if request.client else "?")[:64]

    # Rate limiter có giới hạn bộ nhớ (dọn entry hết hạn định kỳ)
    _rl_lock = threading.Lock()
    _rl_buckets: dict[str, list[float]] = {}

    def rate_check(key: str, limit: int, window_sec: int, msg: str):
        now = time.time()
        with _rl_lock:
            if len(_rl_buckets) > 2000:
                cutoff = now - 3600
                stale = [k for k, ts in _rl_buckets.items() if not ts or ts[-1] < cutoff]
                for k in stale[:500]:
                    _rl_buckets.pop(k, None)
            q = [t for t in _rl_buckets.get(key, []) if now - t < window_sec]
            if len(q) >= limit:
                raise HTTPException(429, msg)
            _rl_buckets[key] = q + [now]

    def geo_limit(request: Request, sid: str):
        rate_check(f"geo:ip:{client_ip(request)}", 30, 60, "Bạn tìm địa điểm quá nhanh, hãy đợi một chút.")
        rate_check(f"geo:sid:{sid}", 25, 60, "Bạn tìm địa điểm quá nhanh, hãy đợi một chút.")

    _CSP_APP = (
        "default-src 'self'; "
        "script-src 'self' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https://tile.openstreetmap.org https://*.basemaps.cartocdn.com https://*.tile.openstreetmap.org; "
        "connect-src 'self' https://photon.komoot.io; "
        "manifest-src 'self'; worker-src 'self'; "
        "frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
    )
    _CSP_REPORT = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "img-src 'self' data: https://tile.openstreetmap.org https://*.basemaps.cartocdn.com; "
        "connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    )

    @app.middleware("http")
    async def headers(request: Request, call_next):
        cl = request.headers.get("content-length")
        if request.method in ("POST", "PUT", "PATCH") and cl and cl.isdigit() and int(cl) > config.MAX_INPUT_BYTES:
            return JSONResponse({"detail": "Dữ liệu gửi lên quá lớn."}, status_code=413)
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        # KHÔNG dùng no-referrer: máy chủ ảnh nền OpenStreetMap từ chối yêu cầu thiếu Referer ("Access blocked")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if request.url.path.startswith("/r/") and request.url.path.endswith(".html"):
            resp.headers.setdefault("Content-Security-Policy", _CSP_REPORT)
        else:
            resp.headers.setdefault("Content-Security-Policy", _CSP_APP)
        return resp

    # ---------------------------------------------------------------- cấu hình / phiên
    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/ready")
    def ready():
        disk_ok = False
        try:
            probe = data_dir / ".ready_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            disk_ok = True
        except Exception:
            disk_ok = False
        st = jobs.stats()
        ok = disk_ok and st["queued"] < st["max_queue"]
        return JSONResponse(
            {"ok": ok, "disk_ok": disk_ok, "fb_server_enabled": config.ENABLE_FB_SERVER,
             "save_images_web": config.SAVE_IMAGES_WEB, **st},
            status_code=200 if ok else 503,
        )

    @app.post("/api/unlock")
    def unlock(request: Request, response: Response, payload: dict = Body(...)):
        if not config.ACCESS_CODE:
            return {"ok": True}
        rate_check(f"unlock:{client_ip(request)}", 10, 600, "Bạn nhập sai mã quá nhiều lần, hãy thử lại sau 10 phút.")
        if not hmac.compare_digest(str(payload.get("code", "")), config.ACCESS_CODE):
            raise HTTPException(403, "Mã không đúng.")
        response.set_cookie("tt_access", access_token(), max_age=30 * 86400, httponly=True, samesite=config.COOKIE_SAMESITE, secure=config.SECURE_COOKIE)
        return {"ok": True}

    @app.get("/api/config")
    def get_config(request: Request):
        c = geo_provider.cfg()
        unlocked = (not config.ACCESS_CODE) or hmac.compare_digest(request.cookies.get("tt_access", ""), access_token())
        return {"need_code": not unlocked,
                "map": {"tile_url": c["tile_url"], "attribution": c["attribution"], "provider": c["provider"]},
                "tiles": geo_provider.tiles(),
                "fb_server_enabled": config.ENABLE_FB_SERVER,
                "save_images_web": config.SAVE_IMAGES_WEB,
                "sites": [{"id": k, "note": v["note"], "verified": v["verified"]} for k, v in nguon_web.SITES.items()],
                "limits": {"max_bai": config.MAX_BAI_LIMIT, "max_minutes": config.MAX_MINUTES_LIMIT}}

    @app.get("/api/me")
    def me(sid: str = Depends(get_sid)):
        m = sessions.meta(sid) or {}
        fb = m.get("fb") if config.ENABLE_FB_SERVER else None
        active = next((j.id for j in jobs.for_sid(sid) if j.status in ("queued", "running")), None)
        recent = sorted(jobs.for_sid(sid), key=lambda j: -j.created)[:5]
        return {"code": m.get("code"), "fb": fb, "active_job": active,
                "recent": [{"id": j.id, "status": j.status, "created": j.created, "n": len(j.results)} for j in recent]}

    # ---------------------------------------------------------------- bản đồ
    @app.get("/api/geo/search")
    def geo_search(q: str, request: Request, sid: str = Depends(get_sid)):
        geo_limit(request, sid)
        q = (q or "").strip()[:120]
        if len(q) < 2:
            return {"results": []}
        try:
            return {"results": geo_provider.search(q)}
        except geo_provider.GeoError as e:
            raise HTTPException(502, str(e))

    @app.post("/api/geo/resolve")
    def geo_resolve(request: Request, payload: dict = Body(...), sid: str = Depends(get_sid)):
        geo_limit(request, sid)
        try:
            lat, lon = float(payload["lat"]), float(payload["lon"])
            radius = float(payload.get("radius") or 2)
        except Exception:
            raise HTTPException(400, "Toạ độ không hợp lệ.")
        if not 0.3 <= radius <= 10:
            raise HTTPException(400, "Bán kính phải từ 0,3 đến 10 km.")
        adm = payload.get("admin") or None
        try:
            info = jobs.resolve(lat, lon, radius, str(payload.get("name") or "khu vực đã chọn")[:80], adm, str(payload.get("hint_province") or "")[:60] or None)
        except Exception as e:  # noqa
            raise HTTPException(502, f"Không xác định được khu vực: {e}")
        return {"province": info["province"], "wards": info["wards"], "districts": info["districts"],
                "streets": len(info["names"]), "warnings": info.get("warnings", []), "source": info.get("source", ""),
                "center": info.get("center", {})}

    # ---------------------------------------------------------------- Facebook
    def _require_fb_server():
        if not config.ENABLE_FB_SERVER:
            raise HTTPException(403, "Tính năng lưu cookie / quét Facebook trên máy chủ đang tắt để bảo vệ tài khoản và riêng tư. Hãy dùng ô Dán bài.")

    @app.post("/api/fb/cookies")
    def fb_cookies(payload: dict = Body(...), request: Request = None, response: Response = None):
        _require_fb_server()
        code = payload.get("code")
        if code:
            rate_check(f"fbcode:{client_ip(request)}", 15, 600, "Nhập sai mã quá nhiều lần, hãy thử lại sau 10 phút.")
            sid = sessions.find_by_code(code)
            if not sid:
                raise HTTPException(403, "Mã kết nối không đúng. Hãy lấy mã mới trên trang web.")
        else:
            gate(request)
            sid = get_sid(request, response)
        try:
            info = sessions.save_fb(sid, payload.get("cookies"), str(payload.get("ua") or "")[:300])
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception:
            raise HTTPException(400, "Không đọc được cookie. Hãy dán đúng nội dung JSON đã xuất.")
        return {"ok": True, "fb": info}

    @app.post("/api/fb/check")
    def fb_check(sid: str = Depends(get_sid)):
        _require_fb_server()
        return jobs.check_facebook(sid)

    @app.delete("/api/fb")
    def fb_delete(sid: str = Depends(get_sid)):
        sessions.delete_fb(sid)
        return {"ok": True}

    @app.delete("/api/me")
    def me_delete(response: Response, sid: str = Depends(get_sid)):
        for j in jobs.for_sid(sid):
            jobs.stop(j)
        sessions.delete_all(sid)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    # ---------------------------------------------------------------- lượt quét
    @app.post("/api/jobs")
    def job_create(request: Request, payload: dict = Body(...), sid: str = Depends(get_sid)):
        rate_check(f"job:ip:{client_ip(request)}", config.MAX_JOBS_PER_IP_HOUR, 3600,
                   "IP này đã chạy quá nhiều lượt quét trong 1 giờ qua. Hãy thử lại sau.")
        if (payload.get("facebook") or {}).get("on"):
            if not config.ENABLE_FB_SERVER:
                raise HTTPException(400, "Máy chủ đã tắt quét Facebook tự động để bảo vệ tài khoản. Hãy tắt Facebook và dùng các web tin đăng hoặc ô Dán bài.")
            if not sessions.load_fb(sid):
                raise HTTPException(400, "Bạn bật Facebook nhưng chưa kết nối tài khoản Facebook. Hãy kết nối hoặc tắt nguồn Facebook.")
        try:
            job = jobs.create(sid, payload)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"id": job.id}

    def _job(jid, sid):
        j = jobs.get(jid)
        if not j or j.sid != sid:
            raise HTTPException(404, "Không tìm thấy lượt quét.")
        return j

    @app.get("/api/jobs/{jid}")
    def job_state(jid: str, since: int = 0, sid: str = Depends(get_sid)):
        return _job(jid, sid).state(max(since, 0))

    @app.post("/api/jobs/{jid}/stop")
    def job_stop(jid: str, sid: str = Depends(get_sid)):
        jobs.stop(_job(jid, sid))
        return {"ok": True}

    # ---------------------------------------------------------------- báo cáo công khai (theo token khó đoán), tiện ích
    @app.get("/r/{token}/{name}")
    def report(token: str, name: str):
        p = jobs.report_path(token, name)
        if not p:
            raise HTTPException(404, "Báo cáo không tồn tại hoặc đã hết hạn.")
        media = {"baocao.html": "text/html; charset=utf-8", "baocao.pdf": "application/pdf", "ketqua.csv": "text/csv; charset=utf-8",
                 "bi_loai.csv": "text/csv; charset=utf-8", "baocao.zip": "application/zip"}.get(name, "image/jpeg")
        disp = "inline" if name in ("baocao.html", "baocao.pdf") or name.endswith(".jpg") else "attachment"
        return FileResponse(p, media_type=media, headers={"Content-Disposition": f'{disp}; filename="{name}"'})

    @app.get("/extension.zip")
    def extension_zip():
        if not EXT_DIR.exists():
            raise HTTPException(404)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in EXT_DIR.rglob("*"):
                if f.is_file():
                    z.write(f, f"timtro-extension/{f.relative_to(EXT_DIR)}")
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": 'attachment; filename="timtro-extension.zip"'})

    if config.SERVE_FRONTEND and STATIC.exists():
        @app.get("/")
        def index():
            return FileResponse(STATIC / "index.html")

        @app.get("/huong-dan")
        @app.get("/huong-dan.html")
        def guide():
            return FileResponse(STATIC / "huong-dan.html")

        @app.get("/favicon.svg")
        def favicon():
            return FileResponse(STATIC / "favicon.svg", media_type="image/svg+xml")

        @app.get("/manifest.webmanifest")
        def manifest():
            return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

        @app.get("/sw.js")
        def sw():
            return FileResponse(STATIC / "sw.js", media_type="application/javascript")

        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")
    else:
        @app.get("/")
        def index():
            return {"service": "timtro-api", "ok": True}

    def janitor():
        while True:
            time.sleep(3600)
            try:
                sessions.cleanup(config.SESSION_TTL_DAYS)
                jobs.cleanup()
            except Exception:
                pass
    threading.Thread(target=janitor, daemon=True).start()
    return app


app = create_app() if not __import__("os").environ.get("TIMTRO_NO_AUTOAPP") else None
