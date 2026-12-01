// Flying saucer scene, used on the upload page (while the photo is sent) and on the "reading your paper" page.
(function () {
  var cols = ["#7F77DD", "#1D9E75", "#D85A30", "#D4537E", "#378ADD", "#EF9F27", "#97C459", "#F5C4B3"];
  var HOLD = 2300;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function eo(v) { v = Math.max(0, Math.min(1, v)); return 1 - Math.pow(1 - v, 3); }
  function ei(v) { v = Math.max(0, Math.min(1, v)); return v * v * v; }
  function eio(v) { v = Math.max(0, Math.min(1, v)); return v < .5 ? 2 * v * v : 1 - Math.pow(-2 * v + 2, 2) / 2; }
  function cl(v) { return Math.max(0, Math.min(1, v)); }

  // scene(canvas, { startClock, isDone(), onEnd(), onFrame() }) -> true when it could start
  function scene(cv, opts) {
    var x = cv && cv.getContext ? cv.getContext("2d") : null;
    if (!x || reduce) return false;
    var dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0;
    function size() { var r = cv.getBoundingClientRect(); W = r.width; H = r.height; cv.width = W * dpr; cv.height = H * dpr; x.setTransform(dpr, 0, 0, dpr, 0, 0); }
    size(); window.addEventListener("resize", size);
  function paper(cx, cy, rot, sc) {
    x.save(); x.translate(cx, cy); x.rotate(rot); x.scale(sc, sc);
    x.shadowColor = "rgba(0,0,0,.35)"; x.shadowBlur = 8; x.shadowOffsetY = 4; x.fillStyle = "#fff";
    x.beginPath(); x.moveTo(-17, -23); x.lineTo(10, -23); x.lineTo(17, -16); x.lineTo(17, 23); x.lineTo(-17, 23); x.closePath(); x.fill();
    x.shadowColor = "transparent"; x.strokeStyle = "#b4b2a9"; x.lineWidth = .8; x.stroke();
    x.fillStyle = "#3C3489"; x.fillRect(-12, -18, 16, 3); x.strokeStyle = "#5F5E5A"; x.lineWidth = 1.2;
    for (var i = 0; i < 5; i++) { x.beginPath(); x.moveTo(-12, -8 + i * 6); x.lineTo(-12 + (i % 3 == 2 ? 12 : 24), -8 + i * 6); x.stroke(); }
    x.restore();
  }
  function stars(t) { for (var i = 0; i < 46; i++) { x.globalAlpha = .4 + .6 * Math.abs(Math.sin(t / 500 + i)); x.fillStyle = "#fff"; x.fillRect((i * 83) % W, (i * 47) % (H * .62), 1.6, 1.6); } x.globalAlpha = 1; }
  function fw(cx, cy, t, life, n, R, hue) {
    if (t < 0 || t > life) return;
    var k = t / life, e = eo(k);
    for (var i = 0; i < n; i++) {
      var a = i / n * 6.28, r = R * (.6 + (i % 3) * .2) * e;
      x.globalAlpha = Math.max(0, 1 - k * k); x.fillStyle = cols[(i + hue) % 8];
      x.beginPath(); x.arc(cx + Math.cos(a) * r, cy + Math.sin(a) * r + k * k * 40, 2.6 - k * 1.4, 0, 6.28); x.fill();
    }
    x.globalAlpha = 1;
    if (k < .12) { x.fillStyle = "rgba(255,255,255," + (1 - k / .12) * .5 + ")"; x.beginPath(); x.arc(cx, cy, R * .5, 0, 6.28); x.fill(); }
  }
  function check(cx, cy, k, R) {
    if (k <= 0) return; k = Math.min(1, k);
    var s = 1 + Math.sin(k * 3.14) * .25, u = R / 26;
    x.fillStyle = "#1D9E75"; x.beginPath(); x.arc(cx, cy, R * k * s, 0, 6.28); x.fill();
    x.strokeStyle = "#fff"; x.lineWidth = R * .2; x.lineCap = "round"; x.lineJoin = "round"; x.beginPath();
    var q = cl((k - .4) / .6);
    x.moveTo(cx - 10 * u, cy + u); x.lineTo(cx - 10 * u + 7 * u * Math.min(1, q * 2), cy + u + 7 * u * Math.min(1, q * 2));
    if (q > .5) x.lineTo(cx - 3 * u + (q - .5) * 2 * 13 * u, cy + 8 * u - (q - .5) * 2 * 17 * u);
    x.stroke();
  }
  function cow(cx, cy, rot, sc) {
    x.save(); x.translate(cx, cy); x.rotate(rot); x.scale(sc, sc);
    x.fillStyle = "#fff"; x.beginPath(); x.ellipse(0, -14, 20, 11, 0, 0, 6.28); x.fill();
    x.fillStyle = "#2C2C2A"; x.beginPath(); x.arc(-6, -16, 5, 0, 6.28); x.arc(8, -12, 4, 0, 6.28); x.fill();
    x.fillStyle = "#fff"; x.beginPath(); x.arc(-22, -20, 8, 0, 6.28); x.fill();
    x.fillStyle = "#F4C0D1"; x.fillRect(-27, -17, 7, 4); x.fillStyle = "#2C2C2A"; x.fillRect(-14, -4, 3, 10); x.fillRect(10, -4, 3, 10);
    x.restore();
  }

  // The story clock. It runs in real time, waits at HOLD while the paper is being read, and runs faster
  // when the result is already there. After the check mark the page moves on to the result.
  var clock = opts.startClock || 0, last = performance.now(), flashAt = null;
  function frame(now) {
    if (opts.cancel && opts.cancel()) return;
    var dt = Math.min(80, now - last); last = now;
    var done = opts.isDone(); if (!done && clock >= HOLD) clock = HOLD; else clock += dt * (done && clock < 2700 ? 2 : 1);
    var t = clock, rt = now, gy = H * .82, cx = W / 2, uy = 56;
    if (opts.onFrame) opts.onFrame();
    var g = x.createLinearGradient(0, 0, 0, H); g.addColorStop(0, "#05041a"); g.addColorStop(1, "#1c2a5c"); x.fillStyle = g; x.fillRect(0, 0, W, H);
    stars(rt);
    x.fillStyle = "#D3D1C7"; x.beginPath(); x.arc(W * .14, H * .17, 17, 0, 6.28); x.fill();
    x.fillStyle = "#B4B2A9"; x.beginPath(); x.arc(W * .14 - 5, H * .17 + 3, 4, 0, 6.28); x.arc(W * .14 + 6, H * .17 - 4, 3, 0, 6.28); x.fill();
    x.fillStyle = "#173404"; x.beginPath(); x.moveTo(0, H); x.lineTo(0, gy); x.quadraticCurveTo(W * .5, gy - 34, W, gy); x.lineTo(W, H); x.fill();
    x.fillStyle = "#8a4a2a"; x.fillRect(W * .16, gy - 30, 34, 26); x.fillStyle = "#D85A30"; x.beginPath(); x.moveTo(W * .16 - 4, gy - 30); x.lineTo(W * .16 + 17, gy - 48); x.lineTo(W * .16 + 38, gy - 30); x.fill();
    x.fillStyle = "#FAC775"; x.fillRect(W * .16 + 12, gy - 22, 9, 9);
    x.fillStyle = "#3B6D11"; x.fillRect(W * .84, gy - 38, 5, 32); x.beginPath(); x.arc(W * .84 + 2, gy - 46, 16, 0, 6.28); x.fill();
    var ux = -999, wob = Math.sin(rt / 160) * 4;
    if (t < 900) ux = -60 + (cx + 60) * eo(t / 900);
    else if (t < 2700) ux = cx + Math.sin(rt / 300) * 6;
    else if (t < 3500) { var u = (t - 2700) / 800; ux = cx + (W * 1.2 - cx) * ei(u); uy = 56 - ei(u) * 50 + Math.sin(u * 20) * 10; }
    var beam = t > 900 && t < 2700 ? eo((t - 900) / 300) : 0;
    if (beam) {
      x.fillStyle = "rgba(190,255,200," + (.18 + .06 * Math.sin(rt / 80)) + ")";
      x.beginPath(); x.moveTo(ux - 22, uy + 22); x.lineTo(ux + 22, uy + 22); x.lineTo(ux + 70 * beam, gy); x.lineTo(ux - 70 * beam, gy); x.fill();
      for (var i = 0; i < 14; i++) { var sy = gy - ((rt / 4 + i * 40) % (gy - uy)); x.fillStyle = "rgba(255,255,255,.6)"; x.fillRect(ux + Math.sin(i * 5) * 40 * (sy / gy), sy, 2, 2); }
    }
    function lift(o, delay, rot, sc, isPaper) {
      var u = cl((t - 1200 - delay) / 1500), e = eio(u);
      if (t > 2400) return;
      var yy = o.y - (o.y - uy - 34) * e, xx = o.x + (ux - o.x) * e, r = Math.sin(rt / 110) * .25 * e + e * rot * (t >= HOLD && !done ? 0 : 1);
      if (isPaper) paper(xx, yy, r, sc * (1 - e * .55)); else cow(xx, yy, r, sc * (1 - e * .55));
    }
    lift({ x: W * .62, y: gy - 6 }, 150, 2.5, 1, false);
    lift({ x: cx - 10, y: gy - 18 }, 0, 6, 1, true);
    if (t >= 2400 && t < 2700 && ux > -900) paper(ux, uy + 24, 0, .3);
    if (ux > -900) {
      x.save(); x.translate(ux, uy + wob);
      x.fillStyle = "#B4B2A9"; x.beginPath(); x.ellipse(0, 6, 46, 13, 0, 0, 6.28); x.fill();
      x.fillStyle = "#7F77DD"; x.beginPath(); x.ellipse(0, -2, 22, 16, 0, 3.14, 6.28); x.fill();
      x.fillStyle = "rgba(255,255,255,.4)"; x.beginPath(); x.ellipse(-7, -9, 6, 4, 0, 0, 6.28); x.fill();
      for (var j = 0; j < 5; j++) { x.fillStyle = cols[(j + Math.floor(rt / 150)) % 8]; x.beginPath(); x.arc(-30 + j * 15, 8, 3.2, 0, 6.28); x.fill(); }
      x.restore();
    }
    if (t > 2600 && t < 3000) { x.fillStyle = "rgba(255,255,255," + (1 - (t - 2600) / 400) * .5 + ")"; x.fillRect(0, 0, W, H); }
    fw(cx, H * .35, t - 3300, 1300, 40, 80, 0);
    fw(W * .25, H * .3, t - 3500, 1200, 30, 55, 3);
    fw(W * .75, H * .28, t - 3650, 1200, 30, 55, 5);
    check(cx, H * .42, (t - 3300) / 350, 32);
    if (t > 4500) { if (opts.onEnd) opts.onEnd(); return; }
    requestAnimationFrame(frame);
  }
    requestAnimationFrame(frame);
    return true;
  }
  window.SpScene = scene;
})();

// "Reading your paper" page: keeps the scene going until the paper is filed, then opens the result.
(function () {
  var box = document.querySelector(".loader-card");
  if (!box) return;
  var statusUrl = box.getAttribute("data-job"), nextUrl = box.getAttribute("data-next");
  var cv = box.querySelector("canvas"), pctEl = box.querySelector("[data-pct]");
  var done = false, fails = 0, shown = 0, leaving = false, sent = 0;
  try { sent = parseInt(sessionStorage.getItem("sp-up") || "0", 10) || 0; sessionStorage.removeItem("sp-up"); } catch (e) {}
  var gone = sent && Date.now() - sent < 60000 ? Date.now() - sent : 0;       // time already spent sending
  var started = Date.now() - gone;
  function go() { if (!leaving) { leaving = true; location.replace(nextUrl); } }
  function percent() {
    var s = (Date.now() - started) / 1000, p = done ? 100 : 92 * (1 - Math.exp(-s / 5));
    shown = Math.max(shown, Math.round(p));
    if (pctEl) pctEl.textContent = shown;
  }
  var fancy = window.SpScene && window.SpScene(cv, { startClock: Math.min(2300, gone), isDone: function () { return done; }, onEnd: go, onFrame: percent });
  function poll() {
    if (done) return;
    fetch(statusUrl, { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      fails = 0;
      if (j.state === "working") { setTimeout(poll, 1000); return; }
      done = true;
      if (!fancy || document.hidden) go();
    }).catch(function () { fails++; if (fails > 5) go(); else setTimeout(poll, 2000); });
  }
  document.addEventListener("visibilitychange", function () { if (document.hidden && done) go(); });
  if (!fancy) { box.classList.add("plain"); setInterval(percent, 200); }
  setTimeout(poll, 800);
})();
