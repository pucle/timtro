# Triển khai: frontend trên Vercel, backend trên Render

```
Trình duyệt ──► Vercel (frontend/, file tĩnh)
                 │  /api/*  (rewrite, cùng tên miền → cookie hoạt động bình thường)
                 ▼
               Render (Docker: FastAPI + Chromium) ── ổ đĩa /data (phiên, báo cáo)
Báo cáo / PDF / tiện ích: mở thẳng từ địa chỉ Render (BACKEND_URL)
```

## 0. Chuẩn bị
1. Đẩy cả thư mục `timtro/` lên một repo GitHub (`.gitignore` đã loại `data/`, `.env`).
2. Cần: tài khoản Render và Vercel (đăng nhập bằng GitHub).

## 1. Backend trên Render
> **Nếu Render hiện "Payment Information Required":** file `render.yaml` giờ đã là **gói Free** (không cần ổ đĩa). Lý do hay gặp của cửa sổ đó: Blueprint đặt gói trả phí, hoặc **không ghi gói** (Render mặc định tính gói Starter 7 USD/tháng). Bản trả phí cũ nằm ở `render.paid.yaml`.
> Nếu cập nhật rồi mà Render vẫn đòi thẻ, bỏ cách Blueprint: **New → Web Service** → chọn repo → Runtime **Docker** → Instance Type **Free** → thêm biến môi trường như trong `render.yaml`. Nếu vẫn bắt nhập thẻ thì tài khoản của bạn bị yêu cầu xác minh bằng thẻ; không nhập thì chọn nền tảng khác hoặc chạy ngay trên máy bạn (`chay_web.bat`).
> Gói Free: tự ngủ sau 15 phút (lần mở đầu mất ~1 phút), mất báo cáo khi khởi động lại, 512 MB RAM nên **không bật quét Facebook**; PDF dùng bản nhẹ (đặt sẵn `TIMTRO_PDF=reportlab`).

1. Render Dashboard → **New → Blueprint** → chọn repo → Render đọc `render.yaml` ở thư mục gốc.
2. Điền biến hỏi khi tạo: `NOMINATIM_EMAIL` (email thật của bạn). `ACCESS_CODE` để trống nếu không cần.
3. Chờ build xong (5–10 phút lần đầu, ảnh Docker có sẵn Chromium). Mở `https://<tên-dịch-vụ>.onrender.com/api/health` → thấy `{"ok":true}`.
4. Ghi lại địa chỉ `https://<tên-dịch-vụ>.onrender.com` — gọi là **BACKEND**.

> **Muốn quét Facebook và PDF giống báo cáo HTML (trả phí, cần thẻ):** đổi tên `render.paid.yaml` thành `render.yaml`.
> **Gói và chi phí (kiểm tra lại trên trang giá của Render):** quét Facebook mở Chromium, nên khuyên dùng gói 2 GB RAM (Standard, khoảng 25 USD/tháng) và ổ đĩa bền (khoảng 0,25 USD/GB/tháng). Gói Free tự "ngủ" sau 15 phút không dùng (lần mở đầu mất ~1 phút) và **không gắn được ổ đĩa**, nên mất phiên/báo cáo mỗi lần khởi động lại; chỉ nên dùng để thử, tắt nguồn Facebook.

## 2. Frontend trên Vercel (không phải sửa file nào)
1. Vercel → **Add New → Project** → chọn repo. **Root Directory: `frontend`**, Framework Preset: **Other**, để trống Build/Output.
2. **Settings → Environment Variables:** thêm `BACKEND_URL` = `https://<tên-dịch-vụ>.onrender.com` (địa chỉ Render, không có `/api` ở cuối), áp dụng cho Production.
3. **Deployments → Redeploy** (biến môi trường chỉ có hiệu lực sau khi deploy lại).
4. Mở `https://<dự-án>.vercel.app`: góc trên phải hiện **Máy chủ sẵn sàng** là thông.

Cách này dùng `frontend/middleware.js` chuyển tiếp `/api`, `/r` (báo cáo) và `/extension.zip` sang Render theo biến `BACKEND_URL`. Cập nhật code về sau (ghi đè cả thư mục `frontend/`) **không làm mất cấu hình**, vì cấu hình nằm ở Vercel chứ không nằm trong file.

**Nếu thấy "Chưa nối backend" / 404 / 503:** biến `BACKEND_URL` chưa đặt, sai địa chỉ, hoặc chưa Redeploy. Kiểm tra bằng cách mở trực tiếp `https://<tên-dịch-vụ>.onrender.com/api/health` (phải thấy `{"ok":true}`; gói Free có thể mất ~1 phút để thức dậy).

## 4. Kiểm tra nhanh
- Gõ "Bách khoa Hà Nội" → chọn kết quả → hiện phường/xã → **Bắt đầu tìm** (tắt Facebook để thử trước).
- Báo cáo: mở HTML, PDF, CSV. Link "Mở bài gốc" phải dẫn tới bài Facebook thật; tin không lấy được link bài sẽ hiện **"Tìm bài này trên Facebook"** hoặc **"Mở nhóm"** thay vì link hỏng.
- Kết nối Facebook: ô "Địa chỉ máy chủ" trong hộp thoại là **BACKEND** — nhập đúng địa chỉ đó vào tiện ích Chrome.

## Cách khác: frontend gọi thẳng Render (không rewrite)
Dùng khi không muốn Vercel chuyển tiếp `/api`:
1. `assets/config.js`: `API_BASE: "https://<tên-dịch-vụ>.onrender.com"`.
2. Render → Environment: `FRONTEND_ORIGIN=https://<dự-án>.vercel.app`, `COOKIE_SAMESITE=none`.
3. Nhược điểm: một số trình duyệt (Safari, chế độ chặn cookie bên thứ ba) chặn cookie phiên, nên cách rewrite ở trên ổn định hơn.

## Biến môi trường (Render)
| Biến | Ý nghĩa |
|---|---|
| `NOMINATIM_EMAIL` | email liên hệ bắt buộc của dịch vụ bản đồ OSM |
| `ACCESS_CODE` | (tuỳ chọn) mã truy cập chung |
| `SECURE_COOKIE=true` | đã bật sẵn (HTTPS) |
| `SERVE_FRONTEND=0` | backend chỉ làm API; đặt `1` nếu muốn Render phục vụ luôn giao diện |
| `MAX_JOBS`, `MAX_FB_BROWSERS` | số lượt quét/Chromium chạy cùng lúc (gói 2 GB: để 1) |
| `TIMTRO_PDF=reportlab` | PDF bản nhẹ, không cần Chromium (dùng cho gói Free) |
| `FRONTEND_ORIGIN`, `COOKIE_SAMESITE` | chỉ cho chế độ gọi thẳng |
| `OVERPASS_URLS` | (tuỳ chọn) danh sách máy chủ Overpass cách nhau dấu phẩy, nếu mặc định bị chặn/chậm |

## Nguồn dữ liệu
Mặc định quét các web tin đăng công khai (phongtro.vn, muaban.net, Nhà Tốt, guland.vn...) — **không cần đăng nhập**. Ô "Dán bài Facebook / tin bạn tự thấy" cho phép đưa thêm bài bạn tự chép; Facebook tự động là tuỳ chọn, mặc định tắt.
Kết quả tìm vị trí được lưu cache trong `/data/geo_cache.json` (ổ đĩa bền), nên tìm lại cùng khu vực gần như tức thì.

## Lưu ý Facebook
Quét Facebook tự động trái điều khoản của Facebook. Máy chủ Render ở Singapore có IP khác máy bạn nên Facebook có thể đòi đăng nhập lại/checkpoint: dùng tài khoản phụ và bấm **Kiểm tra và chẩn đoán** trong hộp thoại kết nối.

## PDF
PDF được in bằng Chromium trong ảnh Docker nên giống hệt báo cáo HTML. Nếu máy không có Chromium (chạy local không cài Playwright), hệ thống tự dùng bản PDF đơn giản hơn (reportlab). Đặt `TIMTRO_CHROMIUM_PATH` để chỉ định Chrome/Chromium có sẵn.
