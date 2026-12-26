// Service Worker tối giản (PWA tùy chọn): chỉ cache shell tĩnh để mở nhanh & dùng offline danh sách đã lưu + ô dán bài.
const CACHE = 'timtro-shell-v1';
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
  event.respondWith(
    caches.match(event.request).then(hit => hit || fetch(event.request).then(resp => {
      if (resp && resp.ok) {
        const clone = resp.clone();
        caches.open(CACHE).then(c => c.put(event.request, clone)).catch(() => {});
      }
      return resp;
    }).catch(() => caches.match('/')))
  );
});
