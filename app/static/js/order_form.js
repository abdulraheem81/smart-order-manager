/* Order form: line items, live totals (mirrors server maths), customer picker. */
(function () {
  "use strict";
  var form = document.getElementById("order-form");
  if (!form) return;
  var decimals = parseInt(form.dataset.decimals || "2", 10);
  var symbol = form.dataset.symbol || "";
  var taxRate = BigInt(form.dataset.taxRate || "0");      // percent * 100
  var SCALE = 1000n;
  var tbody = form.querySelector("[data-items]");
  var tpl = document.getElementById("item-template");

  var AR = "٠١٢٣٤٥٦٧٨٩", FA = "۰۱۲۳۴۵۶۷۸۹";
  function norm(s) {
    s = String(s || "").trim();
    var out = "";
    for (var i = 0; i < s.length; i++) {
      var ch = s[i], a = AR.indexOf(ch), f = FA.indexOf(ch);
      out += a >= 0 ? a : f >= 0 ? f : ch === "٫" ? "." : ch === "٬" || ch === "," ? "" : ch;
    }
    return out;
  }
  // Parse decimal text into BigInt scaled by 10^places; null if invalid.
  function parseScaled(text, places) {
    var s = norm(text);
    if (!/^\d+(\.\d+)?$/.test(s)) return null;
    var parts = s.split(".");
    var frac = (parts[1] || "");
    if (frac.length > places) return null;
    frac = (frac + "0".repeat(places)).slice(0, places);
    return BigInt(parts[0] + frac);
  }
  function roundDiv(n, d) { if (d === 0n) return 0n; var q = n / d, r = n % d; return r * 2n >= d ? q + 1n : q; }
  function fmt(v) {
    // v in thousandths
    var neg = v < 0n; if (neg) v = -v;
    var div = 10n ** BigInt(3 - decimals);
    var r = roundDiv(v, div);
    var s = r.toString().padStart(decimals + 1, "0");
    var ip = decimals ? s.slice(0, -decimals) : s, fp = decimals ? s.slice(-decimals) : "";
    ip = ip.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return (neg ? "-" : "") + ip + (fp ? "." + fp : "") + " " + symbol;
  }

  function recalc() {
    var subtotal = 0n;
    tbody.querySelectorAll("[data-item]").forEach(function (row) {
      var q = parseScaled(row.querySelector("[data-qty]").value, 3);
      var p = parseScaled(row.querySelector("[data-price]").value, 3);
      var out = row.querySelector("[data-line-total]");
      row.querySelector("[data-qty]").classList.toggle("invalid", q === null && row.querySelector("[data-qty]").value !== "");
      row.querySelector("[data-price]").classList.toggle("invalid", p === null && row.querySelector("[data-price]").value !== "");
      if (q === null || p === null) { out.textContent = "—"; return; }
      var line = roundDiv(q * p, SCALE);
      subtotal += line;
      out.textContent = fmt(line);
    });
    var dtype = form.querySelector("[data-discount-type]").value;
    var draw = form.querySelector("[data-discount]").value;
    var discount = 0n;
    if (norm(draw) !== "") {
      var dv = parseScaled(draw, dtype === "percent" ? 2 : 3);
      if (dv !== null) discount = dtype === "percent" ? roundDiv(subtotal * dv, 10000n) : dv;
      form.querySelector("[data-discount]").classList.toggle("invalid", dv === null || (dtype === "percent" && dv > 10000n));
    } else {
      form.querySelector("[data-discount]").classList.remove("invalid");
    }
    if (discount > subtotal) discount = subtotal;
    var taxable = subtotal - discount;
    var taxOn = form.querySelector("[data-tax-enabled]").checked;
    var tax = taxOn ? roundDiv(taxable * taxRate, 10000n) : 0n;
    form.querySelector("[data-subtotal]").textContent = fmt(subtotal);
    form.querySelector("[data-discount-amount]").textContent = fmt(discount);
    form.querySelector("[data-tax]").textContent = fmt(tax);
    form.querySelector("[data-total]").textContent = fmt(taxable + tax);
  }

  form.addEventListener("input", recalc);
  form.addEventListener("change", recalc);
  form.querySelector("[data-add-item]").addEventListener("click", function () {
    var row = tpl.content.firstElementChild.cloneNode(true);
    tbody.appendChild(row);
    row.querySelector("input").focus();
    recalc();
  });
  tbody.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-remove-item]");
    if (!btn) return;
    var rows = tbody.querySelectorAll("[data-item]");
    if (rows.length <= 1) {
      rows[0].querySelectorAll("input").forEach(function (i) { i.value = i.hasAttribute("data-qty") ? "1" : ""; });
    } else {
      btn.closest("[data-item]").remove();
    }
    recalc();
  });
  // Enter in an item row adds a new row instead of submitting the form.
  tbody.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.matches("input")) {
      e.preventDefault();
      var row = e.target.closest("[data-item]");
      if (row === tbody.lastElementChild) form.querySelector("[data-add-item]").click();
      else row.nextElementSibling.querySelector("input").focus();
    }
  });
  recalc();

  // ---- Customer picker ----
  var picker = form.querySelector("[data-picker]");
  var input = picker.querySelector("[data-picker-input]");
  var list = picker.querySelector("[data-picker-list]");
  var hidden = picker.querySelector("[data-picker-value]");
  var selected = picker.querySelector("[data-picker-selected]");
  var search = picker.querySelector("[data-picker-search]");
  var url = form.dataset.lookupUrl, timer = null, items = [], hl = -1, seq = 0;

  function choose(c) {
    hidden.value = c.id;
    picker.querySelector("[data-picker-label]").textContent = c.name + " — " + c.phone;
    selected.hidden = false; search.hidden = true; list.classList.remove("open");
  }
  function render() {
    list.innerHTML = "";
    if (!items.length) {
      var none = document.createElement("div"); none.className = "none"; none.textContent = "لا يوجد عملاء مطابقون"; list.appendChild(none);
    }
    items.forEach(function (c, i) {
      var b = document.createElement("button"); b.type = "button"; b.setAttribute("role", "option");
      if (i === hl) b.className = "hl";
      var n = document.createElement("span"); n.textContent = c.name + (c.city ? " · " + c.city : "");
      var p = document.createElement("span"); p.className = "num muted"; p.textContent = c.phone;
      b.appendChild(n); b.appendChild(p);
      b.addEventListener("click", function () { choose(c); });
      list.appendChild(b);
    });
    list.classList.add("open");
  }
  input.addEventListener("input", function () {
    clearTimeout(timer);
    var q = input.value.trim();
    if (!q) { list.classList.remove("open"); return; }
    timer = setTimeout(function () {
      var my = ++seq;
      fetch(url + "?q=" + encodeURIComponent(q), { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (data) { if (my !== seq) return; items = data; hl = data.length ? 0 : -1; render(); })
        .catch(function () {
          list.innerHTML = '<div class="none">تعذر البحث. تحقق من الاتصال وحاول مرة أخرى.</div>'; list.classList.add("open");
        });
    }, 200);
  });
  input.addEventListener("keydown", function (e) {
    if (!list.classList.contains("open")) return;
    if (e.key === "ArrowDown") { e.preventDefault(); hl = Math.min(items.length - 1, hl + 1); render(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); hl = Math.max(0, hl - 1); render(); }
    else if (e.key === "Enter") { e.preventDefault(); if (items[hl]) choose(items[hl]); }
    else if (e.key === "Escape") { list.classList.remove("open"); }
  });
  picker.querySelector("[data-picker-clear]").addEventListener("click", function () {
    hidden.value = ""; selected.hidden = true; search.hidden = false; input.value = ""; input.focus();
  });
  document.addEventListener("click", function (e) { if (!picker.contains(e.target)) list.classList.remove("open"); });
})();
