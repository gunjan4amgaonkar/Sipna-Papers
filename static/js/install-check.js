// Shows, in plain lines, everything Chrome needs before it offers "Install app". Used to find out why a phone does not get it.
(function () {
  var out = document.getElementById("out"), lines = {}, t0 = Date.now();
  function set(k, v) { lines[k] = v; out.textContent = Object.keys(lines).map(function (x) { return x + ": " + lines[x]; }).join("\n"); }
  set("browser", navigator.userAgent);
  set("secure page (https)", String(window.isSecureContext));
  set("opened as installed app", String((window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true));
  set("touch screen / small screen", String((navigator.maxTouchPoints || 0) > 0) + " / " + Math.min(screen.width, screen.height) + "px");
  set("looks like desktop site on a phone", String((navigator.maxTouchPoints || 0) > 0 && Math.min(screen.width, screen.height) < 700 && !/Mobile/i.test(navigator.userAgent)));
  if (navigator.storage && navigator.storage.estimate) navigator.storage.estimate().then(function (e) { set("storage quota (private tab is tiny)", Math.round((e.quota || 0) / 1048576) + " MB"); });
  fetch("/manifest.webmanifest").then(function (r) { set("manifest", r.status + " " + r.headers.get("content-type")); return r.json(); })
    .then(function (m) { set("manifest start_url / display", m.start_url + " / " + m.display); }).catch(function (e) { set("manifest", "failed " + e); });
  ["/static/icons/icon-192.png", "/static/icons/icon-512.png"].forEach(function (u) {
    fetch(u).then(function (r) { set("icon " + u.split("/").pop(), String(r.status)); }).catch(function () { set("icon " + u.split("/").pop(), "failed"); });
  });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").then(function () { return navigator.serviceWorker.ready; })
      .then(function (reg) { set("service worker", "active (" + (reg.active && reg.active.state) + ")"); }).catch(function (e) { set("service worker", "FAILED " + e); });
  } else set("service worker", "not supported");
  if (navigator.getInstalledRelatedApps) navigator.getInstalledRelatedApps().then(function (a) { set("already installed (related apps)", String(a.length)); }).catch(function () {});
  set("install box offered by Chrome", "not yet");
  window.addEventListener("sp-install-ready", function () { set("install box offered by Chrome", "YES after " + Math.round((Date.now() - t0) / 1000) + " s"); });
  window.setInterval(function () { if (!window.spInstallEvent) set("install box offered by Chrome", "NO, waited " + Math.round((Date.now() - t0) / 1000) + " s"); }, 1000);
  document.getElementById("go").addEventListener("click", function () {
    if (window.spInstallEvent) window.spInstallEvent.prompt(); else set("try", "Chrome has not offered the install box on this phone");
  });
})();
