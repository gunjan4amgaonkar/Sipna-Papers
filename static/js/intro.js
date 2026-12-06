/* Opening of the Browse (home) page, the way the page appears in the reference video:
   the logo glows in the middle of a dark screen, flies up to its place in the header, and a circle grows out of
   it and uncovers the page, which sharpens into view behind it (the CSS in midnight.css waits for the circle).
   About 1.8 seconds. Plays the first time the home page opens in a visit (each time the app is opened).
   One tap anywhere (or Esc / Enter / Space) skips it. Colours are the site's own Midnight colours. */
(function () {
  "use strict";
  var body = document.body, root = document.documentElement;
  if (!body || !body.classList.contains("page-home")) return;          // the home page only
  if (/[?&](awake|new)=/.test(location.search)) return;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var KEY = "sp_opened";
  try {
    if (sessionStorage.getItem(KEY)) return;                          // already played in this visit
    sessionStorage.setItem(KEY, "1");
  } catch (e) { return; }

  // The page waits (blurred and faint) under the opening; it starts sharpening when the circle starts to grow.
  root.classList.add("sp-opening");
  var released = false;
  function release() {
    if (released) return;
    released = true;
    root.classList.remove("sp-opening");
    try { window.dispatchEvent(new Event("sp-reveal")); } catch (e) {}
  }
  setTimeout(release, 4000);                                           // whatever happens, never leave the page waiting

  var TOTAL = 1800, IN = 380, PULSE0 = 380, PULSE = 320, FLY0 = 700, FLY = 380, OPEN0 = 1000, OPEN = 780;
  var BG = "#05070c";

  var cv = document.createElement("canvas");
  cv.setAttribute("aria-hidden", "true");
  var s = cv.style;
  s.position = "fixed"; s.left = "0"; s.top = "0"; s.width = "100%"; s.height = "100%";
  s.zIndex = "2147483647"; s.touchAction = "none"; s.cursor = "pointer"; s.background = BG;
  body.appendChild(cv);
  var prevOverflow = root.style.overflow;
  root.style.overflow = "hidden";
  var ctx = cv.getContext("2d"), W = 0, H = 0, dpr = 1;
  if (!ctx) { cv.parentNode.removeChild(cv); root.style.overflow = prevOverflow; release(); return; }
  function size() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth; H = window.innerHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  size();
  window.addEventListener("resize", size);

  var logo = new Image();
  logo.src = "/static/icons/logo.svg?v=3";

  // where the logo lands: the logo in the header (it is sticky, so it is at the top of the screen)
  var target = null;
  function findTarget() {
    var el = document.querySelector(".top .brand .logo"), r = el && el.getBoundingClientRect();
    if (r && r.width > 0 && r.bottom > 0 && r.top < H) target = { x: r.left + r.width / 2, y: r.top + r.height / 2, d: r.width };
    else target = { x: 36, y: 36, d: 38 };
  }

  function clamp(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function easeOut(x) { return 1 - Math.pow(1 - x, 3); }
  function easeInOut(x) { return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
  function back(x) { var c = 1.7; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); }
  function lerp(a, b, k) { return a + (b - a) * k; }

  function roundRect(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y); ctx.closePath();
  }
  function drawLogo(x, y, d, alpha, glow) {
    ctx.save();
    ctx.globalAlpha = alpha;
    if (glow > 0) { ctx.shadowColor = "rgba(124,92,255,0.9)"; ctx.shadowBlur = glow; }
    if (logo.complete && logo.naturalWidth) {
      ctx.drawImage(logo, x - d / 2, y - d / 2, d, d);
    } else {
      var g = ctx.createLinearGradient(x - d / 2, y - d / 2, x + d / 2, y + d / 2);
      g.addColorStop(0, "#5B3DF5"); g.addColorStop(0.55, "#A62FEA"); g.addColorStop(1, "#FF4F9A");
      ctx.fillStyle = g; roundRect(x - d / 2, y - d / 2, d, d, d * 0.23); ctx.fill();
    }
    ctx.restore();
  }

  // the logo's place and size at time t (it waits in the middle, then flies to the header)
  function place(t, cx, cy, d0) {
    var f = easeInOut(clamp((t - FLY0) / FLY));
    var x = lerp(cx, target.x, f), y = lerp(cy, target.y, f) - Math.sin(f * Math.PI) * 18;   // a slight arc on the way up
    return { x: x, y: y, d: lerp(d0, target.d, f), f: f };
  }

  var t0 = 0, done = false, word = "Sipna Papers", measured = false;

  function frame(now) {
    if (done) return;
    if (!t0) { t0 = now; findTarget(); cv.style.background = "transparent"; }   // the dark colour only covers the page until the first drawing
    var t = now - t0, cx = W / 2, cy = H / 2 - 12;
    var d0 = Math.max(56, Math.min(88, Math.min(W, H) * 0.17));
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = BG;
    ctx.fillRect(0, 0, W, H);

    // the soft glow in the middle of the dark screen
    var big = Math.hypot(W, H) * 0.55;
    var gr = ctx.createRadialGradient(cx, cy, 0, cx, cy, big);
    gr.addColorStop(0, "rgba(124,92,255,0.26)");
    gr.addColorStop(0.45, "rgba(99,102,241,0.10)");
    gr.addColorStop(1, "rgba(5,7,12,0)");
    ctx.fillStyle = gr; ctx.fillRect(0, 0, W, H);

    if (!measured && t > FLY0 - 120) { measured = true; findTarget(); }   // measure again once the header and fonts are surely in
    var a = clamp(t / IN), p = place(t, cx, cy, d0);
    var pulse = clamp((t - PULSE0) / PULSE);

    // the name under the logo, gone before the logo flies
    var na = easeOut(a) * (1 - clamp((t - (FLY0 - 120)) / 200));
    if (na > 0) {
      var fs = Math.max(13, Math.min(16, W * 0.04));
      ctx.save();
      ctx.globalAlpha = na * 0.78;
      ctx.font = "600 " + fs + "px Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.fillStyle = "#e7e9ff";
      ctx.fillText(word, cx, cy + d0 / 2 + 16 + (1 - easeOut(a)) * 8);
      ctx.restore();
    }

    // the circle that uncovers the page grows out of the header logo
    var o = clamp((t - OPEN0) / OPEN), r = 0;
    if (o > 0) {
      release();
      var maxR = Math.hypot(Math.max(target.x, W - target.x), Math.max(target.y, H - target.y)) + 6;
      r = easeInOut(o) * maxR;
      ctx.globalCompositeOperation = "destination-out";
      ctx.fillStyle = "#000";                                            // fully opaque, so the hole is fully clear
      ctx.beginPath(); ctx.arc(target.x, target.y, r, 0, 6.2832); ctx.fill();
      ctx.globalCompositeOperation = "source-over";
      // a thin glowing edge, so the circle shows in the dark theme too
      var ring = ctx.createLinearGradient(target.x - r, target.y - r, target.x + r, target.y + r);
      ring.addColorStop(0, "rgba(124,92,255,1)"); ring.addColorStop(0.5, "rgba(255,79,163,1)"); ring.addColorStop(1, "rgba(25,211,255,1)");
      ctx.save();
      ctx.globalAlpha = 0.85 * (1 - o * 0.7);
      ctx.strokeStyle = ring; ctx.lineWidth = 2;
      ctx.shadowColor = "rgba(124,92,255,0.8)"; ctx.shadowBlur = 16;
      ctx.beginPath(); ctx.arc(target.x, target.y, r, 0, 6.2832); ctx.stroke();
      ctx.restore();
    }

    // the logo: pops in, breathes once with a halo, then flies to the header with a short trail
    if (r < target.d * 0.75) {
      if (pulse > 0 && pulse < 1) {
        ctx.save();
        ctx.globalAlpha = (1 - pulse) * 0.55;
        ctx.strokeStyle = "#a18bff"; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(cx, cy, d0 * 0.62 + easeOut(pulse) * d0 * 1.1, 0, 6.2832); ctx.stroke();
        ctx.restore();
      }
      var breathe = 1 + Math.sin(pulse * Math.PI) * 0.09;
      var scale = t < IN ? back(a) : breathe;
      if (p.f > 0 && p.f < 1) {
        for (var k = 2; k >= 1; k--) {
          var q = place(t - k * 22, cx, cy, d0);
          drawLogo(q.x, q.y, q.d, 0.1 * (3 - k) * Math.sin(p.f * Math.PI), 0);   // a faint trail, strongest mid-flight
        }
      }
      drawLogo(p.x, p.y, p.d * scale, Math.min(1, a * 1.6), 40 * (1 - p.f) + 4);
    }

    if (t >= TOTAL) return end();
    requestAnimationFrame(frame);
  }

  // how = undefined (played to the end), "tap" (finger or mouse) or "now" (keyboard, old browsers)
  function end(how) {
    if (done) return;
    done = true;
    release();
    window.removeEventListener("resize", size);
    window.removeEventListener("keydown", onKey, true);
    root.style.overflow = prevOverflow;
    if (how === "tap") swallow(cv);
    else if (cv.parentNode) cv.parentNode.removeChild(cv);
    try { window.dispatchEvent(new Event("sp-intro-end")); } catch (e) {}
  }
  // The skipping tap must not also open whatever sits under the finger: the canvas turns invisible at once
  // and stays only until that tap is over, then it is removed.
  function swallow(el) {
    var gone = false;
    function drop() { if (gone) return; gone = true; if (el.parentNode) el.parentNode.removeChild(el); }
    el.style.opacity = "0";
    el.addEventListener("click", drop);
    el.addEventListener("pointerup", function () { setTimeout(drop, 60); });
    el.addEventListener("pointercancel", function () { setTimeout(drop, 60); });
    setTimeout(drop, 2500);
  }
  function onKey(e) {
    if (e.key === "Escape" || e.key === "Enter" || e.key === " ") { e.preventDefault(); end("now"); }
  }
  cv.addEventListener("pointerdown", function (e) { if (e.cancelable) e.preventDefault(); end("tap"); });
  cv.addEventListener("click", function () { end("now"); });             // browsers without pointer events
  window.addEventListener("keydown", onKey, true);
  setTimeout(function () { end(); }, TOTAL + 600);
  requestAnimationFrame(frame);
})();
