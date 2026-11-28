// Enhancements only. Every page and form still works without any of this.
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function buzz(ms) { try { if (navigator.vibrate) navigator.vibrate(ms || 8); } catch (e) {} }

  // ---------------------------------------------------------------- installable app
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
  var deferredInstall = null;
  var installBtn = $("#install-btn");
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredInstall = e;
    if (installBtn) installBtn.hidden = false;
  });
  if (installBtn) {
    installBtn.addEventListener("click", function () {
      if (!deferredInstall) return;
      deferredInstall.prompt();
      deferredInstall.userChoice.finally(function () { deferredInstall = null; installBtn.hidden = true; });
    });
  }
  window.addEventListener("appinstalled", function () { if (installBtn) installBtn.hidden = true; });

  // ---------------------------------------------------------------- toast
  var toastEl = $("#toast");
  var toastTimer = null;
  function toast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, 1800);
  }

  // ---------------------------------------------------------------- theme toggle
  var themeBtn = $("#theme-toggle");
  function currentTheme() {
    var t = document.documentElement.getAttribute("data-theme");
    if (t) return t;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  function paintThemeColor(t) {
    var m = $('meta[name="theme-color"]');
    if (m) m.setAttribute("content", t === "light" ? "#f3f1ff" : "#07070f");
  }
  paintThemeColor(currentTheme());
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var next = currentTheme() === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("sp-theme", next); } catch (e) {}
      paintThemeColor(next);
      buzz(10);
    });
  }

  // ---------------------------------------------------------------- tiny haptic tick on taps
  document.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest(".tile, .slot-on, .chip, .semchip, .seg-item, .btn, .btn-small, .tab, .code-chip")) buzz(6);
  });

  // ---------------------------------------------------------------- count-up numbers
  $$("[data-count]").forEach(function (el) {
    var target = parseInt(el.getAttribute("data-count"), 10);
    if (!isFinite(target) || target < 2 || reduceMotion) return;
    var start = null, dur = 900;
    function frame(t) {
      if (start === null) start = t;
      var p = Math.min(1, (t - start) / dur);
      el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(frame);
    }
    el.textContent = "0";
    requestAnimationFrame(frame);
  });

  // ---------------------------------------------------------------- copy course code
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.className = "sr";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? resolve() : reject(); } catch (e) { reject(e); }
      document.body.removeChild(ta);
    });
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-copy]");
    if (!b) return;
    e.preventDefault();
    var code = b.getAttribute("data-copy");
    copyText(code).then(function () { toast("Copied " + code); }, function () { toast(code); });
  });

  // ---------------------------------------------------------------- share (WhatsApp, etc. via the phone's share sheet)
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-share]");
    if (!b) return;
    var data = { title: b.getAttribute("data-title") || document.title, text: b.getAttribute("data-text") || "", url: location.href };
    if (navigator.share) {
      navigator.share(data).catch(function () {});
    } else {
      copyText(location.href).then(function () { toast("Link copied"); }, function () { toast(location.href); });
    }
  });

  // ---------------------------------------------------------------- live filter on department pages
  var filterInput = $("[data-filter]");
  if (filterInput) {
    var items = $$("[data-filter-item]");
    var groups = $$("[data-filter-group]");
    var noMatch = $("#no-match");
    filterInput.addEventListener("input", function () {
      var q = filterInput.value.trim().toLowerCase();
      var words = q.split(/\s+/).filter(Boolean);
      var anyShown = false;
      items.forEach(function (li) {
        var text = li.getAttribute("data-text") || "";
        var ok = words.every(function (w) { return text.indexOf(w) !== -1; });
        li.hidden = !ok;
      });
      groups.forEach(function (g) {
        var has = $$("[data-filter-item]", g).some(function (li) { return !li.hidden; });
        var hasItems = $$("[data-filter-item]", g).length > 0;
        // while filtering, hide semesters with no match (including empty placeholders)
        g.hidden = q !== "" && !has;
        if (!g.hidden && (has || (!hasItems && q === ""))) anyShown = true;
      });
      if (noMatch) noMatch.hidden = q === "" || anyShown;
    });
  }

  // ---------------------------------------------------------------- scroll-spy for the sticky chip rails
  $$("[data-spy]").forEach(function (box) {
    var links = $$('a[href^="#"]', box);
    if (!links.length || !("IntersectionObserver" in window)) return;
    var map = {};
    links.forEach(function (a) {
      var t = document.getElementById(a.getAttribute("href").slice(1));
      if (t) map[t.id] = a;
    });
    function setOn(id) {
      links.forEach(function (a) { a.classList.toggle("on", a === map[id]); });
      var a = map[id];
      var rail = a && (a.parentElement.classList.contains("semrail") ? a.parentElement : null);
      if (rail) rail.scrollTo({ left: a.offsetLeft - rail.clientWidth / 2 + a.clientWidth / 2, behavior: reduceMotion ? "auto" : "smooth" });
    }
    var visible = {};
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { visible[en.target.id] = en.isIntersecting ? en.boundingClientRect.top : null; });
      var best = null;
      Object.keys(visible).forEach(function (id) {
        if (visible[id] === null) return;
        if (best === null || Math.abs(visible[id]) < Math.abs(visible[best])) best = id;
      });
      if (best) setOn(best);
    }, { rootMargin: "-140px 0px -55% 0px", threshold: [0, 1] });
    Object.keys(map).forEach(function (id) { io.observe(document.getElementById(id)); });
  });

  // ---------------------------------------------------------------- "Are you sure?" on buttons/forms that carry data-confirm
  document.addEventListener("submit", function (e) {
    var msg = (e.submitter && e.submitter.getAttribute("data-confirm")) || e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // ---------------------------------------------------------------- confetti when a paper is published
  var party = $("[data-celebrate]");
  if (party && !reduceMotion) {
    var canvas = document.createElement("canvas");
    canvas.className = "confetti";
    canvas.setAttribute("aria-hidden", "true");
    document.body.appendChild(canvas);
    var ctx = canvas.getContext("2d");
    var W = canvas.width = window.innerWidth, H = canvas.height = window.innerHeight;
    var colors = ["#7c5cff", "#ff4fa3", "#19d3ff", "#b8ff5c", "#ffc24d"];
    var bits = [];
    for (var i = 0; i < 110; i++) {
      bits.push({
        x: W / 2 + (Math.random() - 0.5) * 80, y: H * 0.35, vx: (Math.random() - 0.5) * 14, vy: -Math.random() * 14 - 4,
        s: 5 + Math.random() * 6, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.4, c: colors[i % colors.length]
      });
    }
    var t0 = null;
    (function tick(t) {
      if (t0 === null) t0 = t;
      ctx.clearRect(0, 0, W, H);
      bits.forEach(function (b) {
        b.vy += 0.35; b.vx *= 0.99; b.x += b.vx; b.y += b.vy; b.r += b.vr;
        ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.r); ctx.fillStyle = b.c; ctx.fillRect(-b.s / 2, -b.s / 2, b.s, b.s * 0.6); ctx.restore();
      });
      if (t - t0 < 2600) requestAnimationFrame(tick); else canvas.remove();
    })(0);
    buzz([20, 40, 20]);
  }

  // ---------------------------------------------------------------- upload form
  var form = document.getElementById("upload-form");
  if (!form) return;
  var input = document.getElementById("files");
  var list = document.getElementById("file-list");
  var warning = document.getElementById("file-warning");
  var button = document.getElementById("submit-btn");
  var busy = document.getElementById("busy");
  var meter = document.getElementById("meter");
  var meterFill = document.getElementById("meter-fill");
  var zone = document.getElementById("dropzone");
  var MAX_TOTAL = 40 * 1024 * 1024, MAX_FILES = 8;
  var held = [];
  var canSet = typeof DataTransfer !== "undefined";

  function mb(bytes) { return (bytes / 1048576).toFixed(1) + " MB"; }
  function sameFile(a, b) { return a.name === b.name && a.size === b.size && a.lastModified === b.lastModified; }

  function syncInput() {
    if (!canSet) return;
    try {
      var dt = new DataTransfer();
      held.forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
    } catch (e) { canSet = false; }
  }

  function render() {
    list.textContent = "";
    var total = 0;
    held.forEach(function (f, idx) {
      total += f.size;
      var li = document.createElement("li");
      var ico = document.createElement("span"); ico.className = "f-ico"; ico.textContent = f.type === "application/pdf" ? "📄" : "🖼️";
      var name = document.createElement("span"); name.className = "f-name"; name.textContent = f.name;
      var size = document.createElement("span"); size.className = "f-size"; size.textContent = mb(f.size);
      name.appendChild(size);
      li.appendChild(ico); li.appendChild(name);
      if (canSet) {
        var x = document.createElement("button");
        x.type = "button"; x.className = "f-x"; x.textContent = "×"; x.setAttribute("aria-label", "Remove " + f.name);
        x.addEventListener("click", function () { held.splice(idx, 1); syncInput(); render(); buzz(8); });
        li.appendChild(x);
      }
      list.appendChild(li);
    });
    var problems = [];
    if (held.length > MAX_FILES) problems.push("Please keep it to " + MAX_FILES + " files or fewer.");
    if (total > MAX_TOTAL) problems.push("These files total " + mb(total) + ". The limit is 40 MB, so remove some or choose smaller photos.");
    warning.hidden = problems.length === 0;
    warning.textContent = problems.join(" ");
    button.disabled = problems.length > 0;
    meter.hidden = held.length === 0;
    meter.classList.toggle("over", total > MAX_TOTAL);
    meterFill.style.width = Math.min(100, Math.round((total / MAX_TOTAL) * 100)) + "%";
    var title = zone && zone.querySelector(".dz-title");
    if (title) title.textContent = held.length ? "Add more pages" : "Tap to add the paper";
    var needFiles = held.length === 0;
    input.required = needFiles;
  }

  // ---------------------------------------------------------------- auto-crop and shrink each photo
  // No manual cropping: we find the sheet of paper in the photo, cut away the table around it,
  // and shrink the result so it uploads fast. If we are not sure where the paper is, the photo is kept whole.
  var IMG_TYPE = /^image\/(jpeg|png|webp)$/;
  var EDGE = 1700, SHRINK_OVER = 300 * 1024;

  function loadImage(file) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () { URL.revokeObjectURL(url); resolve(im); };
      im.onerror = function () { URL.revokeObjectURL(url); reject(new Error("load")); };
      im.src = url;
    });
  }

  // Returns {x, y, w, h} in the image's own pixels, or null when no clear sheet is found.
  function findPaper(im) {
    var W = im.naturalWidth, H = im.naturalHeight, k = 240 / Math.max(W, H);
    var w = Math.max(8, Math.round(W * k)), h = Math.max(8, Math.round(H * k));
    var c = document.createElement("canvas"); c.width = w; c.height = h;
    var ctx = c.getContext("2d"); ctx.drawImage(im, 0, 0, w, h);
    var data = ctx.getImageData(0, 0, w, h).data, gray = new Uint8Array(w * h), hist = new Array(256).fill(0), n = w * h, i;
    for (i = 0; i < n; i++) { var g = (data[i * 4] * 0.299 + data[i * 4 + 1] * 0.587 + data[i * 4 + 2] * 0.114) | 0; gray[i] = g; hist[g]++; }
    // Otsu threshold: separates the bright paper from the darker surroundings
    var sum = 0, t; for (t = 0; t < 256; t++) sum += t * hist[t];
    var sumB = 0, wB = 0, best = -1, thr = 128;
    for (t = 0; t < 256; t++) {
      wB += hist[t]; if (!wB) continue; var wF = n - wB; if (!wF) break;
      sumB += t * hist[t]; var mB = sumB / wB, mF = (sum - sumB) / wF, between = wB * wF * (mB - mF) * (mB - mF);
      if (between > best) { best = between; thr = t; }
    }
    var rows = new Array(h).fill(0), cols = new Array(w).fill(0), x, y;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) if (gray[y * w + x] > thr) { rows[y]++; cols[x]++; }
    function span(arr, len, total) {
      var cut = total * 0.35, a = -1, b = -1, j;
      for (j = 0; j < len; j++) if (arr[j] >= cut) { a = j; break; }
      for (j = len - 1; j >= 0; j--) if (arr[j] >= cut) { b = j; break; }
      return a >= 0 && b > a ? [a, b + 1] : null;
    }
    var sy = span(rows, h, w * 0.5), sx = span(cols, w, h * 0.5);
    if (!sx || !sy) return null;
    var areaShare = ((sx[1] - sx[0]) * (sy[1] - sy[0])) / (w * h);
    if (areaShare < 0.3 || areaShare > 0.93) return null;     // unclear, or nothing to cut away
    var mx = (sx[1] - sx[0]) * 0.02, my = (sy[1] - sy[0]) * 0.02;
    var x0 = Math.max(0, sx[0] - mx), y0 = Math.max(0, sy[0] - my), x1 = Math.min(w, sx[1] + mx), y1 = Math.min(h, sy[1] + my);
    return { x: Math.round(x0 / k), y: Math.round(y0 / k), w: Math.round((x1 - x0) / k), h: Math.round((y1 - y0) / k) };
  }

  function prepare(file) {
    if (!file || !IMG_TYPE.test(file.type) || !window.HTMLCanvasElement) return Promise.resolve(file);
    return loadImage(file).then(function (im) {
      var box = null;
      try { box = findPaper(im); } catch (e) { box = null; }
      var sx = box ? box.x : 0, sy = box ? box.y : 0, sw = box ? box.w : im.naturalWidth, sh = box ? box.h : im.naturalHeight;
      if (!box && file.size <= SHRINK_OVER) return file;       // already small and nothing to cut
      var s = Math.min(1, EDGE / Math.max(sw, sh));
      var c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(sw * s)); c.height = Math.max(1, Math.round(sh * s));
      var ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(im, sx, sy, sw, sh, 0, 0, c.width, c.height);
      return new Promise(function (resolve) {
        c.toBlob(function (blob) {
          if (!blob || (!box && blob.size >= file.size)) return resolve(file);
          resolve(new File([blob], file.name.replace(/\.[^.]*$/, "") + ".jpg", { type: "image/jpeg", lastModified: file.lastModified }));
        }, "image/jpeg", 0.8);
      });
    }).catch(function () { return file; });
  }

  function addPicked(picked) {
    var shown = title0();
    Promise.all(picked.map(prepare)).then(function (done) {
      done.forEach(function (f) { if (f && !held.some(function (h) { return sameFile(h, f); })) held.push(f); });
      syncInput(); render();
      restoreTitle(shown);
    });
  }
  function title0() { var t = zone && zone.querySelector(".dz-title"); var old = t ? t.textContent : ""; if (t) t.textContent = "Preparing your photo…"; return old; }
  function restoreTitle() { render(); }

  input.addEventListener("change", function () {
    var picked = Array.prototype.slice.call(input.files || []);
    if (canSet) {
      addPicked(picked);
      syncInput();   // keep the files already added while the new ones are prepared
    } else {
      held = picked;
      render();
    }
  });

  // drag & drop on desktop
  if (zone) {
    ["dragenter", "dragover"].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("drag"); }); });
    ["dragleave", "drop"].forEach(function (ev) { zone.addEventListener(ev, function () { zone.classList.remove("drag"); }); });
    zone.addEventListener("drop", function (e) {
      e.preventDefault();
      if (!e.dataTransfer || !e.dataTransfer.files || !canSet) return;
      addPicked(Array.prototype.slice.call(e.dataTransfer.files));
    });
  }

  form.addEventListener("submit", function (e) {
    if (e.defaultPrevented) return;
    // Disable after the browser has started sending, so the form data is still included.
    window.setTimeout(function () {
      button.disabled = true;
      button.textContent = "Uploading...";
      busy.hidden = false;
    }, 0);
  });
})();
