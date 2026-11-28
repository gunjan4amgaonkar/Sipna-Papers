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

  // ---------------------------------------------------------------- crop each photo before adding it
  var CROPPABLE = /^image\/(jpeg|png|webp)$/;
  var cropQueue = [], cropping = false, cropDone = null;

  function openCropper(file, done) {
    var url = URL.createObjectURL(file);
    var box = document.createElement("div");
    box.className = "crop";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", "Crop the photo");
    box.innerHTML =
      '<p class="crop-hint">Drag the corners to fit the paper.<br><small>Keep the top part (college name, course code, exam) inside the box.</small></p>' +
      '<div class="crop-stage"><img class="crop-img" alt="">' +
      '<div class="crop-sel"><b class="g1"></b><b class="g2"></b><b class="g3"></b><b class="g4"></b>' +
      '<i data-h="nw"></i><i data-h="ne"></i><i data-h="sw"></i><i data-h="se"></i>' +
      '<i data-h="n"></i><i data-h="s"></i><i data-h="w"></i><i data-h="e"></i></div></div>' +
      '<div class="crop-bar">' +
      '<button type="button" class="btn btn-quiet" data-a="left" aria-label="Rotate left">⟲</button>' +
      '<button type="button" class="btn btn-quiet" data-a="right" aria-label="Rotate right">⟳</button>' +
      '<button type="button" class="btn btn-quiet" data-a="skip">Whole photo</button>' +
      '<button type="button" class="btn" data-a="ok">Crop and add</button></div>';
    var img = box.querySelector(".crop-img"), sel = box.querySelector(".crop-sel");
    document.body.appendChild(box);
    document.body.classList.add("crop-open");
    var r = { x: 0, y: 0, w: 0, h: 0 };   // selection in displayed-image pixels
    var MIN = 80;

    function paint() {
      sel.style.left = r.x + "px"; sel.style.top = r.y + "px";
      sel.style.width = r.w + "px"; sel.style.height = r.h + "px";
    }
    function finish(result) {
      document.body.classList.remove("crop-open");
      box.remove();
      URL.revokeObjectURL(url);
      if (curUrl !== url) URL.revokeObjectURL(curUrl);
      done(result);
    }
    img.onload = function () {
      var dw = img.clientWidth, dh = img.clientHeight, m = Math.min(dw, dh) * 0.04;
      r = { x: m, y: m, w: dw - 2 * m, h: dh - 2 * m };
      MIN = Math.max(80, Math.round(Math.min(dw, dh) * 0.3));   // cannot crop down to a sliver
      paint();
    };
    img.onerror = function () { finish(file); };
    img.src = url;
    var rotated = null, curUrl = url, turns = 0;   // rotated = Blob of the turned photo

    function rotate(dir) {
      var c = document.createElement("canvas");
      c.width = img.naturalHeight; c.height = img.naturalWidth;
      var ctx = c.getContext("2d");
      ctx.translate(c.width / 2, c.height / 2);
      ctx.rotate(dir * Math.PI / 2);
      ctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
      c.toBlob(function (blob) {
        if (!blob) return;
        if (curUrl !== url) URL.revokeObjectURL(curUrl);
        rotated = blob; turns += 1;
        curUrl = URL.createObjectURL(blob);
        img.src = curUrl;          // onload resets the selection to the whole photo
      }, "image/jpeg", 0.92);
    }

    var drag = null;
    sel.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      drag = { mode: e.target.getAttribute("data-h") || "move", sx: e.clientX, sy: e.clientY, r: { x: r.x, y: r.y, w: r.w, h: r.h } };
      sel.setPointerCapture(e.pointerId);
    });
    sel.addEventListener("pointermove", function (e) {
      if (!drag) return;
      var dx = e.clientX - drag.sx, dy = e.clientY - drag.sy, o = drag.r;
      var W = img.clientWidth, H = img.clientHeight;
      var x1 = o.x, y1 = o.y, x2 = o.x + o.w, y2 = o.y + o.h;
      if (drag.mode === "move") {
        var nx = Math.max(0, Math.min(W - o.w, o.x + dx)), ny = Math.max(0, Math.min(H - o.h, o.y + dy));
        x1 = nx; y1 = ny; x2 = nx + o.w; y2 = ny + o.h;
      } else {
        if (drag.mode.indexOf("w") >= 0) x1 = Math.max(0, Math.min(x2 - MIN, o.x + dx));
        if (drag.mode.indexOf("e") >= 0) x2 = Math.min(W, Math.max(x1 + MIN, o.x + o.w + dx));
        if (drag.mode.indexOf("n") >= 0) y1 = Math.max(0, Math.min(y2 - MIN, o.y + dy));
        if (drag.mode.indexOf("s") >= 0) y2 = Math.min(H, Math.max(y1 + MIN, o.y + o.h + dy));
      }
      r = { x: x1, y: y1, w: x2 - x1, h: y2 - y1 };
      paint();
    });
    ["pointerup", "pointercancel"].forEach(function (ev) { sel.addEventListener(ev, function () { drag = null; }); });

    box.addEventListener("click", function (e) {
      var a = e.target.getAttribute && e.target.getAttribute("data-a");
      if (a === "left") return rotate(-1);
      if (a === "right") return rotate(1);
      if (a === "skip") {
        if (!rotated) return finish(file);
        return finish(new File([rotated], file.name.replace(/\.[^.]*$/, "") + "-rotated.jpg", { type: "image/jpeg", lastModified: Date.now() }));
      }
      if (a !== "ok") return;
      var k = img.naturalWidth / img.clientWidth;
      var sx = Math.round(r.x * k), sy = Math.round(r.y * k);
      var sw = Math.min(img.naturalWidth - sx, Math.round(r.w * k)), sh = Math.min(img.naturalHeight - sy, Math.round(r.h * k));
      if (sw < 20 || sh < 20) return finish(file);
      var canvas = document.createElement("canvas");
      canvas.width = sw; canvas.height = sh;
      canvas.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, sw, sh);
      canvas.toBlob(function (blob) {
        if (!blob) return finish(file);
        var name = file.name.replace(/\.[^.]*$/, "") + "-cropped.jpg";
        finish(new File([blob], name, { type: "image/jpeg", lastModified: Date.now() }));
      }, "image/jpeg", 0.92);
    });
  }

  function nextCrop() {
    if (cropping) return;
    var f = cropQueue.shift();
    if (!f) { if (cropDone) { var cb = cropDone; cropDone = null; cb(); } return; }
    cropping = true;
    openCropper(f.file, function (result) {
      cropping = false;
      f.out(result);
      nextCrop();
    });
  }

  // Shrink big photos in the browser (same size the server keeps), so they upload fast on mobile data.
  var SHRINK_EDGE = 1700, SHRINK_OVER = 300 * 1024;
  function shrink(file) {
    return new Promise(function (resolve) {
      if (!file || !CROPPABLE.test(file.type) || file.size <= SHRINK_OVER || !window.HTMLCanvasElement) return resolve(file);
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () {
        try {
          var w = im.naturalWidth, h = im.naturalHeight, k = Math.min(1, SHRINK_EDGE / Math.max(w, h));
          var c = document.createElement("canvas");
          c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
          var ctx = c.getContext("2d");
          ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
          ctx.drawImage(im, 0, 0, c.width, c.height);
          c.toBlob(function (blob) {
            URL.revokeObjectURL(url);
            if (!blob || blob.size >= file.size) return resolve(file);
            resolve(new File([blob], file.name.replace(/\.[^.]*$/, "") + ".jpg", { type: "image/jpeg", lastModified: file.lastModified }));
          }, "image/jpeg", 0.8);
        } catch (e) { URL.revokeObjectURL(url); resolve(file); }
      };
      im.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
      im.src = url;
    });
  }

  function addPicked(picked) {
    var ready = [];
    picked.forEach(function (f, i) {
      if (CROPPABLE.test(f.type) && typeof File !== "undefined" && window.HTMLCanvasElement) {
        cropQueue.push({ file: f, out: function (res) { ready[i] = res; } });
      } else {
        ready[i] = f;
      }
    });
    cropDone = function () {
      Promise.all(ready.map(shrink)).then(function (done) {
        done.forEach(function (f) { if (f && !held.some(function (h) { return sameFile(h, f); })) held.push(f); });
        syncInput(); render();
      });
    };
    nextCrop();
    if (!cropQueue.length && !cropping && cropDone) { var cb = cropDone; cropDone = null; cb(); }
  }

  input.addEventListener("change", function () {
    var picked = Array.prototype.slice.call(input.files || []);
    if (canSet) {
      addPicked(picked);
      syncInput();   // keeps previously added files while the crop screen is open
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
