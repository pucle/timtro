import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TIMTRO_DATA", ROOT / "data"))
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()            # tùy chọn: mã truy cập chung (để trống = không cần)
MAX_JOBS = int(os.environ.get("MAX_JOBS", "2"))                    # số lượt quét chạy cùng lúc
MAX_FB_BROWSERS = int(os.environ.get("MAX_FB_BROWSERS", "1"))      # số trình duyệt Facebook chạy cùng lúc
SESSION_TTL_DAYS = int(os.environ.get("SESSION_TTL_DAYS", "14"))   # xóa phiên (và cookie Facebook) sau N ngày không dùng
REPORT_TTL_DAYS = int(os.environ.get("REPORT_TTL_DAYS", "7"))      # xóa báo cáo sau N ngày
MAX_JOBS_PER_HOUR = int(os.environ.get("MAX_JOBS_PER_HOUR", "6"))  # mỗi phiên
MAX_BAI_LIMIT = int(os.environ.get("MAX_BAI_LIMIT", "300"))
MAX_MINUTES_LIMIT = int(os.environ.get("MAX_MINUTES_LIMIT", "30"))
SECURE_COOKIE = os.environ.get("SECURE_COOKIE", "").lower() in ("1", "true", "yes")   # bật khi chạy sau HTTPS

# ---- Triển khai tách frontend (Vercel) / backend (Render)
FRONTEND_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("FRONTEND_ORIGIN", "").split(",") if o.strip()]   # vd https://timtro.vercel.app
COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()       # "lax" (khi dùng rewrite của Vercel) | "none" (gọi thẳng Render từ trang khác)
if COOKIE_SAMESITE not in ("lax", "strict", "none"):
    COOKIE_SAMESITE = "lax"
if COOKIE_SAMESITE == "none":
    SECURE_COOKIE = True                                                          # trình duyệt bắt buộc Secure khi SameSite=None
SERVE_FRONTEND = os.environ.get("SERVE_FRONTEND", "1").lower() not in ("0", "false", "no")   # backend có phục vụ luôn giao diện (chạy local / một máy chủ)
