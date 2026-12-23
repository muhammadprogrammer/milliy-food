self.addEventListener('install', (e) => {
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  self.clients.claim();
});
self.addEventListener('fetch', (e) => {
  // Network-first for API, cache-first could be added later
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
