# Mô tả Store & Chính sách Riêng tư — Tìm Trọ Extension (v2.0, Manifest V3)

## Mô tả ngắn (Edge Add-ons / Firefox Add-ons — miễn phí 0 đồng)
**Tìm Trọ – Lấy chữ đang chọn** là tiện ích tùy chọn đi kèm web tool Tìm Trọ miễn phí. Khi bạn chủ động bấm biểu tượng tiện ích, công cụ chỉ đọc đoạn văn bản bạn đang **bôi đen** trên tab hiện tại, hiển thị ô **xem trước để chỉnh sửa**, rồi sao chép vào clipboard để bạn dán vào mục **Đã lưu** của Tìm Trọ.

## Mô tả chi tiết
- **Quyền tối thiểu:** chỉ xin `activeTab` và `scripting`. Không xin quyền đọc mọi trang web.
- **Không đọc dữ liệu nhạy cảm:** không đọc cookie, mật khẩu, lịch sử duyệt web hay tin nhắn riêng.
- **Không tự động hóa:** không tự cuộn trang, không tự bấm nút, không tự đăng bài, không tải mã từ xa.
- **Minh bạch:** chỉ chạy đúng lúc người dùng bấm; luôn có bước xem trước & chỉnh sửa trước khi sao chép.
- **Chi phí:** hoàn toàn miễn phí, không quảng cáo, không theo dõi.
- **Lưu ý điều khoản trang đích:** hãy tuân thủ điều khoản sử dụng của website bạn đang mở (đặc biệt với Facebook/Meta, nền tảng cấm thu thập tự động kể cả khi đang đăng nhập).

## Chính sách Riêng tư (Privacy Policy)
*Cập nhật: 26/12/2026*

1. **Dữ liệu tiện ích truy cập:** chỉ đoạn văn bản bạn chủ động bôi đen và địa chỉ URL (`http`/`https`) của tab đang mở tại thời điểm bạn bấm nút **"Đọc chữ đang chọn"**.
2. **Cách xử lý & lưu trữ:** toàn bộ xử lý diễn ra **cục bộ ngay trong trình duyệt** của bạn. Tiện ích **không gửi dữ liệu tới bất kỳ máy chủ bên thứ ba hay máy chủ Tìm Trọ nào**, không lưu trữ lịch sử, không dùng analytics hay cookie theo dõi.
3. **Chia sẻ dữ liệu:** chúng tôi không thu thập, không bán và không chia sẻ bất kỳ dữ liệu cá nhân nào của bạn.
4. **Quyền kiểm soát:** bạn kiểm tra/sửa/xóa nội dung ngay trong ô xem trước trước khi sao chép. Gỡ cài đặt tiện ích bất cứ lúc nào để xóa hoàn toàn.
5. **Liên hệ / yêu cầu hỗ trợ:** qua mục Issues của kho mã nguồn công khai `https://github.com/pucle/timtro`.

## Hướng dẫn nộp miễn phí (chủ dự án tự thực hiện)
- **Microsoft Edge Add-ons** (0 USD): https://partner.microsoft.com/dashboard/microsoftedge
- **Firefox Add-ons (AMO)** (0 USD): https://addons.mozilla.org/developers/
- **Chrome / Brave / Cốc Cốc** (tránh phí 5 USD của Chrome Web Store): chia sẻ file `timtro-extension-v2.zip` kèm hướng dẫn *Load unpacked* trong `extension/HUONG_DAN.txt`.
