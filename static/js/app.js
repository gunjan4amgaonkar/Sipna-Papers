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
  // The install button is always there (unless the app is already open as an installed app). One tap opens the
  // browser's own install box when it is ready; otherwise a short sheet shows the two taps this phone or browser needs.
  var installBtn = $("#install-btn"), helpSheet = $("#install-help");
  var asApp = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
  // Hidden once the app is installed: inside the installed app, and in the browser after the install finished.
  // If the browser offers the install again (for example after uninstalling), the button comes back by itself.
  var wasInstalled = false;
  try { if (asApp) localStorage.setItem("sp_installed", "1"); wasInstalled = !!localStorage.getItem("sp_installed"); } catch (e) {}
  if (installBtn) installBtn.hidden = !!(asApp || wasInstalled);
  // No instruction sheet: when the browser is not ready to install, a short bubble under the icon says so.
  function installHelp() {
    var ua = navigator.userAgent || "", text;
    if (/FBAN|FBAV|Instagram|WhatsApp|Line\/|; wv\)/i.test(ua)) text = "Open this page in Chrome to install";
    else if (/iPhone|iPad|iPod/i.test(ua)) text = "Share \u25B8 Add to Home Screen";
    else text = "Almost ready \u2014 tap again in a moment";
    tipUnder(text, 3000);
  }
  function closeHelp() { if (helpSheet) helpSheet.hidden = true; }
  // Chrome only offers the install box in a normal tab on the phone version of the site, so say which one is wrong.
  function whyNotReady() {
    var ua = navigator.userAgent || "", touch = (navigator.maxTouchPoints || 0) > 0 && Math.min(screen.width, screen.height) < 700;
    if (touch && !/Mobile/i.test(ua)) return Promise.resolve("Chrome is showing the desktop site. Turn off \u201cDesktop site\u201d in the Chrome menu, then tap again.");
    var done = function (priv) {
      return priv ? "This is a private (incognito) tab. Open the site in a normal Chrome tab, then tap again."
                  : "Install box not ready yet. Reload the page and tap again. Already installed? Open Papers from your home screen.";
    };
    if (navigator.storage && navigator.storage.estimate) {
      return navigator.storage.estimate().then(function (e) { return done(e && e.quota && e.quota < 130 * 1024 * 1024); }, function () { return done(false); });
    }
    return Promise.resolve(done(false));
  }
  function startInstall(ev) {
    // The browser's own one-tap confirm. Whatever happens, the person sees an answer under the icon.
    var p;
    try { p = ev.prompt(); } catch (e) { p = Promise.reject(e); }
    window.spInstallEvent = null;                            // Chrome allows one prompt per event; a new one arrives later
    Promise.resolve(p).then(function () { return ev.userChoice; }).then(function (r) {
      if (r && r.outcome === "accepted") tipUnder("Installing\u2026 \u2713", 3000);
      else tipUnder("Install cancelled. Tap the icon again when you want it.", 3500);
    }, function (err) {
      tipUnder("Chrome could not open the install box (" + ((err && (err.name || err.message)) || "unknown") + "). Reload the page and tap again.", 7000);
    });
  }
  var pendingTap = 0, notReadyTimer = null;
  function markReady() {
    if (!installBtn) return;
    if (!asApp) { installBtn.hidden = false; try { localStorage.removeItem("sp_installed"); } catch (e) {} }   // offered again: not installed
    installBtn.classList.add("ready");
  }
  if (window.spInstallEvent) markReady();
  // Chrome sometimes says "installable" a few seconds after the page opens. If the person already tapped, go on straight
  // away (a tap stays valid for about 5 seconds); if the tap is older, say it is ready now.
  window.addEventListener("sp-install-ready", function () {
    markReady();
    window.clearTimeout(notReadyTimer);
    var waited = Date.now() - pendingTap;
    if (!pendingTap) return;
    if (waited < 4500) { hideTip(); startInstall(window.spInstallEvent); }
    else if (waited < 120000) tipUnder("Ready \u2014 tap the icon now", 4000);
    pendingTap = 0;
  });
  if (installBtn) {
    installBtn.addEventListener("click", function () {
      if (asApp) return tipUnder("You are using the app already \u2713", 3000);
      if (window.spInstallEvent) return startInstall(window.spInstallEvent);
      pendingTap = Date.now();
      tipUnder("Getting the app ready\u2026", 4500);
      window.clearTimeout(notReadyTimer);
      notReadyTimer = window.setTimeout(function () {
        if (window.spInstallEvent) return;
        var ua = navigator.userAgent || "";
        if (/iPhone|iPad|iPod|FBAN|FBAV|Instagram|WhatsApp|Line\/|; wv\)/i.test(ua)) { pendingTap = 0; return installHelp(); }   // no install box exists there
        whyNotReady().then(function (why) { tipUnder(why + " (Stay on this page: it will say when it is ready.)", 6000); });
      }, 4600);
    });
  }
  if (helpSheet) {
    helpSheet.addEventListener("click", function (e) { if (e.target === helpSheet || (e.target.id === "ih-close")) closeHelp(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeHelp(); });
  }
  window.addEventListener("appinstalled", function () {
    closeHelp();
    try { localStorage.setItem("sp_installed", "1"); } catch (e) {}
    if (installBtn) { hideTip(); installBtn.hidden = true; }
  });

  // A short nudge, once per visit: "install the app". It waits until the opening animation is finished.
  function overlayRunning() {
    var cs = document.querySelectorAll("canvas"), i;
    for (i = 0; i < cs.length; i++) if (cs[i].style.zIndex === "2147483647") return true;
    return false;
  }
  // A small bubble that sits right under the install icon, with an arrow pointing at it.
  var tipEl = null, tipTimer = null;
  function tipUnder(msg, ms) {
    if (!installBtn || installBtn.hidden) return;
    if (!tipEl) {
      tipEl = document.createElement("div"); tipEl.className = "install-tip"; tipEl.setAttribute("role", "status");
      document.body.appendChild(tipEl);
    }
    tipEl.textContent = msg; tipEl.hidden = false;
    var r = installBtn.getBoundingClientRect(), vw = document.documentElement.clientWidth, w = tipEl.offsetWidth;
    var center = r.left + r.width / 2, left = Math.max(8, Math.min(vw - w - 8, center - w / 2));
    tipEl.style.top = Math.round(r.bottom + 12) + "px";
    tipEl.style.left = Math.round(left) + "px";
    tipEl.style.setProperty("--arrow", Math.round(center - left) + "px");
    installBtn.classList.add("nudge");
    window.clearTimeout(tipTimer);
    tipTimer = window.setTimeout(function () { tipEl.hidden = true; installBtn.classList.remove("nudge"); }, ms || 3000);
  }
  // Shown every time the site is opened (not again for each page you open inside it). Inside the installed app it
  // says thanks instead, so it is always there to see.
  function hideTip() { window.clearTimeout(tipTimer); if (tipEl) tipEl.hidden = true; if (installBtn) installBtn.classList.remove("nudge"); }
  function installNudge() {
    if (!installBtn) return;
    try { if (document.referrer && new URL(document.referrer).host === location.host) return; } catch (e) {}
    tipUnder(asApp ? "Thanks for using the app \u2713" : "Install the app for faster, smoother use", 3000);
  }
  (function waitQuiet() {
    var quiet = 0, ticks = 0;
    (function tick() {
      ticks++;
      quiet = overlayRunning() ? 0 : quiet + 300;
      if (quiet >= 900 || ticks > 50) return window.setTimeout(installNudge, 300);
      window.setTimeout(tick, 300);
    })();
  })();

  // ---------------------------------------------------------------- toast
  var toastEl = $("#toast");
  var toastTimer = null;
  function toast(msg, ms) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, ms || 1800);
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


  // ---------------------------------------------------------------- fast navigation: tap feedback + prefetch
  (function () {
    var bar = document.createElement("div");
    bar.className = "navbar"; bar.setAttribute("aria-hidden", "true");
    document.body.appendChild(bar);
    function local(a) {
      if (!a || !a.href || a.target === "_blank" || a.hasAttribute("download")) return false;
      var u = new URL(a.href, location.href);
      if (u.origin !== location.origin || /^\/(paper|admin|static)\b/.test(u.pathname)) return false;
      if (u.pathname === location.pathname && u.search === location.search) return false;
      return true;
    }
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a");
      if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button > 0 || !local(a)) return;
      requestAnimationFrame(function () { bar.classList.add("on"); });
    });
    window.addEventListener("pageshow", function () { bar.classList.remove("on"); });
    var done = {};
    function prefetch(a) {
      if (!local(a) || done[a.href] || (navigator.connection && navigator.connection.saveData)) return;
      done[a.href] = 1;
      var l = document.createElement("link");
      l.rel = "prefetch"; l.href = a.href; l.as = "document";
      document.head.appendChild(l);
    }
    ["pointerdown", "touchstart", "mouseover"].forEach(function (ev) {
      document.addEventListener(ev, function (e) { prefetch(e.target.closest && e.target.closest("a")); }, { passive: true });
    });
    // Warm up the main buttons and the first links on the page once the browser is idle.
    var idle = window.requestIdleCallback || function (f) { return setTimeout(f, 800); };
    idle(function () {
      $$(".tab, .nav-link, .semrow, .semchip, .tile").slice(0, 14).forEach(prefetch);
    });
  })();

  // ---------------------------------------------------------------- "Reimagined." types itself in, then sparkles
  // Waits for the opening animation (a full-screen canvas on top of the page) so the moment is not hidden.
  (function () {
    var wrap = document.querySelector("[data-type]");
    if (!wrap) return;
    var out = wrap.querySelector(".type-text"), ghost = wrap.querySelector(".type-ghost"), word = ghost ? ghost.textContent : "";
    function finish() { wrap.classList.remove("typing"); wrap.classList.add("done"); }
    if (!out || !word || reduceMotion) return finish();
    function covered() {
      var cs = document.querySelectorAll("canvas"), i, z;
      for (i = 0; i < cs.length; i++) {
        z = cs[i].style.zIndex;
        if (z === "2147483647" && cs[i].style.opacity !== "0") return true;
      }
      return false;
    }
    function type() {
      var i = 0;
      wrap.classList.add("typing");
      (function next() {
        i += 1;
        out.textContent = word.slice(0, i);
        if (i < word.length) setTimeout(next, 80 + Math.random() * 70);
        else setTimeout(finish, 420);
      })();
    }
    var waited = 0;
    (function wait() {
      if (covered() && waited < 12000) { waited += 150; setTimeout(wait, 150); return; }
      setTimeout(type, waited ? 420 : 1150);         // right after "Your Academic Archive," has come in
    })();
  })();

  // ---------------------------------------------------------------- count-up numbers
  // Each number counts up when it is on screen, after the home page opening has uncovered the page, and in step
  // with its card sharpening into view (the card's CSS animation delay).
  (function () {
    var els = $$("[data-count]").filter(function (el) {
      var n = parseInt(el.getAttribute("data-count"), 10);
      return isFinite(n) && n >= 2 && !reduceMotion;
    });
    if (!els.length) return;
    var shownAt = 0;
    function run(el) {
      var target = parseInt(el.getAttribute("data-count"), 10), start = null, dur = 900;
      function frame(t) {
        if (start === null) start = t;
        var p = Math.min(1, (t - start) / dur);
        el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    }
    function later(el) {
      var host = el.closest(".stat4, .pill"), wait = 0;
      if (host) wait = (parseFloat(getComputedStyle(host).animationDelay) || 0) * 1000 + 250 - (Date.now() - shownAt);
      setTimeout(function () { run(el); }, Math.max(0, wait));
    }
    function go() {
      shownAt = Date.now();
      if (!("IntersectionObserver" in window)) return els.forEach(later);
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { if (e.isIntersecting) { io.unobserve(e.target); later(e.target); } });
      }, { threshold: 0.5 });
      els.forEach(function (el) { io.observe(el); });
    }
    els.forEach(function (el) { el.textContent = "0"; });
    if (document.documentElement.classList.contains("sp-opening")) {
      var started = false;
      var once = function () { if (!started) { started = true; go(); } };
      window.addEventListener("sp-reveal", once);
      setTimeout(once, 4200);
    } else go();
  })();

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

  // ---------------------------------------------------------------- WhatsApp share: the message always carries the app's own link
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-wa]");
    if (!b) return;
    var url = location.origin + (b.getAttribute("data-path") || location.pathname);
    var msg = (b.getAttribute("data-text") || "Sipna Papers:") + "\n" + url;
    window.open("https://wa.me/?text=" + encodeURIComponent(msg), "_blank", "noopener");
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

  // ---------------------------------------------------------------- a just-added paper glows on its subject page
  (function () {
    var qs = new URLSearchParams(location.search), exam = qs.get("new"), awake = qs.has("awake");
    if (exam || awake) {
      qs.delete("new"); qs.delete("awake");
      var clean = location.pathname + (qs.toString() ? "?" + qs.toString() : "") + location.hash;
      try { history.replaceState(null, "", clean); } catch (e) {}
    }
    if (!exam || !/^[A-Z0-9]{3,5}$/.test(exam)) return;
    var sec = document.getElementById(exam);
    var first = sec && sec.querySelector("li.paper");
    if (first) { first.classList.add("just-added"); window.setTimeout(function () { first.classList.remove("just-added"); }, 6000); }
  })();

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

  // ---------------------------------------------------------------- details form (when the paper could not be read)
  var yearSel = document.getElementById("m-year"), branchSel = document.getElementById("m-branch");
  if (yearSel && branchSel) {
    var kindField = document.getElementById("m-kind-field"), kindSel = document.getElementById("m-kind");
    var syncBranch = function () {
      var first = yearSel.value === "1";
      Array.prototype.forEach.call(branchSel.options, function (o) {
        if (!o.value) return;
        var ok = yearSel.value === "" || (first ? o.value === "ASH" : o.value !== "ASH");
        o.hidden = !ok; o.disabled = !ok;
      });
      if (branchSel.selectedOptions[0] && branchSel.selectedOptions[0].disabled) branchSel.value = first ? "ASH" : "";
    };
    var syncKind = function () {
      if (!kindField) return;
      var first = yearSel.value === "1";
      kindField.hidden = first || yearSel.value === "";
      if (first && kindSel) kindSel.value = "";
    };
    // OE and MDM are one list per semester, so the department does not matter and is not asked.
    var branchField = branchSel.closest(".field"), branchWasRequired = branchSel.required;
    var syncMdm = function () {
      var mdm = !!kindSel && (kindSel.value === "MDM" || kindSel.value === "OE" || kindSel.value === "PEC") && kindField && !kindField.hidden;
      if (branchField) branchField.hidden = mdm;
      branchSel.required = branchWasRequired && !mdm;
    };
    if (kindSel) kindSel.addEventListener("change", function () { syncBranch(); syncMdm(); });
    var groupField = document.getElementById("m-group-field"), groupSel = document.getElementById("m-group");
    var syncGroup = function () {
      if (!groupField) return;
      var first = yearSel.value === "1";
      groupField.hidden = !first;
      if (groupSel) groupSel.required = first;
      if (!first && groupSel) groupSel.value = "";
    };
    yearSel.addEventListener("change", function () { syncKind(); syncBranch(); syncGroup(); syncMdm(); });
    syncKind();
    syncBranch();
    syncMdm();
    syncGroup();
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

  function mb(bytes) { return bytes < 1048576 ? Math.max(1, Math.round(bytes / 1024)) + " KB" : (bytes / 1048576).toFixed(1) + " MB"; }
  function sameFile(a, b) { return a.name === b.name && a.size === b.size && a.lastModified === b.lastModified; }

  function syncInput() {
    if (!canSet) return;
    try {
      var dt = new DataTransfer();
      held.forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
    } catch (e) { canSet = false; }
  }

  var wasReady = false;
  function render() {
    list.textContent = "";
    var total = 0;
    held.forEach(function (f, idx) {
      total += f.size;
      var li = document.createElement("li");
      var ico = document.createElement("span"); ico.className = "f-ico"; ico.innerHTML = f.type === "application/pdf"      // line icons, same style as the rest of the app
        ? '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H6v18h12V7zM14 3v4h4"/></svg>'
        : '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5h16v14H4zM4 15l4.5-4.5 4 4 3-3L20 15M15 8.5h.01"/></svg>';
      var name = document.createElement("span"); name.className = "f-name";
      name.textContent = f.type === "application/pdf" ? "PDF" : "Photo";
      var size = document.createElement("span"); size.className = "f-size"; size.textContent = f.spSaved ? mb(f.spSaved.to) + " (was " + mb(f.spSaved.from) + ")" : mb(f.size);
      name.appendChild(size);
      var wrap = document.createElement("span"); wrap.className = "f-wrap"; wrap.appendChild(ico);
      li.appendChild(wrap); li.appendChild(name);
      if (canSet) {
        // the remove button sits on the top-left corner of the file's icon
        var x = document.createElement("button");
        x.type = "button"; x.className = "f-x"; x.textContent = "×"; x.setAttribute("aria-label", "Remove this file");
        x.addEventListener("click", function () { held.splice(idx, 1); syncInput(); render(); buzz(8); });
        wrap.appendChild(x);
      }
      list.appendChild(li);
    });
    var problems = [];
    if (held.length > MAX_FILES) problems.push("Please keep it to " + MAX_FILES + " files or fewer.");
    if (total > MAX_TOTAL) problems.push("These files total " + mb(total) + ". The limit is 40 MB, so remove some or choose smaller photos.");
    warning.hidden = problems.length === 0;
    warning.textContent = problems.join(" ");
    button.disabled = problems.length > 0 || preparing > 0;
    button.textContent = preparing > 0 ? "Preparing your photo…" : "Upload paper";
    // the Upload button blinks as soon as there is something to upload, and comes into view if it was below the screen
    var ready = held.length > 0 && !button.disabled;
    button.classList.toggle("blink", ready);
    if (ready && !wasReady && !reduceMotion) {
      var rc = button.getBoundingClientRect();
      if (rc.bottom > window.innerHeight - 90) { try { button.scrollIntoView({ block: "center", behavior: "smooth" }); } catch (e) {} }
    }
    wasReady = ready;
    meter.hidden = held.length === 0;
    meter.classList.toggle("over", total > MAX_TOTAL);
    meterFill.style.width = Math.min(100, Math.round((total / MAX_TOTAL) * 100)) + "%";
    var title = zone && zone.querySelector(".dz-title");
    if (title) title.textContent = preparing > 0 ? "Preparing your photo…" : (held.length ? "Add more pages" : "Tap to add the paper");
    input.required = held.length === 0 && preparing === 0;
  }

  // ---------------------------------------------------------------- compress every photo the moment it is picked
  // Each big photo is turned into a clean grey page (shadows flattened, paper white) and made much smaller right here
  // in the browser, so little is uploaded. It keeps the full detail (long side up to 2400 px): the server makes the final small,
  // sharp page from it. Small files are left alone. If anything goes wrong the original photo is used.
  var IMG_TYPE = /^image\/(jpeg|png|webp)$/;
  var MAX_BYTES = 330000, MIN_BYTES = 150000, SKIP_UNDER = 260000, WORK_EDGE = 2400;

  function cleanGray(ctx, w, h) {
    // grey + simple shadow flattening: divide by a blurred copy, then stretch so paper = white and ink = black
    var img = ctx.getImageData(0, 0, w, h), d = img.data, n = w * h, i, g = new Uint8ClampedArray(n);
    for (i = 0; i < n; i++) g[i] = (d[i * 4] * 77 + d[i * 4 + 1] * 150 + d[i * 4 + 2] * 29) >> 8;
    var sw = Math.max(1, Math.round(w / 16)), sh = Math.max(1, Math.round(h / 16));
    var sc = document.createElement("canvas"); sc.width = sw; sc.height = sh;
    var sx = sc.getContext("2d"); sx.drawImage(ctx.canvas, 0, 0, sw, sh);
    var sd = sx.getImageData(0, 0, sw, sh).data, bg = new Float32Array(sw * sh), x, y;
    for (i = 0; i < sw * sh; i++) bg[i] = (sd[i * 4] * 77 + sd[i * 4 + 1] * 150 + sd[i * 4 + 2] * 29) >> 8;
    var mx = new Float32Array(sw * sh);                       // 5x5 max filter = the paper brightness around each spot
    for (y = 0; y < sh; y++) for (x = 0; x < sw; x++) {
      var m = 0;
      for (var yy = Math.max(0, y - 2); yy <= Math.min(sh - 1, y + 2); yy++)
        for (var xx = Math.max(0, x - 2); xx <= Math.min(sw - 1, x + 2); xx++) if (bg[yy * sw + xx] > m) m = bg[yy * sw + xx];
      mx[y * sw + x] = Math.max(m, 40);
    }
    for (y = 0; y < h; y++) {
      var fy = Math.min(sh - 1, y * sh / h), y0 = Math.floor(fy), y1 = Math.min(sh - 1, y0 + 1), ty = fy - y0;
      for (x = 0; x < w; x++) {
        var fx = Math.min(sw - 1, x * sw / w), x0 = Math.floor(fx), x1 = Math.min(sw - 1, x0 + 1), tx = fx - x0;
        var b = (mx[y0 * sw + x0] * (1 - tx) + mx[y0 * sw + x1] * tx) * (1 - ty) + (mx[y1 * sw + x0] * (1 - tx) + mx[y1 * sw + x1] * tx) * ty;
        var v = Math.min(1, g[y * w + x] / b) * 255;
        v = (v - 70) * (255 / (232 - 70));
        g[y * w + x] = v < 0 ? 0 : v > 255 ? 255 : v;
      }
    }
    for (i = 0; i < n; i++) { d[i * 4] = d[i * 4 + 1] = d[i * 4 + 2] = g[i]; d[i * 4 + 3] = 255; }
    ctx.putImageData(img, 0, 0);
  }

  function toBlob(c, q) { return new Promise(function (r) { c.toBlob(r, "image/jpeg", q); }); }

  // The size search below is the compress-to-kb library (MIT, (c) 2026 teasoup90), loaded only when a photo is picked.
  var libPromise = null;
  function lib() {
    if (!libPromise) libPromise = import("/static/js/compress-to-kb.js?v=1").catch(function () { return null; });
    return libPromise;
  }

  // The stored page is built right here (1-bit fax-style G4, the same sharp page the server used to make slowly) together
  // with the small copy the AI reads, so the upload is only ~100 KB and the server just files it.
  var G4_INK = 150, AI_EDGE = 1200;
  var g4Promise = null;
  function g4lib() {
    if (!g4Promise) g4Promise = import("/static/js/jb2.js?v=1").catch(function () { return null; });
    return g4Promise;
  }
  function scaled(src, edge) {
    var k = Math.min(1, edge / Math.max(src.width, src.height));
    if (k === 1) return src;
    var c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(src.width * k)); c.height = Math.max(1, Math.round(src.height * k));
    var x = c.getContext("2d", { willReadFrequently: true }); x.imageSmoothingQuality = "high"; x.drawImage(src, 0, 0, c.width, c.height);
    return c;
  }
  // The sharpest black-and-white page that fits in about 30 KB: start at the full working size and, if it is bigger,
  // step down to the size that should fit (the coded size follows the pixel count closely, so two or three tries do it).
  var PAGE_GOAL = 30000, PAGE_LIMIT = 60000, PAGE_MIN_EDGE = 1400;
  function buildPage(jb, src) {
    var edge = WORK_EDGE, last = null, tries = 0;
    while (tries++ < 4) {
      var c = scaled(src, edge);
      var d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data, n = c.width * c.height, px = new Uint8Array(n), j;
      for (j = 0; j < n; j++) px[j] = d[j * 4] < G4_INK ? 1 : 0;
      last = { data: jb.encodeJB2(px, c.width, c.height), w: c.width, h: c.height };
      if (last.data.length <= PAGE_GOAL) return last;
      var next = Math.max(PAGE_MIN_EDGE, Math.floor(Math.max(c.width, c.height) * PAGE_GOAL / last.data.length * 0.97 / 50) * 50);
      if (next >= Math.max(c.width, c.height)) break;
      edge = next;
    }
    return last && last.data.length <= PAGE_LIMIT ? last : null;     // not plain text (a photo or diagram): the server handles it
  }

  // A PDF is read here too (Mozilla's PDF.js, loaded only when a PDF is picked): each page is drawn, cleaned and built
  // into the same finished page, so the server never has to draw PDF pages on its slow free CPU.
  var pdfPromise = null;
  function pdfLib() {
    if (!pdfPromise) pdfPromise = import("/static/js/vendor/pdf.min.js?v=1").then(function (m) {
      m.GlobalWorkerOptions.workerSrc = "/static/js/vendor/pdf.worker.min.js?v=1"; return m;
    }).catch(function () { return null; });
    return pdfPromise;
  }
  function preparePdf(file) {
    return new Promise(function (resolve) {
      if (!file || file.type !== "application/pdf" || !window.HTMLCanvasElement || file.size > 40 * 1024 * 1024) return resolve(file);
      var done = false, timer = window.setTimeout(function () { give(file); }, 90000);
      function give(f) { if (done) return; done = true; window.clearTimeout(timer); resolve(f); }
      Promise.all([pdfLib(), g4lib()]).then(function (libs) {
        var pdfjs = libs[0], g4 = libs[1];
        if (!pdfjs || !g4) return give(file);
        var task = null;
        return file.arrayBuffer().then(function (buf) { task = pdfjs.getDocument({ data: new Uint8Array(buf) }); return task.promise; }).then(function (doc) {
          if (doc.numPages > 15) { task.destroy(); return give(file); }
          var out = [];
          function next(i) {
            if (i > doc.numPages) return Promise.resolve(out);
            return doc.getPage(i).then(function (pg) {
              var v0 = pg.getViewport({ scale: 1 }), k = WORK_EDGE / Math.max(v0.width, v0.height), vp = pg.getViewport({ scale: k });
              var c = document.createElement("canvas"); c.width = Math.max(1, Math.round(vp.width)); c.height = Math.max(1, Math.round(vp.height));
              var x = c.getContext("2d", { willReadFrequently: true }); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height);
              return pg.render({ canvasContext: x, viewport: vp }).promise.then(function () {
                pg.cleanup();
                cleanGray(x, c.width, c.height);
                var page = buildPage(g4, c);
                if (!page) { if (window.console) console.info("PDF page " + i + " is not plain text"); return null; }   // a picture page: the server handles this PDF
                return toBlob(scaled(c, AI_EDGE), 0.55).then(function (ai) {
                  if (!ai) return null;
                  out.push({ g4: page, ai: ai });
                  return next(i + 1);
                });
              });
            });
          }
          return next(1).then(function (r) {
            task.destroy();
            if (!r || !r.length) return give(file);
            file.spPages = r;
            file.spSaved = { from: file.size, to: r.reduce(function (n, p) { return n + p.g4.data.length + p.ai.size; }, 0) };
            give(file);
          });
        });
      }).catch(function (e) { if (window.console) console.info("PDF not prepared here", e); give(file); });
    });
  }

  function prepare(file) {
    if (file && file.type === "application/pdf") return preparePdf(file);
    return new Promise(function (resolve) {
      if (!file || !IMG_TYPE.test(file.type) || !window.HTMLCanvasElement) return resolve(file);
      var url = URL.createObjectURL(file), im = new Image(), done = false;
      var timer = window.setTimeout(function () { give(file); }, 30000);
      function give(f) { if (done) return; done = true; window.clearTimeout(timer); URL.revokeObjectURL(url); resolve(f); }
      im.onload = function () {
        Promise.all([g4lib(), lib()]).then(function (libs) {
          var g4 = libs[0], m = libs[1];
          // 1. clean grey page at a sensible working size (paper white, shadows gone)
          var k = Math.min(1, WORK_EDGE / Math.max(im.naturalWidth, im.naturalHeight));
          var src = document.createElement("canvas");
          src.width = Math.max(1, Math.round(im.naturalWidth * k)); src.height = Math.max(1, Math.round(im.naturalHeight * k));
          var ctx = src.getContext("2d", { willReadFrequently: true }); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, src.width, src.height);
          ctx.drawImage(im, 0, 0, src.width, src.height);
          cleanGray(ctx, src.width, src.height);
          // 2. the finished page, built here
          var page = g4 ? buildPage(g4, src) : null;
          if (page) {
            return toBlob(scaled(src, AI_EDGE), 0.55).then(function (ai) {
              if (!ai) return give(file);
              file.spG4 = page; file.spAI = ai;
              file.spSaved = { from: file.size, to: page.data.length + ai.size };
              give(file);
            });
          }
          if (!m || file.size <= SKIP_UNDER) return give(file);
          // 3. not plain text: let the library find the best quality / size for a smooth grey picture
          var tmp = document.createElement("canvas"), tctx = tmp.getContext("2d");
          function encode(w, h, q) {
            tmp.width = w; tmp.height = h;
            tctx.imageSmoothingQuality = "high";
            tctx.drawImage(src, 0, 0, w, h);
            return toBlob(tmp, q);
          }
          return m.searchTarget(encode, src.width, src.height, {
            maxBytes: MAX_BYTES, minBytes: MIN_BYTES, minSide: 1500, maxUpscale: 1, minQuality: 0.6, maxQuality: 0.88, qualitySteps: 4, maxScaleRounds: 2
          }).then(function (r) {
            if (!r || !r.blob || r.blob.size >= file.size) return give(file);
            var f = new File([r.blob], file.name.replace(/\.[^.]*$/, "") + ".sp.jpg", { type: "image/jpeg", lastModified: file.lastModified });
            f.spSaved = { from: file.size, to: r.blob.size };
            give(f);
          });
        }).catch(function () { give(file); });
      };
      im.onerror = function () { give(file); };
      im.src = url;
    });
  }

  // Read ahead: each photo is sent to the server as soon as it is picked, so the AI reads it while the student
  // fills in the form. Failures are ignored: the normal upload still works.
  function readAhead(f) {
    try {
      if (f && f.spPages && window.fetch && window.FormData) {              // a PDF: the first pages are what the reader looks at
        f.spPages.slice(0, 3).forEach(function (p) {
          var one = new FormData(); one.append("file", p.ai, "pg.sp.ai");
          window.fetch("/upload/precheck", { method: "POST", body: one, credentials: "same-origin" }).catch(function () {});
        });
        return;
      }
      if (!f || !IMG_TYPE.test(f.type) || !window.fetch || !window.FormData) return;
      var fd = new FormData();
      if (f.spAI) fd.append("file", f.spAI, "pg.sp.ai"); else fd.append("file", f, f.name);
      window.fetch("/upload/precheck", { method: "POST", body: fd, credentials: "same-origin" }).catch(function () {});
    } catch (e) { /* ignore */ }
  }

  var preparing = 0;
  function addPicked(picked) {
    preparing += 1;
    render();
    var done = function (files) {
      files.forEach(function (f) { if (f && !held.some(function (h) { return sameFile(h, f); })) { held.push(f); readAhead(f); } });
      preparing -= 1;
      syncInput(); render();
    };
    // Whatever goes wrong while preparing, the original photos are still added.
    Promise.all(picked.map(prepare)).then(done, function () { done(picked); });
  }

  input.addEventListener("change", function () {
    var picked = Array.prototype.slice.call(input.files || []);
    if (canSet) {
      addPicked(picked);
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

  // The paper is sent without leaving the page: the reading scene plays inside the same box the paper was added in,
  // and the result opens when it is filed.
  // Wake the database while the person is still choosing the details, so the upload itself does not wait for it.
  try { if (window.fetch) window.fetch("/healthz?db=1", { cache: "no-store", credentials: "same-origin" }).catch(function () {}); } catch (e) {}
  var stage = document.getElementById("dz-stage");
  // Photos built in this browser are sent as the finished page plus the AI copy; anything else goes as the original file.
  function buildForm() {
    var fd = new FormData(form);
    var ready = function (f) { return f.spPages || (f.spG4 && f.spAI); };
    if (held.length && held.every(ready)) {
      fd.delete("files");
      var pdfs = held.filter(function (f) { return f.spPages; }), photos = held.filter(function (f) { return !f.spPages; });
      var multi = pdfs.length + (photos.length ? 1 : 0) > 1;
      var add = function (list, label) {
        if (multi) fd.append("files", new Blob([label]), "grp.sp.grp");           // each PDF is its own upload
        list.forEach(function (f) {
          (f.spPages || [{ g4: f.spG4, ai: f.spAI, meta: f }]).forEach(function (p) {
            fd.append("files", new Blob([p.g4.data], { type: "application/octet-stream" }), "pg-" + p.g4.w + "x" + p.g4.h + ".sp.jb2");
            fd.append("files", p.ai, "pg.sp.ai");
            if (p.meta) fd.append("files", p.meta.slice(0, 262144), "pg.sp.meta");   // the original's tags, so AI-made pictures are still caught
          });
        });
      };
      pdfs.forEach(function (f) { add([f], f.name || "PDF"); });
      if (photos.length) add(photos, "-");
    }
    return fd;
  }
  var JOB_PATH = /^\/upload\/job\/[A-Za-z0-9_-]+$/;
  function inPlaceUpload() {
    var field = stage.closest(".field"), cv = stage.querySelector("canvas"), pctEl = stage.querySelector("[data-pct]");
    var finished = false, cancelled = false, target = null, html = null, began = Date.now(), shown = 0, leaving = false;
    field.classList.add("uploading");
    stage.hidden = false;
    button.disabled = true; button.textContent = "Adding your paper…";
    function percent() {
      var p = finished ? 100 : 92 * (1 - Math.exp(-(Date.now() - began) / 2800));
      shown = Math.max(shown, Math.round(p)); if (pctEl) pctEl.textContent = shown;
    }
    function go() {
      if (leaving) return; leaving = true;
      if (target) { location.replace(target); return; }
      if (html !== null) { document.open(); document.write(html); document.close(); }
    }
    function fail(msg) {
      cancelled = true; field.classList.remove("uploading"); stage.hidden = true;
      button.disabled = false; button.textContent = "Upload paper";
      warning.hidden = false; warning.textContent = msg;
    }
    // the saucer takes in the little icon of each picked file (with its size), never its name
    var sceneOpts = { startClock: 0, isDone: function () { return finished; }, onEnd: go, onFrame: percent,
      cancel: function () { return cancelled; }, progress: function () { return shown; },
      items: held.map(function (f) { return { kind: f.type === "application/pdf" ? "pdf" : "image", size: mb(f.size) }; }) };
    var fancy = window.SpScene && window.SpScene(cv, sceneOpts);
    var tick = null;
    if (!fancy) { stage.classList.add("plain"); tick = window.setInterval(percent, 200); }
    function finish() { finished = true; if (tick) window.clearInterval(tick); percent(); if (!fancy || document.hidden) go(); }
    function poll(url) {
      window.fetch(url + "/status", { cache: "no-store", credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (j) {
        if (j.state === "working") { window.setTimeout(function () { poll(url); }, 300); return; }
        target = url; finish();
      }).catch(function () { window.setTimeout(function () { poll(url); }, 2000); });
    }
    window.fetch(form.action, { method: "POST", body: buildForm(), credentials: "same-origin" }).then(function (resp) {
      var path = ""; try { path = new URL(resp.url).pathname; } catch (e) {}
      if (resp.redirected && JOB_PATH.test(path)) { target = null; poll(path); return null; }
      return resp.text().then(function (h) { html = h; finish(); });
    }).catch(function () { fail("The upload did not go through. Please check your connection and try again."); });
  }

  form.addEventListener("submit", function (e) {
    if (e.defaultPrevented) return;
    if (stage && canSet && window.fetch && window.FormData && window.URL && held.length) {
      e.preventDefault();
      inPlaceUpload();
      return;
    }
    // Older browsers: the normal upload, with the full-screen scene while it is sent.
    window.setTimeout(function () {
      button.disabled = true;
      button.textContent = "Uploading...";
      busy.hidden = false;
      try { sessionStorage.setItem("sp-up", String(Date.now())); } catch (err) {}
      var cvs = busy.querySelector("canvas"), began = Date.now(), pct = busy.querySelector("[data-pct]");
      if (window.SpScene && cvs) {
        busy.classList.add("scene-on");
        var ok = window.SpScene(cvs, { startClock: 0, isDone: function () { return false; },
          onFrame: function () { if (pct) pct.textContent = Math.round(92 * (1 - Math.exp(-(Date.now() - began) / 2800))); } });
        if (!ok) busy.classList.remove("scene-on");
      }
    }, 0);
  });
})();
