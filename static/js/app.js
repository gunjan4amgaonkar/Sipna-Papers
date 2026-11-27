// Small enhancements. The site works without any of this (forms are normal forms).
(function () {
  "use strict";

  // Installable app + quick repeat visits
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }

  // "Are you sure?" on buttons/forms that carry data-confirm
  document.addEventListener("submit", function (e) {
    var msg = (e.submitter && e.submitter.getAttribute("data-confirm")) || e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Upload form
  var form = document.getElementById("upload-form");
  if (!form) return;
  var input = document.getElementById("files");
  var list = document.getElementById("file-list");
  var warning = document.getElementById("file-warning");
  var button = document.getElementById("submit-btn");
  var busy = document.getElementById("busy");
  var MAX_TOTAL = 40 * 1024 * 1024;

  function mb(bytes) { return (bytes / 1048576).toFixed(1) + " MB"; }

  input.addEventListener("change", function () {
    list.textContent = "";
    var total = 0;
    Array.prototype.forEach.call(input.files, function (f) {
      total += f.size;
      var li = document.createElement("li");
      li.textContent = f.name + " (" + mb(f.size) + ")";
      list.appendChild(li);
    });
    var problems = [];
    if (input.files.length > 8) problems.push("Please choose at most 8 files.");
    if (total > MAX_TOTAL) problems.push("These files total " + mb(total) + ". The limit is 40 MB, so choose fewer or smaller photos.");
    warning.hidden = problems.length === 0;
    warning.textContent = problems.join(" ");
    button.disabled = problems.length > 0;
  });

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
