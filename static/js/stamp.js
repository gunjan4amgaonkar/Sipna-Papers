/* Paper stamp opening: plays right after the SP intro, before the home page.
   Three papers (MSE 1, MSE 2, ESE) land one on top of the other, a rubber stamp slams onto the corner,
   the hit shakes the screen and the whole stack shatters into tiny pieces that fall away to show the home page.
   One tap anywhere (or Esc / Enter / Space) skips it at once, and that tap never opens anything underneath.
   Skipping the intro skips this too. It does not play for reduced motion. */
(function () {
  "use strict";
  var KEY = "sp_papers_session", started = false, go = null, stop = null;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  // prepare() sets up the see-through canvas; go() runs the show over the live home page.
  function prepare() {
    if (started) return; started = true;
    var cv = document.createElement("canvas");
    cv.setAttribute("aria-hidden", "true");
    var st = cv.style;
    st.position = "fixed"; st.left = "0"; st.top = "0"; st.width = "100%"; st.height = "100%";
    st.zIndex = "2147483646"; st.touchAction = "none"; st.cursor = "pointer";
    document.body.appendChild(cv);
    var ctx = cv.getContext("2d"), W = window.innerWidth, H = window.innerHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);

    var K = Math.max(0.8, Math.min(Math.min(W, 520) / 380, 1.5));          // scale of the paper scene
    var PW = 150, PH = 204;
    var P = [
      { n: "MSE 1", band: "#19d3ff", r: -0.12, dx: -8, s: 200 },
      { n: "MSE 2", band: "#ff4fa3", r: 0.09, dx: 7, s: 600 },
      { n: "ESE", band: "#ffc24d", r: 0, dx: 0, s: 1000 }
    ];
    var DROP = 220, WIND = 1300, SLAM = 1480, LIFT = 1560, SHAT = 1960;   // the mark stays readable from the hit until the shatter
    var TX = PW / 2 - 46, TY = PH / 2 - 34, TR = -0.3;                       // stamp spot, scene units from centre
    var SX = W / 2 + TX * K, SY = H / 2 + TY * K;                            // same spot on screen
    var FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
    var raf = 0, t0 = 0, tiles = null, snap = null, done = false;

    function rr(x, y, w, h, r) {
      ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
      ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
    }
    function ease(x) { x = x < 0 ? 0 : x > 1 ? 1 : x; return 1 - Math.pow(1 - x, 3); }

    function bg() {                                                          // screen space, same look as the app
      ctx.fillStyle = "#07070f"; ctx.fillRect(0, 0, W, H);
      var g = ctx.createRadialGradient(W * 0.5, 0, 10, W * 0.5, 0, Math.max(W, 380) * 0.9);
      g.addColorStop(0, "rgba(124,92,255,.35)"); g.addColorStop(1, "rgba(124,92,255,0)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      var g2 = ctx.createRadialGradient(W * 0.9, H, 10, W * 0.9, H, Math.max(W, 380) * 0.8);
      g2.addColorStop(0, "rgba(255,79,163,.22)"); g2.addColorStop(1, "rgba(255,79,163,0)");
      ctx.fillStyle = g2; ctx.fillRect(0, 0, W, H);
    }
    function paper(p, t) {
      if (t < p.s) return;
      var k = ease((t - p.s) / DROP), y = -(1 - k) * (H / K) * 0.9, rot = p.r * (0.4 + 0.6 * k);
      var se = t - p.s - DROP, bump = se > 0 && se < 110 ? Math.sin(se / 110 * Math.PI) * 3 : 0;
      ctx.save(); ctx.translate(p.dx, y + bump); ctx.rotate(rot);
      ctx.shadowColor = "rgba(0,0,0,.55)"; ctx.shadowBlur = 16; ctx.shadowOffsetY = 7;
      ctx.fillStyle = "#f5f4ff"; rr(-PW / 2, -PH / 2, PW, PH, 9); ctx.fill(); ctx.shadowColor = "transparent";
      ctx.save(); rr(-PW / 2, -PH / 2, PW, PH, 9); ctx.clip(); ctx.fillStyle = p.band; ctx.fillRect(-PW / 2, -PH / 2, PW, 46); ctx.restore();
      ctx.fillStyle = "#7c5cff"; rr(PW / 2 - 34, -PH / 2 - 8, 24, 13, 3); ctx.fill();
      ctx.fillStyle = "#4a7bff"; rr(-PW / 2 - 9, -PH / 2 + 12, 14, 14, 3); ctx.fill();
      ctx.fillStyle = "#15122e"; ctx.font = "800 22px " + FONT; ctx.textBaseline = "middle"; ctx.textAlign = "left";
      ctx.fillText(p.n, -PW / 2 + 15, -PH / 2 + 24);
      ctx.fillStyle = "#bdbad8";
      [[66, 0.82], [82, 0.7], [98, 0.82], [114, 0.58], [142, 0.82], [158, 0.7]].forEach(function (l) {
        rr(-PW / 2 + 15, -PH / 2 + l[0], PW * l[1] - 15, 5, 2.5); ctx.fill();
      });
      ctx.restore();
    }
    function mark(t) {                                                       // the stamp prints the word SIPNA
      if (t < SLAM) return;
      var a = Math.min(1, (t - SLAM) / 40);
      ctx.save(); ctx.translate(TX, TY); ctx.rotate(TR); ctx.scale(1.05, 1.05); ctx.globalAlpha = a * 0.97;
      ctx.strokeStyle = "#e0238a"; ctx.fillStyle = "#e0238a"; ctx.lineJoin = "round";
      ctx.lineWidth = 4; rr(-58, -22, 116, 44, 9); ctx.stroke();
      ctx.lineWidth = 1.4; rr(-53, -17, 106, 34, 6); ctx.stroke();
      ctx.font = "800 25px " + FONT; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("SIPNA", 0, 1.5);
      ctx.restore();
    }
    function tool(t) {
      if (t < WIND - 120) return;
      var off = 0;
      if (t < WIND) off = ease((t - (WIND - 120)) / 120) * 34;
      else if (t < SLAM) { var q = (t - WIND) / (SLAM - WIND); off = 34 + (1 - q * q * q) * 206; }
      var press = t >= SLAM ? Math.min(1, (t - SLAM) / 60) : 0, al = 1;
      if (t >= LIFT) { var lk = Math.min(1, (t - LIFT) / 200); off = ease(lk) * 700; al = 1 - lk; if (al <= 0) return; }   // lifts away so the word shows
      ctx.save(); ctx.globalAlpha = al; ctx.translate(TX, TY - off + press * 2); ctx.rotate(TR); ctx.scale(1 + press * 0.04, 1 - press * 0.06);
      ctx.fillStyle = "#7c5cff"; rr(-62, -16, 124, 16, 6); ctx.fill();
      ctx.fillStyle = "#5a3fd6"; rr(-62, -5, 124, 5, 2); ctx.fill();
      ctx.fillStyle = "#a09fc0"; rr(-15, -44, 30, 30, 5); ctx.fill();
      var g = ctx.createLinearGradient(-30, 0, 30, 0); g.addColorStop(0, "#7c5cff"); g.addColorStop(1, "#ff4fa3");
      ctx.fillStyle = g; rr(-30, -96, 60, 56, 18); ctx.fill();
      ctx.restore();
    }
    function impact(t) {
      if (t < SLAM) return;
      var k = (t - SLAM) / 200; if (k > 1) return;
      ctx.save(); ctx.strokeStyle = "rgba(255,255,255," + (0.9 * (1 - k)) + ")"; ctx.lineWidth = 4 * (1 - k) + 1;
      ctx.beginPath(); ctx.arc(TX, TY, 10 + k * 90, 0, 7); ctx.stroke(); ctx.restore();
    }
    function scene(t, shake) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      if (shake && t - SLAM < 180) { var m = (1 - (t - SLAM) / 180) * 7; ctx.translate((Math.random() - 0.5) * m * 2, (Math.random() - 0.5) * m * 2); }
      ctx.save(); ctx.translate(W / 2, H / 2);      // no backdrop: the home page stays visible behind the papers ctx.scale(K, K);
      for (var i = 0; i < P.length; i++) paper(P[i], t);
      mark(t); tool(t); impact(t);
      ctx.restore();
    }
    function makeTiles() {
      snap = document.createElement("canvas"); snap.width = cv.width; snap.height = cv.height;
      var sc = snap.getContext("2d"), px = null;
      sc.drawImage(cv, 0, 0);
      try { px = sc.getImageData(0, 0, snap.width, snap.height).data; } catch (e) {}
      var S = 11; while (Math.ceil(W / S) * Math.ceil(H / S) > 3600) S += 1;
      tiles = [];
      var cols = Math.ceil(W / S), rows = Math.ceil(H / S), r, c;
      for (r = 0; r < rows; r++) for (c = 0; c < cols; c++) {
        var cx = c * S + S / 2, cy = r * S + S / 2, dx, dy, d, n, near;
        if (px) {                                                            // only the paper pieces fall; empty (see-through) tiles are skipped
          var o = ((Math.min(snap.height - 1, Math.round(cy * dpr)) * snap.width) + Math.min(snap.width - 1, Math.round(cx * dpr))) * 4;
          if (px[o + 3] < 20) continue;
        }
        dx = cx - SX; dy = cy - SY; d = Math.hypot(dx, dy); n = d || 1; near = Math.max(0.3, 1 - d / (520 * K));
        tiles.push({
          x: c * S, y: r * S, s: S,
          vx: dx / n * (120 + Math.random() * 120) * near * K + (Math.random() - 0.5) * 40,
          vy: dy / n * 70 * K - 140 * Math.max(0.2, 1 - d / (400 * K)) + (Math.random() - 0.5) * 40,
          vr: (Math.random() - 0.5) * 14, del: d / Math.max(W, 380) * 160 + Math.random() * 50
        });
      }
    }
    // how = "tap": hide at once but keep the canvas until the finger lifts, so the tap does not land on the page
    function end(how) {
      if (done) return; done = true; cancelAnimationFrame(raf);
      window.removeEventListener("keydown", onKey, true);
      if (how !== "tap") { if (cv.parentNode) cv.parentNode.removeChild(cv); return; }
      var gone = false;
      function drop() { if (gone) return; gone = true; if (cv.parentNode) cv.parentNode.removeChild(cv); }
      cv.style.opacity = "0";
      cv.addEventListener("click", drop);
      cv.addEventListener("pointerup", function () { setTimeout(drop, 60); });
      cv.addEventListener("pointercancel", function () { setTimeout(drop, 60); });
      setTimeout(drop, 2500);
    }
    function onKey(e) {
      if (e.key === "Escape" || e.key === "Enter" || e.key === " ") { e.preventDefault(); end(); }
    }
    cv.addEventListener("pointerdown", function (e) { if (e.cancelable) e.preventDefault(); end("tap"); });
    cv.addEventListener("click", function () { end(); });                 // browsers without pointer events
    window.addEventListener("keydown", onKey, true);
    stop = function () { end(); };
    function frame(now) {
      if (done) return;
      if (!t0) t0 = now;
      var t = now - t0;
      if (t < SHAT) scene(t, t >= SLAM);
      else {
        if (!tiles) { scene(SHAT - 1, false); makeTiles(); }
        var e = (t - SHAT) / 1000, alive = 0, j, q, d, x, y;
        ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, cv.width, cv.height);
        for (j = 0; j < tiles.length; j++) {
          q = tiles[j]; d = e - q.del / 1000;
          if (d < 0) { alive++; ctx.drawImage(snap, q.x * dpr, q.y * dpr, q.s * dpr, q.s * dpr, q.x * dpr, q.y * dpr, q.s * dpr, q.s * dpr); continue; }
          x = q.x + q.vx * d; y = q.y + q.vy * d + 1300 * K * d * d * 0.5;
          if (y > H + 30) continue;
          alive++;
          ctx.save(); ctx.translate((x + q.s / 2) * dpr, (y + q.s / 2) * dpr); ctx.rotate(q.vr * d);
          ctx.globalAlpha = Math.max(0, 1 - d * 0.5);
          ctx.drawImage(snap, q.x * dpr, q.y * dpr, q.s * dpr, q.s * dpr, -q.s / 2 * dpr, -q.s / 2 * dpr, q.s * dpr, q.s * dpr);
          ctx.restore();
        }
        if (!alive) return end();
      }
      raf = requestAnimationFrame(frame);
    }
    scene(0, false);                                                         // cover the page at once, no flash
    var ran = false;
    go = function () { if (ran) return; ran = true; window.setTimeout(function () { end(); }, 7000); raf = requestAnimationFrame(frame); };
    window.setTimeout(function () { if (!ran) end(); }, 20000);
  }

  function introRunning() {
    var cs = document.querySelectorAll("canvas"), i;
    for (i = 0; i < cs.length; i++) if (cs[i].style.zIndex === "2147483647") return true;
    return false;
  }
  function boot() {
    var seen = false;                                                        // plays every time the app is opened, not on each page inside it
    try { seen = !!sessionStorage.getItem(KEY); sessionStorage.setItem(KEY, "1"); } catch (e) { return; }
    var intro = introRunning();                                              // intro.js runs first and draws synchronously
    if (!intro && seen) return;
    prepare();                                                               // backdrop goes up now, under the intro's own canvas
    if (!intro) return go();
    var fired = false;
    function run() {
      if (fired) return; fired = true;
      if (window.__spSkipOpening) return stop();                            // the intro was skipped: skip the stamp too
      window.setTimeout(go, 30);
    }
    window.addEventListener("sp-intro-end", run, { once: true });
    var waited = 0;
    (function watch() {
      if (fired) return;
      if (!introRunning()) return window.setTimeout(run, 150);
      waited += 100;
      if (waited > 6000) return run();
      window.setTimeout(watch, 100);
    })();
  }
  if (document.body) boot(); else document.addEventListener("DOMContentLoaded", boot);
})();
