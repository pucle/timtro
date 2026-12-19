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
    # CORS: (1) tiện ích Chrome gửi mã kết nối (không cookie); (2) frontend ở tên miền khác (Vercel) nếu gọi thẳng backend.
    app.add_middleware(CORSMiddleware, allow_origins=config.FRONTEND_ORIGINS, allow_origin_regex=r"^(chrome|moz|safari-web)-extension://.*$",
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

    # rate-limit đơn giản cho tìm địa điểm (bảo vệ dịch vụ bản đồ)
    geo_hits, code_fail = {}, {}

    def geo_limit(sid):
        now = time.time()
        q = [t for t in geo_hits.get(sid, []) if now - t < 60]
        if len(q) >= 40:
            raise HTTPException(429, "Bạn tìm địa điểm quá nhanh, hãy đợi một chút.")
        geo_hits[sid] = q + [now]

    @app.middleware("http")
    async def headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        # KHÔNG dùng no-referrer: máy chủ ảnh nền OpenStreetMap từ chối yêu cầu thiếu Referer ("Access blocked")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    # ---------------------------------------------------------------- cấu hình / phiên
    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.post("/api/unlock")
    def unlock(response: Response, payload: dict = Body(...)):
        if not config.ACCESS_CODE:
            return {"ok": True}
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
                "sites": [{"id": k, "note": v["note"], "verified": v["verified"]} for k, v in nguon_web.SITES.items()],
                "limits": {"max_bai": config.MAX_BAI_LIMIT, "max_minutes": config.MAX_MINUTES_LIMIT}}

    @app.get("/api/me")
    def me(sid: str = Depends(get_sid)):
        m = sessions.meta(sid) or {}
        fb = m.get("fb")
        active = next((j.id for j in jobs.for_sid(sid) if j.status in ("queued", "running")), None)
        recent = sorted(jobs.for_sid(sid), key=lambda j: -j.created)[:5]
        return {"code": m.get("code"), "fb": fb, "active_job": active,
                "recent": [{"id": j.id, "status": j.status, "created": j.created, "n": len(j.results)} for j in recent]}

    # ---------------------------------------------------------------- bản đồ
    @app.get("/api/geo/search")
    def geo_search(q: str, sid: str = Depends(get_sid)):
        geo_limit(sid)
        try:
            return {"results": geo_provider.search(q)}
        except geo_provider.GeoError as e:
            raise HTTPException(502, str(e))

    @app.post("/api/geo/resolve")
    def geo_resolve(payload: dict = Body(...), sid: str = Depends(get_sid)):
        geo_limit(sid)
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
    @app.post("/api/fb/cookies")
    def fb_cookies(payload: dict = Body(...), request: Request = None, response: Response = None):
        code = payload.get("code")
        if code:                                     # từ tiện ích Chrome: xác thực bằng mã kết nối (không có cookie phiên)
            ip = request.client.host if request and request.client else "?"
            now = time.time()
            fails = [t for t in code_fail.get(ip, []) if now - t < 600]
            if len(fails) >= 15:
                raise HTTPException(429, "Nhập sai mã quá nhiều lần, hãy thử lại sau 10 phút.")
            sid = sessions.find_by_code(code)
            if not sid:
                code_fail[ip] = fails + [now]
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
    def job_create(payload: dict = Body(...), sid: str = Depends(get_sid)):
        if (payload.get("facebook") or {}).get("on") and not sessions.load_fb(sid):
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
