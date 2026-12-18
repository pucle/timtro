# Tìm Trọ – bản web (toàn quốc)

Gõ tên trường/địa điểm → định vị trên bản đồ → chọn bán kính, ngân sách, tiện ích → tool quét **nhiều web tin đăng + Facebook**,
**lọc trùng theo thời gian thực**, quét một *vùng chứa lớn hơn* số bạn cần rồi **chọn đúng N tin tốt nhất** → báo cáo HTML (1 file, chia sẻ bằng link), PDF, CSV, ZIP.

Không có tài khoản website. Muốn quét Facebook thì kết nối Facebook (nên dùng **tài khoản phụ/clone**); web tin đăng thì không cần đăng nhập gì.

## 1. Chạy thử trên máy (Windows)
1. Cài Python 3.11+ (tick *Add Python to PATH*).
2. Bấm đúp `chay_web.bat` (lần đầu tự cài thư viện + Chromium), trình duyệt mở `http://127.0.0.1:8000`.

Linux/macOS: `pip install -r requirements.txt && python -m playwright install chromium && python -m uvicorn server.main:app --port 8000`

## 2. Triển khai
- **Vercel (frontend) + Render (backend): xem `DEPLOY.md`** (có `render.yaml`, `frontend/vercel.json`).
- Hoặc một máy chủ duy nhất (VPS + Docker), như dưới đây. Giao diện nằm trong thư mục `frontend/` và được backend phục vụ.

### VPS + Docker
```bash
git clone <repo>  &&  cd timtro            # hoặc giải nén thư mục này lên VPS
cp .env.example .env && nano .env          # điền NOMINATIM_EMAIL, (tuỳ chọn) ACCESS_CODE ...
docker compose up -d --build               # chạy tại cổng 8000
```
HTTPS (bắt buộc nếu cho người khác dùng vì có cookie Facebook): trỏ tên miền về VPS, đặt `DOMAIN=ten-mien-cua-ban.com` và `SECURE_COOKIE=true` trong `.env`, rồi
`docker compose --profile https up -d` (Caddy tự lấy chứng chỉ). Nên sửa cổng app thành `127.0.0.1:8000:8000` khi dùng Caddy.

Gợi ý: chọn VPS đặt tại Việt Nam/Đông Nam Á — Facebook ít báo "đăng nhập lạ" hơn so với IP nước ngoài. Dữ liệu nằm ở thư mục `data/` (phiên, báo cáo) — nhớ sao lưu/giới hạn quyền.
Các nền tảng PaaS (Render/Railway/Fly…) chạy được nếu cho phép Docker, ≥ 1 GB RAM và ổ đĩa lưu trữ; Chromium của Facebook ngốn ~300–500 MB mỗi lượt.

## 3. Kết nối Facebook (không nhập mật khẩu vào web)
> 📖 **Hướng dẫn chi tiết từng bước cho Windows / macOS / Linux và từng trình duyệt (Chrome, Edge, Brave, Cốc Cốc, Opera, Firefox): mở `<địa chỉ trang>/huong-dan`** (cũng có bản tóm tắt `extension/HUONG_DAN.txt` nằm trong file tiện ích).

Trang web chỉ nhận **cookie phiên** (`c_user`, `xs`…), mã hóa bằng Fernet khi lưu, tự xóa sau `SESSION_TTL_DAYS` ngày, xóa ngay bằng nút "Xóa phiên Facebook".
- **Tiện ích Chrome** (thư mục `extension/`, tải ở `/extension.zip`): đăng nhập Facebook phụ trên Chrome → mở tiện ích → nhập địa chỉ trang + *mã kết nối* hiện trong cửa sổ "Kết nối Facebook" → Gửi.
- **Dán cookie JSON**: dùng tiện ích Cookie-Editor → Export JSON → dán vào ô.
Sau đó bấm **Kiểm tra & chẩn đoán**: tool mở Facebook bằng phiên đã lưu, thử tìm bài và **hiện ảnh chụp màn hình** những gì Facebook thực sự trả về (trang đăng nhập? checkpoint? trang trống? hay bài bình thường). Nếu Facebook yêu cầu xác minh (checkpoint) hoặc đăng xuất, hãy xác minh/đăng nhập lại rồi gửi cookie mới.
> ⚠ Đọc Facebook tự động trái điều khoản của Facebook và có thể làm tài khoản bị hạn chế. Chỉ dùng tài khoản phụ, tốc độ đã được giữ chậm và ngẫu nhiên.

## 4. Bản đồ & toàn quốc
- Ô tìm kiếm gợi ý địa điểm trên cả nước (Nominatim/OpenStreetMap mặc định; đổi sang **Goong** hoặc **Google** bằng `MAP_PROVIDER` + khóa API — khóa chỉ nằm ở máy chủ). Bản đồ là Leaflet; đổi nền bản đồ bằng `MAP_TILE_URL`.
- Nominatim công cộng giới hạn ~1 yêu cầu/giây và yêu cầu ghi email liên hệ: nếu nhiều người dùng, hãy tự dựng Nominatim (`NOMINATIM_URL`) hoặc dùng Goong/Google.
- Hà Nội dùng bảng phường mới (sau sắp xếp 2025, toạ độ phường là **xấp xỉ**); tỉnh/thành khác lấy phường/xã/quận/huyện và tên đường từ OpenStreetMap (Overpass).
- Facebook hoạt động mọi nơi (tìm theo tên trường + tên đường/khu quanh đó). Web tin đăng: đường dẫn phongtro.vn / muaban.net / guland.vn đã kiểm chứng với **Hà Nội**; tỉnh khác tool tự thử nhiều dạng đường dẫn và bỏ qua nếu không đọc được — hãy xem phần ghi chú cuối báo cáo.

## 5. "100 tin" nghĩa là gì?
- Đếm theo **tin duy nhất sau lọc trùng** (cùng phòng đăng nhiều nơi chỉ tính 1; khác số nhà/ngõ hoặc khác SĐT thì không gộp).
- Quét tới khi **vùng chứa** đủ (Nhanh = N, Cân bằng = 2N, Kỹ = 3N) hoặc hết nguồn/hết thời gian, rồi **chọn N tin điểm cao nhất**, đa dạng (mỗi SĐT tối đa 3 tin, mỗi địa chỉ tối đa 2).
- Mỗi nguồn bị giới hạn ~40% vùng chứa khi còn nguồn khác, để kết quả không bị một nguồn lấn át.

## 6. Điểm gợi ý được tính thế nào
Điểm = **độ phù hợp** (giá & giá/m² · gần tâm · độ mới · chất lượng phòng · tiện ích bạn chọn) điều chỉnh nhẹ theo **độ tin cậy** của tin (có SĐT/địa chỉ/ảnh/diện tích/điện nước…), trừ điểm khi có dấu hiệu xấu.
- Tiện ích **không được nhắc = chưa rõ** (điểm thấp hơn "có", cao hơn "không có"); **Bắt buộc**: loại tin ghi rõ là không có, trừ điểm tin không nhắc.
- Dấu hiệu xấu: phòng cũ/xuống cấp/ẩm/chật/ồn, ngõ nhỏ, vệ sinh chung, ở chung chủ, đòi cọc trước khi xem, giá thấp bất thường, tin quá cũ. Bài đã "hết phòng/đã cho thuê" bị loại.
- Chỉ là **gợi ý theo chữ trong tin** (tool không xem được ảnh). Luôn xem phòng trực tiếp trước khi đặt cọc.

## 7. Lịch sự với các web
Đọc chậm (≥ 2 giây/yêu cầu/host), tuân thủ `robots.txt`, giới hạn số trang, **không vượt captcha/chặn bot** (nguồn bị chặn sẽ được báo và bỏ qua; batdongsan.com.vn thường chặn). Thêm web mới: khai báo một mục trong `SITES` (`nguon_web.py`): hàm tạo URL + regex link tin.

## 8. Biến môi trường chính
Xem `.env.example`. Giới hạn dùng chung: `MAX_JOBS`, `MAX_FB_BROWSERS`, `MAX_JOBS_PER_HOUR`, `MAX_BAI_LIMIT`, `MAX_MINUTES_LIMIT`; `ACCESS_CODE` (tuỳ chọn) để chặn người lạ dùng tài nguyên máy chủ.

## 9. Chưa kiểm chứng ngoài đời thực
Đã kiểm thử tự động (trình duyệt/HTTP giả lập): quét xen kẽ nhiều nguồn, gộp trùng, dừng khi đủ N, chọn top-N, API, mã hóa cookie, giao diện. **Chưa chạy được** trên: Facebook thật, các web thật từ máy chủ của bạn, khóa Goong/Google thật, Docker build, tiện ích Chrome. Nếu gặp lỗi, đính kèm `data/reports/<id>/bi_loai.csv` và dòng nhật ký.

## 10. Xử lý sự cố
**Bản đồ báo "no access / Access blocked".** Máy chủ ảnh nền OpenStreetMap từ chối yêu cầu không có `Referer` (bản trước đây vô tình gửi `Referrer-Policy: no-referrer` — đã sửa). Giờ trang web gửi Referer đúng, và nếu một nguồn ảnh nền vẫn bị chặn thì tự chuyển sang nguồn dự phòng (CARTO). Báo cáo HTML mở từ file (`file://`) không có Referer nên ưu tiên nguồn dự phòng. Triển khai nhiều người dùng: nên dùng nhà cung cấp ảnh nền có khóa (`MAP_TILE_URL`, `MAP_TILE_FALLBACKS`), vì máy chủ công cộng của OSM/CARTO có giới hạn sử dụng.

**Chọn khu vực ở tỉnh khác không ra phường/quận.** Hà Nội dùng bảng phường mới; nơi khác tool hỏi OpenStreetMap "điểm này thuộc đơn vị hành chính nào" cho một lưới điểm quanh tâm (nhẹ hơn truy vấn ranh giới cũ), dự phòng bằng Nominatim, và cho phép **sửa tay tỉnh/quận/phường** ngay trên trang ("Nhận diện chưa đúng?"). Dữ liệu OSM có thể chưa cập nhật sau đợt sắp xếp đơn vị hành chính 2025 — khi đó sửa tay là nhanh nhất. Nếu không xác định được tỉnh/thành, các web tin đăng bị bỏ qua (Facebook vẫn quét theo tên địa điểm).

**Kết nối Facebook xong nhưng quét ra 0 bài.** Từ bản này:
1. Trước khi quét, tool *thăm dò* Facebook; nếu thấy trang đăng nhập/checkpoint/chặn thì dừng nguồn Facebook và báo **lý do rõ ràng** (thay vì "đang làm việc" mà không có gì).
2. Nếu thấy trang nhưng 0 bài, tool lưu **ảnh chụp màn hình** (xem ở cuối kết quả và trong ZIP) và ghi trạng thái trang vào nhật ký (`mã=login/checkpoint/empty…`).
3. Trình duyệt ẩn dùng chế độ "new headless" + che dấu hiệu tự động hóa, đọc được cả giao diện Facebook không dùng `role="article"`.
Nguyên nhân thường gặp: Facebook gắn phiên với thiết bị/IP nên máy chủ khác nơi bạn đăng nhập bị bắt đăng nhập lại (VPS ở Việt Nam, hoặc chạy ngay trên máy bạn bằng `chay_web.bat`, sẽ ổn hơn); tài khoản phụ chưa tham gia nhóm nào; tài khoản đang bị checkpoint. Nếu vẫn 0 bài, gửi mình **ảnh chẩn đoán + dòng nhật ký "Chẩn đoán FB"** để chỉnh tiếp.
