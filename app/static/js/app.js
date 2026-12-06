/* Smart Order Manager — global UI behaviour (no inline scripts: CSP-friendly) */
(function () {
  "use strict";
  var body = document.body;

  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-nav-toggle]");
    if (t) { body.classList.toggle("nav-open"); return; }
    if (e.target.closest("[data-nav-close]")) { body.classList.remove("nav-open"); return; }
    var d = e.target.closest("[data-dismiss]");
    if (d) { var box = d.closest(".alert-box"); if (box) box.remove(); return; }
    if (e.target.closest("[data-print]")) { window.print(); return; }
    if (e.target.closest("[data-back]")) { history.back(); return; }
    // Close open confirm popovers when clicking elsewhere.
    document.querySelectorAll("details.confirm[open]").forEach(function (el) {
      if (!el.contains(e.target)) el.removeAttribute("open");
    });
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      body.classList.remove("nav-open");
      document.querySelectorAll("details.confirm[open]").forEach(function (el) { el.removeAttribute("open"); });
    }
  });

  // Prevent double submission of forms.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.dataset.submitted === "1") { e.preventDefault(); return; }
    form.dataset.submitted = "1";
    setTimeout(function () { form.dataset.submitted = ""; }, 4000);
  });

  if (body.dataset.autoprint === "1") {
    window.addEventListener("load", function () { setTimeout(function () { window.print(); }, 300); });
  }
})();
