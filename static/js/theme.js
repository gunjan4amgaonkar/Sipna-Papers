// Runs before the page paints, so there is no light/dark flash. (Inline scripts are blocked by our CSP, so it lives here.)
(function () {
  try {
    var saved = localStorage.getItem("sp-theme");
    if (saved === "light" || saved === "dark") document.documentElement.setAttribute("data-theme", saved);
  } catch (e) {}
  document.documentElement.classList.add("js");
})();
