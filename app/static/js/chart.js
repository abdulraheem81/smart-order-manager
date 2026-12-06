/* Dependency-free SVG combo chart: bars = order count, line = sales value. */
(function () {
  "use strict";
  var host = document.getElementById("orders-chart");
  var src = document.getElementById("chart-data");
  if (!host || !src) return;
  var payload = JSON.parse(src.textContent);
  var d = payload.data, meta = payload.meta, monthly = payload.range === "12m";
  var NS = "http://www.w3.org/2000/svg";
  var MONTHS = ["يناير","فبراير","مارس","أبريل","مايو","يونيو","يوليو","أغسطس","سبتمبر","أكتوبر","نوفمبر","ديسمبر"];

  function el(name, attrs, parent) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function niceMax(v) {
    if (v <= 0) return 1;
    var p = Math.pow(10, Math.floor(Math.log10(v))), m = v / p;
    var step = m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10;
    return step * p;
  }
  function fmtNum(v, dec) {
    return Number(v).toLocaleString("en-US", { minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0 });
  }
  function short(v) {
    if (v >= 1e6) return fmtNum(v / 1e6, 1) + "M";
    if (v >= 1e3) return fmtNum(v / 1e3, 1) + "K";
    return fmtNum(v);
  }
  function label(key, full) {
    if (monthly) { var p = key.split("-"); return MONTHS[+p[1] - 1] + (full ? " " + p[0] : ""); }
    var q = key.split("-"); return full ? key : (+q[2]) + "/" + (+q[1]);
  }

  var tip = document.createElement("div");
  tip.className = "chart-tip";
  host.appendChild(tip);

  function draw() {
    var old = host.querySelector("svg"); if (old) old.remove();
    var W = host.clientWidth || 600, H = host.clientHeight || 280;
    var hasSales = Array.isArray(d.sales);
    var padL = hasSales ? 48 : 12, padR = 40, padT = 12, padB = 30;
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, preserveAspectRatio: "none" });
    host.insertBefore(svg, tip);
    var n = d.labels.length, iw = W - padL - padR, ih = H - padT - padB;
    var maxO = Math.max(4, niceMax(Math.max.apply(null, d.orders.concat([1]))));
    if (maxO % 4) maxO = Math.ceil(maxO / 4) * 4;
    var maxS = hasSales ? niceMax(Math.max.apply(null, d.sales.concat([1]))) : 1;
    // RTL: first (oldest) point on the right.
    function x(i) { return padL + iw - (i + 0.5) * (iw / n); }
    function yO(v) { return padT + ih - (v / maxO) * ih; }
    function yS(v) { return padT + ih - (v / maxS) * ih; }

    for (var g = 0; g <= 4; g++) {
      var gy = padT + (ih * g) / 4;
      el("line", { x1: padL, x2: padL + iw, y1: gy, y2: gy, stroke: "#eaecf0", "stroke-width": 1 }, svg);
      var t1 = el("text", { x: W - padR + 8, y: gy + 4, "font-size": 11, fill: "#667085", "text-anchor": "start" }, svg);
      t1.textContent = fmtNum(Math.round(maxO * (4 - g) / 4));
      if (hasSales) {
        var t2 = el("text", { x: padL - 8, y: gy + 4, "font-size": 11, fill: "#c4472f", "text-anchor": "end" }, svg);
        t2.textContent = short(maxS * (4 - g) / 4);
      }
    }
    var bw = Math.max(2, Math.min(28, (iw / n) * 0.62));
    var every = Math.ceil(n / (W < 500 ? 6 : 12));
    for (var i = 0; i < n; i++) {
      var v = d.orders[i];
      if (v > 0) el("rect", { x: x(i) - bw / 2, y: yO(v), width: bw, height: padT + ih - yO(v), rx: 3, fill: "#9cc3c4" }, svg);
      if (i % every === 0 || i === n - 1) {
        var tl = el("text", { x: x(i), y: H - 8, "font-size": 11, fill: "#667085", "text-anchor": "middle" }, svg);
        tl.textContent = label(d.labels[i], false);
      }
    }
    if (hasSales) {
      var pts = d.sales.map(function (s, i) { return x(i).toFixed(1) + "," + yS(s).toFixed(1); }).join(" ");
      el("polyline", { points: pts, fill: "none", stroke: "#c4472f", "stroke-width": 2, "stroke-linejoin": "round" }, svg);
      d.sales.forEach(function (s, i) { if (s > 0) el("circle", { cx: x(i), cy: yS(s), r: 2.8, fill: "#c4472f" }, svg); });
    }
    var hover = el("line", { y1: padT, y2: padT + ih, stroke: "#98a2b3", "stroke-dasharray": "3 3", visibility: "hidden" }, svg);
    var overlay = el("rect", { x: padL, y: padT, width: iw, height: ih, fill: "transparent" }, svg);
    function move(ev) {
      var r = svg.getBoundingClientRect();
      var px = (ev.clientX - r.left) * (W / r.width);
      var i = Math.floor((padL + iw - px) / (iw / n));
      if (i < 0 || i >= n) return;
      hover.setAttribute("x1", x(i)); hover.setAttribute("x2", x(i)); hover.setAttribute("visibility", "visible");
      tip.innerHTML = "";
      var a = document.createElement("div"); a.textContent = label(d.labels[i], true); a.style.fontWeight = "700"; tip.appendChild(a);
      var b = document.createElement("div"); b.textContent = "الطلبات: " + d.orders[i]; tip.appendChild(b);
      if (hasSales) { var c = document.createElement("div"); c.textContent = "المبيعات: " + fmtNum(d.sales[i], meta.decimals) + " " + meta.currency; tip.appendChild(c); }
      tip.style.display = "block";
      var leftPx = (x(i) / W) * r.width;
      tip.style.left = Math.max(70, Math.min(r.width - 70, leftPx)) - tip.offsetWidth / 2 + "px";
      tip.style.top = ((Math.min(yO(d.orders[i]), hasSales ? yS(d.sales[i]) : 1e9) / H) * r.height) + "px";
      tip.style.transform = "translateY(-110%)";
    }
    overlay.addEventListener("mousemove", move);
    overlay.addEventListener("touchstart", function (e) { move(e.touches[0]); }, { passive: true });
    overlay.addEventListener("mouseleave", function () { tip.style.display = "none"; hover.setAttribute("visibility", "hidden"); });
  }
  draw();
  var rt; window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(draw, 120); });
})();
