// Keeps the app installable and the look instant on repeat visits.
// Pages and papers are never cached, so students always see the newest papers.
const CACHE = "sipna-papers-v86";
const ASSETS = ["/static/waking.html?v=2", "/static/css/waking.css?v=1", "/static/js/waking.js?v=1", "/static/icons/logo.svg?v=3", "/static/css/app.css?v=36", "/static/js/app.js?v=51", "/static/js/theme.js?v=1", "/static/js/suggest.js?v=4", "/static/css/midnight.css?v=1", "/static/fonts/inter-400.woff", "/static/fonts/inter-600.woff", "/static/fonts/inter-700.woff", "/static/fonts/inter-display-800.woff", "/static/js/net.js?v=2", "/static/js/touch.js?v=2", "/static/js/intro.js?v=7", "/static/js/stamp.js?v=8", "/static/js/compress-to-kb.js?v=1", "/static/js/jb2.js?v=1", "/static/js/install.js?v=2", "/static/icons/icon-192.png?v=3", "/offline"];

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
    // The free server sleeps when nobody uses it and can take a while to start. If the page has not come within
    // 3 seconds, show the "waking up" screen right away; it opens the real page as soon as the server answers.
    if (url.searchParams.has("awake")) {
      event.respondWith(fetch(req).catch(() => caches.match("/offline")));
      return;
    }
    event.respondWith(new Promise((resolve) => {
      let settled = false;
      const timer = setTimeout(() => {
        if (settled) return;
        caches.match("/static/waking.html?v=2").then((page) => { if (page && !settled) { settled = true; resolve(page); } });
      }, 3000);
      fetch(req).then((res) => { if (!settled) { settled = true; clearTimeout(timer); resolve(res); } },
        () => { if (!settled) { settled = true; clearTimeout(timer); caches.match("/offline").then(resolve); } });
    }));
  }
});
