/* Neural network behind every page except home: glowing dots in the app's colours, joined by thin lines, with small
   signals travelling along them. Dots drift toward a finger or the mouse.
   Kind to phones: fewer dots on small or slow devices and with Data Saver, paused while the page is hidden,
   and a still picture (no movement) for people who ask for reduced motion. */
(function () {
  "use strict";
  if (!window.requestAnimationFrame || !document.createElement("canvas").getContext) return;
  var cv = document.createElement("canvas");
  cv.className = "net";
  cv.setAttribute("aria-hidden", "true");
  var ctx = cv.getContext("2d");
  if (!ctx) return;

  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var conn = navigator.connection || {};
  var weak = (navigator.deviceMemory && navigator.deviceMemory <= 2) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4) || conn.saveData;
  var DARK = ["124,92,255", "25,211,255", "255,79,163", "184,255,92", "167,139,250"];
  var LIGHT = ["91,61,240", "8,145,196", "224,35,138", "17,128,76", "124,92,255"];
  var W = 0, H = 0, dpr = 1, pts = [], sig = [], last = 0, raf = 0, colours = DARK, alpha = 1;
  var mouse = { x: -999, y: -999 };
  var R = 100;

  function light() {
    var t = document.documentElement.getAttribute("data-theme");
    if (t) return t === "light";
    return window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches;
  }
  function theme() {
    colours = light() ? LIGHT : DARK;
    alpha = light() ? 0.8 : 1;
    for (var i = 0; i < pts.length; i++) pts[i].c = colours[i % colours.length];
  }
  function size() {
    dpr = Math.min(1.5, window.devicePixelRatio || 1);
    W = window.innerWidth; H = window.innerHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var want = Math.max(18, Math.min(weak ? 38 : 70, Math.round(W * H / (weak ? 16000 : 10500))));
    while (pts.length < want) pts.push(dot());
    if (pts.length > want) pts.length = want;
    for (var i = 0; i < pts.length; i++) { pts[i].x = Math.min(pts[i].x, W); pts[i].y = Math.min(pts[i].y, H); }
  }
  function dot() {
    return { x: Math.random() * (W || 400), y: Math.random() * (H || 800), vx: (Math.random() - 0.5) * 0.4, vy: (Math.random() - 0.5) * 0.4,
             c: colours[pts.length % colours.length], r: 1.2 + Math.random() * 1.8 };
  }

  function draw(now, still) {
    ctx.clearRect(0, 0, W, H);
    var i, j, p;
    if (!still) {
      for (i = 0; i < pts.length; i++) {
        p = pts[i];
        var dx = mouse.x - p.x, dy = mouse.y - p.y, dm = Math.hypot(dx, dy);
        if (dm < 140 && dm > 0) { p.vx += dx / dm * 0.035; p.vy += dy / dm * 0.035; }
        p.vx *= 0.99; p.vy *= 0.99;
        if (Math.abs(p.vx) < 0.07) p.vx += (Math.random() - 0.5) * 0.045;
        if (Math.abs(p.vy) < 0.07) p.vy += (Math.random() - 0.5) * 0.045;
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0 || p.x > W) p.vx *= -1;
        if (p.y < 0 || p.y > H) p.vy *= -1;
      }
    }
    for (i = 0; i < pts.length; i++) for (j = i + 1; j < pts.length; j++) {
      var a = pts[i], b = pts[j], d = Math.hypot(a.x - b.x, a.y - b.y);
      if (d < R) {
        var g = ctx.createLinearGradient(a.x, a.y, b.x, b.y), al = (1 - d / R) * 0.45 * alpha;
        g.addColorStop(0, "rgba(" + a.c + "," + al + ")"); g.addColorStop(1, "rgba(" + b.c + "," + al + ")");
        ctx.strokeStyle = g; ctx.lineWidth = 0.9;
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        if (!still && now - last > 170 && Math.random() < 0.004 && sig.length < 8) { sig.push({ a: a, b: b, k: 0, c: a.c }); last = now; }
      }
    }
    for (i = sig.length - 1; i >= 0; i--) {
      var s = sig[i]; s.k += 0.025;
      if (s.k >= 1) { sig.splice(i, 1); continue; }
      var x = s.a.x + (s.b.x - s.a.x) * s.k, y = s.a.y + (s.b.y - s.a.y) * s.k, rg = ctx.createRadialGradient(x, y, 0, x, y, 10);
      rg.addColorStop(0, "rgba(255,255,255," + 0.95 * alpha + ")"); rg.addColorStop(0.3, "rgba(" + s.c + "," + 0.8 * alpha + ")"); rg.addColorStop(1, "rgba(" + s.c + ",0)");
      ctx.fillStyle = rg; ctx.beginPath(); ctx.arc(x, y, 10, 0, 6.2832); ctx.fill();
    }
    for (i = 0; i < pts.length; i++) {
      p = pts[i];
      ctx.fillStyle = "rgba(" + p.c + "," + 0.18 * alpha + ")"; ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 3.2, 0, 6.2832); ctx.fill();
      ctx.fillStyle = "rgba(" + p.c + "," + 0.95 * alpha + ")"; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.2832); ctx.fill();
    }
  }
  function loop(now) {
    draw(now, false);
    raf = requestAnimationFrame(loop);
  }
  function start() { if (!raf && !reduce && !document.hidden) raf = requestAnimationFrame(loop); }
  function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; }

  function boot() {
    if (document.body.classList.contains("page-home")) return;   // the home page has its own soft glow instead
    var aurora = document.querySelector(".aurora");
    if (aurora && aurora.parentNode) aurora.parentNode.insertBefore(cv, aurora.nextSibling);
    else document.body.insertBefore(cv, document.body.firstChild);
    theme(); size();
    if (reduce) { draw(0, true); } else start();
    var t = 0;
    window.addEventListener("resize", function () { clearTimeout(t); t = setTimeout(function () { size(); if (reduce) draw(0, true); }, 150); });
    window.addEventListener("pointermove", function (e) { mouse.x = e.clientX; mouse.y = e.clientY; }, { passive: true });
    window.addEventListener("pointerleave", function () { mouse.x = mouse.y = -999; });
    document.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") { mouse.x = mouse.y = -999; } }, { passive: true });
    document.addEventListener("visibilitychange", function () { if (document.hidden) stop(); else start(); });
    if (window.MutationObserver) {      // the theme switch changes data-theme on <html>
      new MutationObserver(function () { theme(); if (reduce) draw(0, true); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
  }
  if (document.body) boot(); else document.addEventListener("DOMContentLoaded", boot);
})();
