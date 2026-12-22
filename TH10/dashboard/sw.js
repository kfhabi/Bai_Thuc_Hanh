'use strict';

const CACHE_PREFIX = 'th10-greenhouse-shell-';
const CACHE_NAME = CACHE_PREFIX + 'v6';
const APP_SHELL = [
  '/mobile.html',
  '/mobile.js',
  '/login.html',
  '/',
  '/dashboard.js',
  '/manifest.webmanifest',
  '/icon.svg'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k.startsWith(CACHE_PREFIX) && k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  // Xác thực phiên, số đo, dữ liệu tài khoản và mọi lệnh điều khiển luôn đi qua máy chủ.
  if (event.request.method !== 'GET' || url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() =>
        new Response(JSON.stringify({ error: 'network_offline', reason: 'api_no_response' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }
        })
      )
    );
    return;
  }

  if (!APP_SHELL.includes(url.pathname)) return;

  event.respondWith(
    fetch(event.request)
      .then(response => {
        if (response.ok) {
          const clone = response.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(url.pathname, clone)).catch(() => {});
        }
        return response;
      })
      .catch(() => caches.match(url.pathname))
  );
});
