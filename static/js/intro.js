/* Opening animation: 3 seconds, first visit only. Paper sheets spiral in, burst into the logo, iris opens to the app.
   One tap anywhere (or Esc / Enter / Space) skips the whole opening, the paper stamp after it included. */
(function () {
  "use strict";
  var KEY = "sp_intro_seen", LAST = "sp_last_visit", AWAY = 30 * 24 * 3600 * 1000;   // plays on the first visit, and again after 30 days away
  var now = Date.now(), seen = false, last = 0;
  try {
    seen = !!localStorage.getItem(KEY);
    last = parseInt(localStorage.getItem(LAST) || "0", 10) || 0;
    localStorage.setItem(LAST, String(now));            // every visit moves the "last seen" date forward
  } catch (e) { return; }
  if (seen && (!last || now - last < AWAY)) return;     // seen before and visited recently: no intro
  if (/[?&](awake|new)=/.test(location.search)) return;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  try { localStorage.setItem(KEY, "1"); localStorage.removeItem("sp_stamp_seen"); } catch (e) {}   // the stamp replays with the intro

  var TOTAL = 3000, FLY = 1200, BURST = 1150, LOGO0 = 1150, TXT0 = 1550, IRIS0 = 2350;
  var cv = document.createElement("canvas");
  cv.setAttribute("aria-hidden", "true");
  var s = cv.style;
  s.position = "fixed"; s.left = "0"; s.top = "0"; s.width = "100%"; s.height = "100%";
  s.zIndex = "2147483647"; s.touchAction = "none"; s.cursor = "pointer";
  (document.body || document.documentElement).appendChild(cv);
  var root = document.documentElement, prevOverflow = root.style.overflow;
  root.style.overflow = "hidden";
  var ctx = cv.getContext("2d"), W = 0, H = 0, dpr = 1;
  function size() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth; H = window.innerHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  size();
  window.addEventListener("resize", size);

  var logo = new Image();
  logo.width = 512; logo.height = 512;
  logo.src = "/static/icons/logo.svg?v=3";

  var COLORS = ["#7c5cff", "#ff4fa3", "#19d3ff", "#ffffff", "#ffc24d", "#b8ff5c"];
  var seed = 7;
  function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }
  var parts = [], N = 130, i;
  for (i = 0; i < N; i++) {
    parts.push({
      a: rnd() * Math.PI * 2, r: 0.55 + rnd() * 0.6, w: 10 + rnd() * 22, spin: (rnd() - 0.5) * 9,
      delay: rnd() * 0.38, swirl: 2.2 + rnd() * 1.6, c: COLORS[(rnd() * COLORS.length) | 0], rot: rnd() * 6.28
    });
  }

  function clamp(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function easeIn(x) { return x * x * x; }
  function easeOut(x) { return 1 - Math.pow(1 - x, 3); }
  function back(x) { var c = 1.9; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); }

  var word = "Sipna Papers", t0 = 0, done = false;

  function sheet(x, y, w, rot, color, alpha) {
    ctx.save();
    ctx.translate(x, y); ctx.rotate(rot); ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.fillRect(-w * 0.35, -w * 0.5, w * 0.7, w);
    ctx.globalAlpha = alpha * 0.55; ctx.fillStyle = "#07070f";
    ctx.fillRect(-w * 0.25, -w * 0.28, w * 0.5, w * 0.06);
    ctx.fillRect(-w * 0.25, -w * 0.12, w * 0.5, w * 0.06);
    ctx.restore();
  }

  function frame(now) {
    if (done) return;
    if (!t0) t0 = now;
    var t = now - t0, cx = W / 2, cy = H / 2 - 12;
    var maxR = Math.hypot(W, H) / 2;
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#07070f";
    ctx.fillRect(0, 0, W, H);

    var shake = t > BURST && t < BURST + 260 ? (1 - (t - BURST) / 260) * 7 : 0;
    ctx.save();
    if (shake) ctx.translate((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake);

    // glow behind the logo
    var g = clamp((t - BURST) / 500);
    if (g > 0) {
      var gr = ctx.createRadialGradient(cx, cy, 0, cx, cy, maxR * 0.5);
      gr.addColorStop(0, "rgba(124,92,255," + (0.45 * g) + ")");
      gr.addColorStop(0.5, "rgba(255,79,163," + (0.14 * g) + ")");
      gr.addColorStop(1, "rgba(7,7,15,0)");
      ctx.fillStyle = gr; ctx.fillRect(0, 0, W, H);
    }

    // sheets spiralling into the centre, with trails
    if (t < FLY + 80) {
      for (i = 0; i < N; i++) {
        var p = parts[i];
        var k = clamp((t / FLY - p.delay) / (1 - p.delay));
        if (k <= 0) continue;
        var e = easeIn(k), r = p.r * maxR * (1 - e), ang = p.a + (1 - e) * p.swirl;
        var x = cx + Math.cos(ang) * r, y = cy + Math.sin(ang) * r;
        var k2 = Math.max(0, k - 0.07), e2 = easeIn(k2), r2 = p.r * maxR * (1 - e2), a2 = p.a + (1 - e2) * p.swirl;
        ctx.globalAlpha = 0.35 * (1 - k * 0.5);
        ctx.strokeStyle = p.c; ctx.lineWidth = Math.max(1, p.w * 0.12);
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a2) * r2, cy + Math.sin(a2) * r2); ctx.lineTo(x, y); ctx.stroke();
        var sc = 0.4 + 0.9 * (1 - e * 0.8);
        sheet(x, y, p.w * sc, p.rot + p.spin * k, p.c, 1 - e * 0.35);
      }
    }

    // shockwave
    var sw = clamp((t - BURST) / 650);
    if (sw > 0 && sw < 1) {
      ctx.globalAlpha = (1 - sw) * 0.9;
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 10 * (1 - sw) + 1;
      ctx.beginPath(); ctx.arc(cx, cy, easeOut(sw) * maxR * 0.55, 0, 6.2832); ctx.stroke();
      ctx.globalAlpha = (1 - sw) * 0.6; ctx.strokeStyle = "#ff4fa3"; ctx.lineWidth = 4;
      ctx.beginPath(); ctx.arc(cx, cy, easeOut(sw) * maxR * 0.4, 0, 6.2832); ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // logo
    var ls = clamp((t - LOGO0) / 600);
    var box = Math.max(96, Math.min(180, Math.min(W, H) * 0.3));
    if (ls > 0) {
      var sc2 = back(ls) * (t > IRIS0 ? 1 + easeIn(clamp((t - IRIS0) / (TOTAL - IRIS0))) * 0.5 : 1);
      var d = box * sc2;
      ctx.save();
      ctx.translate(cx, cy); ctx.rotate((1 - easeOut(ls)) * -0.6);
      if (logo.complete && logo.naturalWidth) {
        ctx.shadowColor = "rgba(124,92,255,.8)"; ctx.shadowBlur = 40;
        ctx.drawImage(logo, -d / 2, -d / 2, d, d);
      } else {
        var fg = ctx.createLinearGradient(-d / 2, -d / 2, d / 2, d / 2);
        fg.addColorStop(0, "#5B3DF5"); fg.addColorStop(1, "#FF4F9A");
        ctx.fillStyle = fg; ctx.fillRect(-d / 2, -d / 2, d, d);
      }
      ctx.restore();
    }

    // name, letter by letter, with a short glitch as each lands
    var fs = Math.max(26, Math.min(48, W * 0.09));
    ctx.font = "800 " + fs + "px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
    ctx.textBaseline = "middle";
    var tw = ctx.measureText(word).width, x0 = cx - tw / 2, ty = cy + box / 2 + fs * 1.15, acc = 0;
    for (i = 0; i < word.length; i++) {
      var ch = word.charAt(i), cw = ctx.measureText(ch).width;
      var lk = clamp((t - TXT0 - i * 38) / 260);
      if (lk > 0 && ch !== " ") {
        var off = (1 - easeOut(lk)) * 46, gl = lk < 1 ? (Math.random() - 0.5) * 8 : 0;
        ctx.globalAlpha = lk;
        if (lk < 1) { ctx.fillStyle = "#19d3ff"; ctx.fillText(ch, x0 + acc + gl + 2, ty - off); ctx.fillStyle = "#ff4fa3"; ctx.fillText(ch, x0 + acc - gl - 2, ty - off); }
        ctx.fillStyle = "#f5f4ff"; ctx.fillText(ch, x0 + acc, ty - off);
      }
      acc += cw;
    }
    // name, letter by letter, with a short glitch as each lands
    var fs = Math.max(26, Math.min(48, W * 0.09));
    ctx.font = "800 " + fs + "px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
    ctx.textBaseline = "middle";
    var tw = ctx.measureText(word).width, x0 = cx - tw / 2, ty = cy + box / 2 + fs * 1.15, acc = 0;
    for (i = 0; i < word.length; i++) {
      var ch = word.charAt(i), cw = ctx.measureText(ch).width;
      var lk = clamp((t - TXT0 - i * 38) / 260);
      if (lk > 0 && ch !== " ") {
        var off = (1 - easeOut(lk)) * 46, gl = lk < 1 ? (Math.random() - 0.5) * 8 : 0;
        ctx.globalAlpha = lk;
        if (lk < 1) { ctx.fillStyle = "#19d3ff"; ctx.fillText(ch, x0 + acc + gl + 2, ty - off); ctx.fillStyle = "#ff4fa3"; ctx.fillText(ch, x0 + acc - gl - 2, ty - off); }
        ctx.fillStyle = "#f5f4ff"; ctx.fillText(ch, x0 + acc, ty - off);
      }
      acc += cw;
    }
    ctx.globalAlpha = 1;
    ctx.restore();

    // iris: cut a growing hole so the app shows through
    if (t > IRIS0) {
      var ir = easeIn(clamp((t - IRIS0) / (TOTAL - IRIS0)));
      ctx.globalCompositeOperation = "destination-out";
      ctx.beginPath(); ctx.arc(cx, cy, ir * maxR * 1.15, 0, 6.2832); ctx.fill();
      ctx.globalCompositeOperation = "source-over";
      ctx.strokeStyle = "rgba(255,79,163," + (0.9 * (1 - ir)) + ")"; ctx.lineWidth = 6;
      ctx.beginPath(); ctx.arc(cx, cy, ir * maxR * 1.15, 0, 6.2832); ctx.stroke();
    }

    if (t >= TOTAL) return end();
    requestAnimationFrame(frame);
  }

  // how = undefined (played to the end), "tap" (finger or mouse) or "now" (keyboard, old browsers)
  function end(how) {
    if (done) return;
    done = true;
    window.removeEventListener("resize", size);
    window.removeEventListener("keydown", onKey, true);
    root.style.overflow = prevOverflow;
    if (how) { try { window.__spSkipOpening = true; } catch (e) {} }      // tells stamp.js to skip too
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
  setTimeout(function () { end(); }, TOTAL + 400);
  requestAnimationFrame(frame);
})();
