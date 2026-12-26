import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TIMTRO_DATA", ROOT / "data"))
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()            # tùy chọn: mã truy cập chung (để trống = không cần)
MAX_JOBS = int(os.environ.get("MAX_JOBS", "2"))                    # số lượt quét chạy cùng lúc
MAX_QUEUE = int(os.environ.get("MAX_QUEUE", "8"))                  # số lượt tối đa trong hàng đợi
MAX_FB_BROWSERS = int(os.environ.get("MAX_FB_BROWSERS", "1"))      # số trình duyệt Facebook chạy cùng lúc
SESSION_TTL_DAYS = int(os.environ.get("SESSION_TTL_DAYS", "14"))   # xóa phiên sau N ngày không dùng
REPORT_TTL_DAYS = int(os.environ.get("REPORT_TTL_DAYS", "7"))      # xóa báo cáo sau N ngày
MAX_JOBS_PER_HOUR = int(os.environ.get("MAX_JOBS_PER_HOUR", "6"))  # mỗi phiên
MAX_JOBS_PER_IP_HOUR = int(os.environ.get("MAX_JOBS_PER_IP_HOUR", "12"))  # mỗi IP
MAX_BAI_LIMIT = int(os.environ.get("MAX_BAI_LIMIT", "300"))
MAX_MINUTES_LIMIT = int(os.environ.get("MAX_MINUTES_LIMIT", "30"))
MAX_INPUT_BYTES = int(os.environ.get("MAX_INPUT_BYTES", "120000")) # giới hạn độ dài input JSON body (~120 KB)
SECURE_COOKIE = os.environ.get("SECURE_COOKIE", "").lower() in ("1", "true", "yes")   # bật khi chạy sau HTTPS

# ---- Cờ tính năng an toàn (Phase 1)
# Mặc định TẮT lưu cookie/chạy Playwright Facebook trên server (chỉ bật trên máy chủ dự án cá nhân khi đặt =1).
ENABLE_FB_SERVER = os.environ.get("TIMTRO_ENABLE_FB_SERVER", "0").lower() in ("1", "true", "yes")
# Mặc định KHÔNG tải & lưu toàn bộ ảnh nguồn về server (tránh tốn băng thông/ổ đĩa và tuân thủ nguyên tắc mục 5).
SAVE_IMAGES_WEB = os.environ.get("TIMTRO_SAVE_IMAGES_WEB", "0").lower() in ("1", "true", "yes")
# Danh sách origin extension cụ thể được phép CORS (mặc định trống: không mở wildcard regex cho mọi extension).
ALLOWED_EXT_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("ALLOWED_EXT_ORIGINS", "").split(",") if o.strip()]

# ---- Triển khai tách frontend (Vercel) / backend (Render)
FRONTEND_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("FRONTEND_ORIGIN", "").split(",") if o.strip()]   # vd https://timtro.vercel.app
COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()       # "lax" (khi dùng rewrite của Vercel) | "none" (gọi thẳng Render từ trang khác)
if COOKIE_SAMESITE not in ("lax", "strict", "none"):
    COOKIE_SAMESITE = "lax"
if COOKIE_SAMESITE == "none":
    SECURE_COOKIE = True                                                          # trình duyệt bắt buộc Secure khi SameSite=None
SERVE_FRONTEND = os.environ.get("SERVE_FRONTEND", "1").lower() not in ("0", "false", "no")   # backend có phục vụ luôn giao diện (chạy local / một máy chủ)
