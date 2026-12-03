/* "FREE" stamp: plays once, right after the opening animation, first visit only. About 2.6 seconds.
   A rubber stamp thumps FREE / NO LOGIN onto the screen, papers jump up, the Upload button pulses.
   It never blocks taps (pointer-events: none) and is skipped when the person asked for reduced motion. */
(function () {
  "use strict";
  var KEY = "sp_stamp_seen", DUR = 2600;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  function start() {
    try { if (localStorage.getItem(KEY)) return; localStorage.setItem(KEY, "1"); } catch (e) { return; }
    var cv = document.createElement("canvas");
    cv.setAttribute("aria-hidden", "true");
    var s = cv.style;
    s.position = "fixed"; s.left = "0"; s.top = "0"; s.width = "100%"; s.height = "100%";
    s.pointerEvents = "none"; s.zIndex = "2147483646";
    document.body.appendChild(cv);
    var c = cv.getContext("2d"), W = window.innerWidth, H = window.innerHeight, d = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.round(W * d); cv.height = Math.round(H * d);
    var K = Math.max(1, Math.min(Math.min(W, 520) / 230 * 0.85, 2));
    var w = W / K, h = H / K, cx = w / 2, iy = Math.max(150, h * 0.42);
    var COL = ["#7c5cff", "#ff4fa3", "#19d3ff", "#ffc24d", "#b8ff5c", "#ffffff"];
    var seed = 5;
    function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }
    var S = [], i;
    for (i = 0; i < 9; i++) S.push({ a: rnd(), f: rnd(), col: COL[i % 6] });
    function cl(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
    function eo(x) { return 1 - Math.pow(1 - x, 3); }
    function ei(x) { return x * x * x; }
    function lerp(a, b, k) { return a + (b - a) * k; }
    function rr(x, y, ww, hh, r) {
      r = Math.min(r, ww / 2, hh / 2);
      c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + ww, y, x + ww, y + hh, r); c.arcTo(x + ww, y + hh, x, y + hh, r);
      c.arcTo(x, y + hh, x, y, r); c.arcTo(x, y, x + ww, y, r); c.closePath();
    }
    function sheet(x, y, sz, rot, flip, col, al) {
      c.save(); c.translate(x, y); c.rotate(rot); c.scale(Math.max(0.06, Math.abs(flip)), 1); c.globalAlpha = al;
      c.fillStyle = "#f6f5ff"; rr(-sz * 0.36, -sz * 0.5, sz * 0.72, sz, 3); c.fill();
      c.strokeStyle = "rgba(60,50,120,.35)"; c.lineWidth = 0.8; c.stroke();
      c.fillStyle = col; c.fillRect(-sz * 0.36, -sz * 0.5, sz * 0.72, sz * 0.14);
      c.fillStyle = "#9a99b8";
      for (var j = 0; j < 4; j++) c.fillRect(-sz * 0.26, -sz * 0.24 + j * sz * 0.16, sz * (j === 3 ? 0.3 : 0.52), sz * 0.045);
      c.restore(); c.globalAlpha = 1;
    }
    function ring(x, y, r, col, al, lw) {
      c.strokeStyle = col; c.globalAlpha = al; c.lineWidth = lw; c.beginPath(); c.arc(x, y, r, 0, 6.3); c.stroke(); c.globalAlpha = 1;
    }
    function pulseUpload() {
      var els = document.querySelectorAll(".tab-fab, .nav-cta"), j, el, r;
      for (j = 0; j < els.length; j++) {
        el = els[j]; r = el.getBoundingClientRect();
        if (r.width > 0 && el.animate) {
          el.animate([{ transform: "scale(1)" }, { transform: "scale(1.25)" }, { transform: "scale(1)" }, { transform: "scale(1.15)" }, { transform: "scale(1)" }],
            { duration: 900, easing: "ease-out" });
        }
      }
    }
    var t0 = 0, done = false, pulsed = false;
    function end() {
      if (done) return; done = true;
      if (cv.parentNode) cv.parentNode.removeChild(cv);
    }
    function frame(now) {
      if (done) return;
      if (!t0) t0 = now;
      var ms = now - t0, t = Math.min(ms, DUR) / 1000;
      c.setTransform(d, 0, 0, d, 0, 0); c.clearRect(0, 0, W, H);
      c.setTransform(d * K, 0, 0, d * K, 0, 0);
      var jolt = t > 0.72 && t < 1.0 ? (1 - (t - 0.72) / 0.28) * 3 : 0;
      c.save();
      if (jolt) c.translate((Math.random() - 0.5) * jolt, (Math.random() - 0.5) * jolt);
      if (t > 0.72) {                                   // the printed ink
        var ia = 1 - cl((t - 2.1) / 0.5);
        c.save(); c.translate(cx, iy); c.rotate(-0.14); c.globalAlpha = ia;
        c.fillStyle = "rgba(255,79,163,.16)"; rr(-62, -30, 124, 60, 8); c.fill();
        c.strokeStyle = "#ff4fa3"; c.lineWidth = 4; rr(-62, -30, 124, 60, 8); c.stroke();
        c.fillStyle = "#ff4fa3"; c.font = "800 34px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
        c.textAlign = "center"; c.textBaseline = "middle"; c.fillText("FREE", 0, -3);
        c.font = "700 11px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"; c.fillText("NO LOGIN", 0, 20);
        c.restore(); c.globalAlpha = 1;
        var u = t - 0.72, g = cl(u / 0.5);
        if (g < 1) ring(cx, iy, 18 + eo(g) * 130, "#ff4fa3", 1 - g, 5);
        for (i = 0; i < 9; i++) {                       // papers jump and flutter
          var p = S[i], v = 300 + p.a * 160, x = cx + (p.f - 0.5) * w * 0.95 * eo(cl(u / 1.2)), y = iy + (-v * u + 260 * u * u), al = 1 - cl((u - 1.1) / 0.5);
          if (al > 0) sheet(x, y, 34, Math.sin(u * 8 + i) * 0.9, Math.cos(u * 7 + i), p.col, al);
        }
      }
      var sy, sc;                                       // the stamp itself
      if (t < 0.72) { var k = ei(cl((t - 0.1) / 0.62)); sy = lerp(-90, iy - 8, k); sc = lerp(1.5, 1, k); }
      else if (t < 1.2) { sy = iy - 8; sc = 1; }
      else { var k2 = eo(cl((t - 1.2) / 0.5)); sy = lerp(iy - 8, -110, k2); sc = 1 + k2 * 0.4; }
      if (sy > -100) {
        c.save(); c.translate(cx, sy); c.scale(sc, sc);
        c.fillStyle = "#c9c7e6"; rr(-16, -78, 32, 52, 10); c.fill();
        c.fillStyle = "#a5a3cf"; rr(-22, -34, 44, 10, 4); c.fill();
        c.fillStyle = "#7c5cff"; rr(-52, -26, 104, 26, 6); c.fill();
        c.restore();
      }
      c.restore();
      if (t > 1.9 && !pulsed) { pulsed = true; pulseUpload(); }
      if (ms >= DUR) return end();
      requestAnimationFrame(frame);
    }
    setTimeout(end, DUR + 500);
    requestAnimationFrame(frame);
  }
  window.addEventListener("sp-intro-end", start, { once: true });
})();
