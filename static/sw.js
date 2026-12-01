// Keeps the app installable and the look instant on repeat visits.
// Pages and papers are never cached, so students always see the newest papers.
const CACHE = "sipna-papers-v34";
const ASSETS = ["/static/css/app.css?v=21", "/static/js/app.js?v=26", "/static/js/theme.js?v=1", "/static/icons/icon-192.png", "/offline"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
    return;
  }
  if (req.mode === "navigate" && !url.pathname.startsWith("/paper/") && !url.pathname.startsWith("/admin")) {
    event.respondWith(fetch(req).catch(() => caches.match("/offline")));
  }
});
