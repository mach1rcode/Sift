// Sift service worker: app shell cache-first, data network-first (offline fallback)
const CACHE = 'sift-v1';
const SHELL = ['./', './index.html', './manifest.json', './icons/icon-192.png', './icons/icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  // Large downloads: always network
  if (url.pathname.endsWith('.db') || url.pathname.endsWith('.csv')) return;
  // Data and the page itself: network first, cache fallback (works offline with the last data)
  if (url.pathname.includes('/data/') || e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
      return res;
    }).catch(() => caches.match(e.request, {ignoreSearch: true})));
    return;
  }
  if (url.hostname.includes('fonts.g')) {
    e.respondWith(caches.match(e.request).then(c => c || fetch(e.request).then(res => {
      const copy = res.clone(); caches.open(CACHE).then(cc => cc.put(e.request, copy)); return res;
    })).catch(() => new Response('')));
    return;
  }
  e.respondWith(caches.match(e.request).then(c => c || fetch(e.request)));
});
