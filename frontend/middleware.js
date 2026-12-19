// Chuyển tiếp /api, /r (báo cáo) và /extension.zip sang backend (Render) theo biến môi trường BACKEND_URL của Vercel.
// Nhờ vậy KHÔNG phải sửa file nào khi triển khai/cập nhật: đặt BACKEND_URL một lần trong Vercel → Settings → Environment Variables.
import { rewrite } from '@vercel/edge';

export const config = { matcher: ['/api/:path*', '/r/:path*', '/extension.zip'] };

export default function middleware(request) {
  const backend = (process.env.BACKEND_URL || '').trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[^/]+/i.test(backend)) {
    return new Response(JSON.stringify({ detail: 'Vercel chưa có biến môi trường BACKEND_URL (địa chỉ backend trên Render, ví dụ https://timtro-api.onrender.com). Đặt biến rồi Redeploy.' }),
      { status: 503, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
  }
  const u = new URL(request.url);
  return rewrite(new URL(u.pathname + u.search, backend));
}
