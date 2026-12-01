// Shown by the service worker while the server is starting up. It waits for the server, then opens the real page.
(function () {
  var started = Date.now(), slow = document.getElementById("slow");
  function open() {
    var u = new URL(location.href);
    u.searchParams.set("awake", "1");          // tells the service worker not to show this screen again
    location.replace(u.toString());
  }
  function ask() {
    var ctl = window.AbortController ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, 9000) : null;
    fetch("/healthz", { cache: "no-store", signal: ctl ? ctl.signal : undefined }).then(function (r) {
      if (timer) clearTimeout(timer);
      if (r.ok) open(); else setTimeout(ask, 1500);
    }).catch(function () { if (timer) clearTimeout(timer); setTimeout(ask, 1500); });
  }
  setTimeout(function () { if (slow) slow.hidden = false; }, 25000);
  ask();
  window.addEventListener("online", ask);
})();
