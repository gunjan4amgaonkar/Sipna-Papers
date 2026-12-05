/* Search box: as soon as someone types (even one letter) the matching subjects appear right under it. */
(function () {
  var input = document.getElementById("q");
  if (!input || !input.form || !input.form.classList.contains("search") || !window.fetch) return;
  var form = input.form, list = document.createElement("ul"), items = [], active = -1, timer = 0, seq = 0, cache = {};
  list.className = "suggest"; list.id = "suggest-list"; list.setAttribute("role", "listbox"); list.hidden = true;
  form.appendChild(list);
  input.setAttribute("role", "combobox"); input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-controls", "suggest-list"); input.setAttribute("aria-autocomplete", "list");

  function close() { list.hidden = true; active = -1; input.setAttribute("aria-expanded", "false"); }
  function mark(i) {
    active = i;
    Array.prototype.forEach.call(list.children, function (li, k) { li.classList.toggle("on", k === i); li.setAttribute("aria-selected", k === i ? "true" : "false"); });
  }
  function esc(t) { var d = document.createElement("div"); d.textContent = t; return d.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }
  function show(q, data) {
    items = data.items || [];
    if (!items.length) { close(); return; }
    var html = items.map(function (it) {
      return '<li role="option"><a href="' + esc(it.url) + '"><span class="sg-name">' + esc(it.name) + '</span><span class="sg-where">' +
        esc(it.where) + " · " + (it.count ? it.count + (it.count === 1 ? " paper" : " papers") : "no paper yet, tap to add one") + "</span></a></li>";
    }).join("");
    html += '<li role="option" class="sg-all"><a href="' + esc(form.action + "?q=" + encodeURIComponent(q)) + '">See every result for “' + esc(q) + "”</a></li>";
    list.innerHTML = html; list.hidden = false; active = -1; input.setAttribute("aria-expanded", "true");
  }
  function ask() {
    var q = input.value.trim();
    if (!q) { close(); return; }
    if (cache[q]) { show(q, cache[q]); return; }
    var mine = ++seq;
    fetch("/api/suggest?q=" + encodeURIComponent(q), { headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : { items: [] }; })
      .then(function (d) { cache[q] = d; if (mine === seq && input.value.trim() === q) show(q, d); })
      .catch(close);
  }
  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(ask, 90); });
  var shownFor = input.value.trim();          // the results page already shows this search: do not cover it with a list
  input.addEventListener("focus", function () { var v = input.value.trim(); if (v && v !== shownFor) ask(); });
  input.addEventListener("keydown", function (e) {
    if (list.hidden) return;
    var n = list.children.length;
    if (e.key === "ArrowDown") { e.preventDefault(); mark((active + 1) % n); }
    else if (e.key === "ArrowUp") { e.preventDefault(); mark((active - 1 + n) % n); }
    else if (e.key === "Escape") { close(); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); location.href = list.children[active].querySelector("a").href; }
  });
  document.addEventListener("click", function (e) { if (!form.contains(e.target)) close(); });
})();
