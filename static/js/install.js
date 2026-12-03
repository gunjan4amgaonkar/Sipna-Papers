// Runs first: Chrome on Android fires "beforeinstallprompt" very early, often before the main script is ready.
(function () {
  window.spInstallEvent = null;
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    window.spInstallEvent = e;
    try { window.dispatchEvent(new Event("sp-install-ready")); } catch (x) {}
  });
})();
