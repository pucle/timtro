// Service Worker tối giản (PWA tùy chọn): NETWORK-FIRST cho shell tĩnh để sau mỗi lần deploy luôn nhận bản mới ngay,
// chỉ fallback sang cache khi mất mạng/offline. Tuyệt đối không cache /api/ hay /r/.
const CACHE = 'timtro-shell-v2';
const SHELL = ['/', '/index.html', '/assets/style.css', '/assets/config.js', '/assets/app.js', '/assets/saved.js', '/favicon.svg', '/manifest.webmanifest'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET') return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/r/')) return;
  if (url.origin !== location.origin) return;
  // Network-first: ưu tiên bản mới nhất từ mạng; lỗi mạng mới trả bản cache offline.
  event.respondWith(
    fetch(event.request, { cache: 'no-cache' }).then(resp => {
      if (resp && resp.ok) {
        const clone = resp.clone();
        caches.open(CACHE).then(c => c.put(event.request, clone)).catch(() => {});
      }
      return resp;
    }).catch(() => caches.match(event.request).then(hit => hit || (event.request.mode === 'navigate' ? caches.match('/') : Response.error())))
  );
});
