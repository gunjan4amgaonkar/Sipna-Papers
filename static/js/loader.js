// Flying saucer scene, used inside the upload box (while the paper is sent) and on the "reading your paper" page.
// The saucer arrives above the picked files, lights them with a beam and takes them in; when the paper is filed
// it flies off and a tick stays. The canvas has no background of its own, so it sits on the card.
(function () {
  var HOLD = 2300, SPEED = 2.1;                  // the whole story runs 2.1x faster (the grab is over in about a second); faster still once the paper is filed
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var cols = ["#7F77DD", "#1D9E75", "#D85A30", "#D4537E", "#378ADD", "#EF9F27", "#97C459", "#F5C4B3"];
  function cl(v) { return Math.max(0, Math.min(1, v)); }
  function eo(v) { v = cl(v); return 1 - Math.pow(1 - v, 3); }
  function ei(v) { v = cl(v); return v * v * v; }
  function eio(v) { v = cl(v); return v < .5 ? 2 * v * v : 1 - Math.pow(-2 * v + 2, 2) / 2; }
  var FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

  // scene(canvas, { items: [{kind: "image"|"pdf", size: "0.2 MB"}], startClock, isDone(), onEnd(), onFrame(), cancel(), progress() })
  function scene(cv, opts) {
    var x = cv && cv.getContext ? cv.getContext("2d") : null;
    if (!x || reduce) return false;
    var items = (opts.items && opts.items.length ? opts.items : [{ kind: "pdf", size: "" }]).slice(0, 4);
    var more = opts.items && opts.items.length > 4 ? opts.items.length - 4 : 0;
    var dpr = Math.min(2, window.devicePixelRatio || 1), W = 0, H = 0, ink = "#e8e8f5";
    function size() {
      var r = cv.getBoundingClientRect(); W = r.width; H = r.height; cv.width = W * dpr; cv.height = H * dpr; x.setTransform(dpr, 0, 0, dpr, 0, 0);
      try { ink = getComputedStyle(cv).color || ink; } catch (e) {}
    }
    size(); window.addEventListener("resize", size);
    function rr(px, py, w, h, r) { x.beginPath(); x.moveTo(px + r, py); x.arcTo(px + w, py, px + w, py + h, r); x.arcTo(px + w, py + h, px, py + h, r); x.arcTo(px, py + h, px, py, r); x.arcTo(px, py, px + w, py, r); x.closePath(); }

    // the file's own little icon: a violet-pink tile with a picture or a page on it
    function tile(cx, cy, kind, sc, rot, alpha) {
      x.save(); x.globalAlpha = alpha; x.translate(cx, cy); x.rotate(rot); x.scale(sc, sc);
      var g = x.createLinearGradient(-23, -23, 23, 23); g.addColorStop(0, "#7C5CFF"); g.addColorStop(1, "#F0489E");
      x.shadowColor = "rgba(120,60,255,.55)"; x.shadowBlur = 14; x.fillStyle = g; rr(-23, -23, 46, 46, 13); x.fill(); x.shadowColor = "transparent";
      x.fillStyle = "#fff";
      if (kind === "image") {
        rr(-13, -11, 26, 22, 4); x.fill(); x.fillStyle = "#7C5CFF"; x.beginPath(); x.moveTo(-10, 8); x.lineTo(-3, -1); x.lineTo(2, 5); x.lineTo(6, 1); x.lineTo(11, 8); x.closePath(); x.fill();
        x.fillStyle = "#F0489E"; x.beginPath(); x.arc(5, -4, 2.8, 0, 6.28); x.fill();
      } else {
        x.beginPath(); x.moveTo(-10, -13); x.lineTo(4, -13); x.lineTo(11, -6); x.lineTo(11, 13); x.lineTo(-10, 13); x.closePath(); x.fill();
        x.strokeStyle = "#7C5CFF"; x.lineWidth = 2; x.lineCap = "round";
        for (var i = 0; i < 3; i++) { x.beginPath(); x.moveTo(-5, -1 + i * 6); x.lineTo(i == 2 ? 1 : 6, -1 + i * 6); x.stroke(); }
      }
      x.restore();
    }
    function saucer(px, py, s, rt, glow) {
      x.save(); x.translate(px, py); x.scale(s, s);
      if (glow) { var gg = x.createRadialGradient(0, 4, 6, 0, 4, 80); gg.addColorStop(0, "rgba(160,120,255," + glow + ")"); gg.addColorStop(1, "rgba(160,120,255,0)"); x.fillStyle = gg; x.fillRect(-90, -80, 180, 170); }
      x.fillStyle = "#B4B2A9"; x.beginPath(); x.ellipse(0, 6, 46, 13, 0, 0, 6.28); x.fill();
      x.fillStyle = "#7F77DD"; x.beginPath(); x.ellipse(0, -2, 22, 16, 0, 3.14, 6.28); x.fill();
      x.fillStyle = "rgba(255,255,255,.4)"; x.beginPath(); x.ellipse(-7, -9, 6, 4, 0, 0, 6.28); x.fill();
      for (var j = 0; j < 5; j++) { x.fillStyle = cols[(j + Math.floor(rt / 150)) % 8]; x.beginPath(); x.arc(-30 + j * 15, 8, 3.2, 0, 6.28); x.fill(); }
      x.restore();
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

    // The story clock runs in real time, waits at HOLD while the paper is read, and runs faster when it is already done.
    var clock = opts.startClock || 0, last = performance.now();
    function frame(now) {
      if (opts.cancel && opts.cancel()) return;
      var dt = Math.min(80, now - last); last = now;
      var done = opts.isDone(); if (!done && clock >= HOLD) clock = HOLD; else clock += dt * SPEED * (done ? (clock < 2700 ? 3.2 : 2.4) : 1);
      var t = clock, rt = now, cx = W / 2, uyRest = Math.min(64, H * .24), chipY = H * .66;
      if (opts.onFrame) opts.onFrame();
      x.clearRect(0, 0, W, H);

      var ux = cx, uy = uyRest, wob = Math.sin(rt / 170) * 3;
      if (t < 800) uy = -50 + (uyRest + 50) * eo(t / 800);
      else if (t < 2700) ux = cx + Math.sin(rt / 420) * 5;
      else if (t < 3500) { var u2 = (t - 2700) / 800; ux = cx + (W * .75) * ei(u2); uy = uyRest - ei(u2) * 40 + Math.sin(u2 * 20) * 8; }

      // where the files wait: a centred row under the saucer
      var n = items.length, gap = 74, x0 = cx - (n - 1) * gap / 2, chips = [];
      for (var k = 0; k < n; k++) chips.push({ x: x0 + k * gap, y: chipY });

      // the light: a wide, bright beam with a hot white core, a pool of light under the files and rising sparks
      var beam = t > 800 && t < 2650 ? eo((t - 800) / 250) * (t > 2300 ? 1 - cl((t - 2300) / 350) : 1) : 0;
      if (beam) {
        var spread = Math.max(Math.min(W * .46, 170), (n - 1) * gap / 2 + 78) * beam, fl = .9 + .1 * Math.sin(rt / 60);
        var floorY = chipY + 44;
        // pool of light where the files sit
        var pool = x.createRadialGradient(cx, floorY, 4, cx, floorY, spread * 1.25);
        pool.addColorStop(0, "rgba(255,255,255," + (.85 * fl * beam) + ")"); pool.addColorStop(.35, "rgba(190,150,255," + (.6 * beam) + ")"); pool.addColorStop(1, "rgba(255,110,190,0)");
        x.save(); x.translate(cx, floorY); x.scale(1, .28); x.translate(-cx, -floorY); x.fillStyle = pool; x.beginPath(); x.arc(cx, floorY, spread * 1.25, 0, 6.28); x.fill(); x.restore();
        // the wide cone
        var bg2 = x.createLinearGradient(0, uy + 16, 0, floorY);
        bg2.addColorStop(0, "rgba(255,255,255," + (.97 * fl) + ")"); bg2.addColorStop(.35, "rgba(205,175,255," + (.75 * fl) + ")"); bg2.addColorStop(1, "rgba(255,115,195,.42)");
        x.fillStyle = bg2; x.beginPath(); x.moveTo(ux - 30, uy + 16); x.lineTo(ux + 30, uy + 16); x.lineTo(cx + spread, floorY); x.lineTo(cx - spread, floorY); x.closePath(); x.fill();
        // the hot core
        var core = x.createLinearGradient(0, uy + 16, 0, floorY);
        core.addColorStop(0, "rgba(255,255,255,.95)"); core.addColorStop(1, "rgba(255,255,255,.35)");
        x.fillStyle = core; x.beginPath(); x.moveTo(ux - 14, uy + 16); x.lineTo(ux + 14, uy + 16); x.lineTo(cx + spread * .45, floorY); x.lineTo(cx - spread * .45, floorY); x.closePath(); x.fill();
        // bright edges
        x.strokeStyle = "rgba(255,255,255," + (.8 * fl) + ")"; x.lineWidth = 2; x.beginPath();
        x.moveTo(ux - 30, uy + 16); x.lineTo(cx - spread, floorY); x.moveTo(ux + 30, uy + 16); x.lineTo(cx + spread, floorY); x.stroke();
        for (var i = 0; i < 26; i++) { var sy = floorY - ((rt / 3 + i * 29) % (floorY - uy - 16)); var fr = (sy - uy) / (floorY - uy);
          x.fillStyle = "rgba(255,255,255,.95)"; var sz = 2 + (i % 3); x.fillRect(cx + Math.sin(i * 5) * spread * fr * .92, sy, sz, sz); }
        if (t < 1100) { x.fillStyle = "rgba(235,220,255," + (.5 * (1 - (t - 800) / 300) * beam) + ")"; x.fillRect(0, 0, W, H); }   // the flash as the light switches on
      }

      // the files: icon tile + size, lifted one after another into the saucer
      x.font = "600 12px " + FONT; x.textAlign = "center"; x.textBaseline = "middle";
      for (var m = 0; m < n; m++) {
        var u = cl((t - 1050 - m * 220) / 1100), e = eio(u), c = chips[m];
        if (e >= 1) continue;
        var px = c.x + (ux - c.x) * e, py = c.y - (c.y - (uy + 6)) * e;
        var rot = Math.sin(rt / 110 + m) * .3 * e, sc = 1 - e * .72, al = 1 - cl((e - .8) / .2);
        var wig = t > 1000 && u < 1 ? Math.sin(rt / 90 + m) * 2 * (1 - e) : 0;
        tile(px + wig, py, items[m].kind, sc, rot, al);
        if (items[m].size) { x.globalAlpha = (1 - cl((t - 1000 - m * 220) / 450)) * .85; x.fillStyle = ink; x.fillText(items[m].size, c.x, c.y + 36); x.globalAlpha = 1; }
      }
      if (more && t < 1400) { x.globalAlpha = .8 * (1 - cl((t - 900) / 500)); x.fillStyle = ink; x.fillText("+" + more + " more", cx, chipY + 56); x.globalAlpha = 1; }

      // gulp: a soft ring each time a file goes in
      for (var q = 0; q < n; q++) { var gt = (t - (1050 + q * 220 + 1000)) / 450; if (gt > 0 && gt < 1) { x.strokeStyle = "rgba(200,170,255," + (1 - gt) * .8 + ")"; x.lineWidth = 2; x.beginPath(); x.ellipse(ux, uy + 4 + wob, 30 + gt * 34, 9 + gt * 9, 0, 0, 6.28); x.stroke(); } }

      var glow = beam ? .55 + .2 * Math.sin(rt / 70) : (t > 2250 && t < 2700 ? .35 + .15 * Math.sin(rt / 130) : 0);
      if (t < 3500) saucer(ux, uy + wob, 1.12, rt, glow);

      // progress while the paper is read
      if (t > 1900 && t < 2750) {
        var bw = Math.min(W * .6, 240), bx = cx - bw / 2, by = uy + 54, p = (opts.progress ? opts.progress() : 50) / 100, ba = eo((t - 1900) / 400);
        x.globalAlpha = ba * .9; x.fillStyle = "rgba(160,150,200,.30)"; rr(bx, by, bw, 5, 3); x.fill();
        var pg = x.createLinearGradient(bx, 0, bx + bw, 0); pg.addColorStop(0, "#7C5CFF"); pg.addColorStop(1, "#F0489E");
        x.fillStyle = pg; rr(bx, by, Math.max(5, bw * Math.min(1, p)), 5, 3); x.fill(); x.globalAlpha = 1;
      }
      check(cx, H * .45, (t - 3250) / 350, 30);
      if (t > 3900) { if (opts.onEnd) opts.onEnd(); return; }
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
    var s = (Date.now() - started) / 1000, p = done ? 100 : 94 * (1 - Math.exp(-s / 1.7));
    shown = Math.max(shown, Math.round(p));
    if (pctEl) pctEl.textContent = shown;
  }
  var fancy = window.SpScene && window.SpScene(cv, { startClock: Math.min(2300, gone), isDone: function () { return done; }, onEnd: go, onFrame: percent });
  function poll() {
    if (done) return;
    fetch(statusUrl, { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      fails = 0;
      if (j.state === "working") { setTimeout(poll, 350); return; }
      done = true;
      if (!fancy || document.hidden) go();
    }).catch(function () { fails++; if (fails > 5) go(); else setTimeout(poll, 2000); });
  }
  document.addEventListener("visibilitychange", function () { if (document.hidden && done) go(); });
  if (!fancy) { box.classList.add("plain"); setInterval(percent, 200); }
  setTimeout(poll, 300);
})();
