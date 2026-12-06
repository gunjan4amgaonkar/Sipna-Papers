/* Touch effects of the glass theme: pressing a card, button or chip makes a ripple of light spread from the
   finger and the card glows for a moment (the squeeze itself is CSS). Nothing here changes what a tap does. */
(function () {
  "use strict";
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var SELECTOR = ".tile, .subj, .pcard, .stat4, .info-card, .chip, .seg-item, .slot-on, .semchip, .semrow, .paper, .btn, .btn-small, " +
                 ".icon-btn, .tab, .pill, .search button, .callout, .share-btn, .dropzone, .empty, .tt-hint";
  var STATIC = { "static": 1, "": 1 };

  document.addEventListener("pointerdown", function (e) {
    if (e.button && e.button !== 0) return;
    var el = e.target && e.target.closest ? e.target.closest(SELECTOR) : null;
    if (!el || el.disabled) return;
    var b = el.getBoundingClientRect();
    if (!b.width || !b.height) return;
    if (STATIC[window.getComputedStyle(el).position]) el.style.position = "relative";   // the ripple needs a positioned card

    var wrap = document.createElement("span"), rip = document.createElement("span");
    wrap.className = "lg-rip-wrap"; wrap.setAttribute("aria-hidden", "true");
    rip.className = "lg-rip";
    rip.style.left = (e.clientX - b.left) + "px";
    rip.style.top = (e.clientY - b.top) + "px";
    rip.style.setProperty("--rip-size", String(Math.ceil(Math.hypot(b.width, b.height) / 10) + 2));
    wrap.appendChild(rip);
    el.appendChild(wrap);
    setTimeout(function () { if (wrap.parentNode) wrap.parentNode.removeChild(wrap); }, 750);

    el.classList.add("lg-pressed");
    setTimeout(function () { el.classList.remove("lg-pressed"); }, 320);
  }, { passive: true });
})();
