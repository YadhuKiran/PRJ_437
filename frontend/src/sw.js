const CACHE_NAME = 'safereport-pwa-v1';
const PRECACHE_URLS = [
  '/',
  '/index.html',
  '/assets/index-BzNmcgtU.css',
  '/assets/index-DkmgGeLu.js',
  '/favicon.svg',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_URLS);
    })
  );
});

self.addEventListener('fetch', (event) => {
  // Only serve cached responses for same-origin GET requests;
  // never serve cached narratives or contact details.
  if (event.request.method !== 'GET' || event.request.url.startsWith('http')) {
    return;
  }
  event.respondWith(
    caches.match(event.request).then((cached) => {
      return cached || fetch(event.request);
    })
  );
});
