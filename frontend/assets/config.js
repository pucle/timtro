/* Cấu hình kết nối tới backend. Sửa file này sau khi deploy backend lên Render.
 *
 * API_BASE     : "" (khuyên dùng) = gọi /api/... cùng tên miền với trang web; Vercel sẽ chuyển tiếp sang Render
 *                (xem vercel.json) nên cookie phiên là cookie "cùng trang", không bị trình duyệt chặn.
 *                Nếu muốn gọi thẳng Render: đặt "https://ten-dich-vu.onrender.com" (và đặt FRONTEND_ORIGIN, COOKIE_SAMESITE=none ở Render).
 * BACKEND_URL  : (KHÔNG cần điền khi dùng Vercel: middleware chuyển tiếp /r và /extension.zip cùng tên miền.)
 *                  địa chỉ công khai của backend trên Render. Dùng cho link báo cáo, tải tiện ích, và ô "Địa chỉ" khi kết nối Facebook.
 *                Để trống khi chạy local (cùng một địa chỉ).
 */
window.TIMTRO_CONFIG = {
  API_BASE: "",
  BACKEND_URL: "https://timtro-api.onrender.com/"
};
