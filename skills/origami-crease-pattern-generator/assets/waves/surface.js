"use strict";
const $ = (id) => document.getElementById(id),
  W = Waves,
  s = { ...W.defaults },
  lo = W.clip;
const n = (v, d = 2) => (Math.abs(v) < 0.5 * 10 ** -d ? (0).toFixed(d) : v.toFixed(d));
const fmt = (v) => Number(v.toFixed(6)).toString();
const colors = ["#087876", "#35539b"],
  samples = [],
  measurements = [];
let model, poses, angles, oldKey, mapScale, drag;
const fields = {
  L: ["一辺", 50, 400, 1, "mm"],
  upper: ["Q の折り角", 0, 180, 1, "°"],
  distance: ["先端間の距離", 0, 160, 0.1, "mm"],
  az: ["方位角", -180, 180, 1, "°"],
  el: ["仰角", -90, 90, 1, "°"],
  a: ["右辺 a", 0.1, 0.88, 0.01, ""],
  b: ["右辺 b", 0.12, 0.9, 0.01, ""],
  c: ["上辺 c", 0, 0.9, 0.01, ""],
  d: ["下辺 d", 0, 0.9, 0.01, ""],
};
for (let [k, [label, min, max, step, u]] of Object.entries(fields)) {
  const wrap = document.createElement("div");
  wrap.className = "field";
  wrap.innerHTML =
    '<label for="n' +
    k +
    '">' +
    label +
    '</label><div class="value"><input type="number" id="n' +
    k +
    '" step="any" min="' +
    min +
    '" max="' +
    max +
    '"><span>' +
    u +
    '</span></div><input aria-label="' +
    label +
    '" type="range" id="r' +
    k +
    '" min="' +
    min +
    '" max="' +
    max +
    '" step="' +
    step +
    '">';
  $(["az", "el"].includes(k) ? "viewfields" : k.length === 1 && k !== "L" ? "hinges" : "fixed").append(
    wrap,
  );
  for (const prefix of ["n", "r"]) {
    const control = $(prefix + k);
    control.addEventListener(prefix === "r" ? "input" : "change", () => {
      if (!Number.isFinite(control.valueAsNumber)) {
        sync();
        return;
      }
      const value = lo(control.valueAsNumber, +control.min, +control.max);
      if (k === "L") s.distance = (s.distance * value) / s.L;
      s[k] = value;
      update();
    });
  }
}
function sync() {
  fields.a[2] = +(s.b - 0.02).toFixed(12);
  fields.b[1] = +(s.a + 0.02).toFixed(12);
  fields.distance[2] = Math.ceil(1.415 * s.L);
  for (const [k, def] of Object.entries(fields))
    for (const f of ["r", "n"]) {
      const q = $(f + k);
      q.min = def[1];
      q.max = def[2];
      q.value = fmt(s[k]);
    }
}
function download(content, type, file) {
  const a = document.createElement("a"),
    url = URL.createObjectURL(new Blob([content], { type }));
  a.href = url;
  a.download = file;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
function points(arr) {
  return arr
    .map((v) =>
      v
        .slice(0, 2)
        .map((x) => n(x, 4))
        .join(","),
    )
    .join(" ");
}
function path(pts, attr = "") {
  return '<polyline points="' + points(pts) + '" ' + attr + "/>";
}
function poly(pts, attr = "") {
  return '<polygon points="' + points(pts) + '" ' + attr + "/>";
}
function circle(x, y, r, c) {
  return (
    '<circle cx="' +
    x +
    '" cy="' +
    y +
    '" r="' +
    r +
    '" fill="' +
    c +
    '" stroke="white" stroke-width="1.8"/>'
  );
}
function text(x, y, t, size = 12, c = "#4e6370", align = "middle") {
  return (
    '<text x="' +
    x +
    '" y="' +
    y +
    '" fill="' +
    c +
    '" font-family="sans-serif" font-size="' +
    size +
    '" text-anchor="' +
    align +
    '">' +
    t +
    "</text>"
  );
}
function crease(file = false) {
  let size = file ? s.L : 164,
    o = file ? 0 : 28;
  const pt = ([x, y]) => [o + (size * x) / s.L, o + size * (1 - y / s.L)],
    v = W.model({ ...s, upper: 0 })
      .pose(0)
      .faces.map((f) => f.map(pt));
  const square = [
    [o, o],
    [o + size, o],
    [o + size, o + size],
    [o, o + size],
  ];
  let h = poly(
    square,
    'fill="' +
      (file ? "none" : "#eef4f3") +
      '" stroke="#113643" stroke-width="' +
      (file ? 0.2 : 1.5) +
      '"',
  );
  for (let i of [1, 2]) {
    const f = v[i];
    if (!file) h += poly(f, 'fill="' + (i === 1 ? "#91ccc8" : "#c3ceea") + '"');
    h += path(
      [f[0], f[2]],
      'stroke="#254657" fill="none" stroke-width="' +
        (file ? 0.25 : 1.5) +
        '" stroke-dasharray="' +
        (file ? "2 1" : "5 3") +
        '"',
    );
  }
  if (file)
    return (
      '<svg xmlns="http://www.w3.org/2000/svg" width="' +
      s.L +
      'mm" height="' +
      s.L +
      'mm" viewBox="0 0 ' +
      s.L +
      " " +
      s.L +
      '">' +
      h +
      "</svg>"
    );
  for (const [label, p, dx, dy] of [
    ["d", v[1][0], 0, 17],
    ["a", v[1][2], 13, 4],
    ["b", v[2][0], 13, 4],
    ["c", v[2][2], 0, -9],
  ])
    h += text(p[0] + dx, p[1] + dy, label, 13);
  for (let i of [1, 2]) {
    const [x, y] = v[i][1];
    h +=
      circle(x, y, 4.8, "#af411e") +
      text(x + 10, y + (i === 1 ? 17 : -10), i === 1 ? "P" : "Q", 14, "#a53a19");
  }
  $("crease").innerHTML = h;
}
function geometry(i, z, center, scale) {
  const tr = (p) => [209 + (p[0] - center[0]) * scale, 104 - (p[1] - center[1]) * scale];
  const f = z.faces.map((v) => v.map(tr)),
    a = tr(z.a),
    b = tr(z.b);
  let h =
    '<defs><linearGradient id="base' +
    i +
    '" x1="0%" y1="0%" x2="0%" y2="100%"><stop stop-color="#f1f4f5"/><stop offset="1" stop-color="#c9d7df"/></linearGradient></defs>';
  h += poly(f[0], 'fill="url(#base' + i + ')" stroke="#66818d" stroke-width="1.25"');
  for (let j of [1, 2]) {
    h += poly(
      f[j],
      'fill="' +
        (j === 1 ? "#4aada5" : "#7f97cc") +
        '" fill-opacity="0.66" stroke="' +
        colors[j - 1] +
        '" stroke-width="1.35" stroke-linejoin="round"',
    );
    h += path(
      [f[j][0], f[j][2]],
      'fill="none" stroke="#264455" stroke-width="1.4" stroke-dasharray="3 3"',
    );
  }
  h +=
    path([a, b], 'stroke="#fff" stroke-width="4" fill="none"') +
    path([a, b], 'fill="none" stroke="#334f5d" stroke-width="2.6" stroke-dasharray="4 4"');
  for (const [x, y] of z.intervals)
    h += path(
      [W.at(a, b, x), W.at(a, b, y)],
      'stroke="#d84c22" stroke-width="4.5" stroke-linecap="round"',
    );
  for (let j of [0, 1]) {
    const [x, y] = [a, b][j];
    const left = a[0] < b[0] === (j === 0);
    const ty = lo(y - 10, 15, 200),
      tx = lo(x + (left ? -14 : 14), 10, 408);
    h +=
      circle(x, y, 5.4, "#133a48") +
      '<g stroke="white" stroke-width="3" paint-order="stroke" font-weight="700">' +
      text(tx, ty, j ? "Q" : "P", 15, "#153f4b") +
      "</g>";
  }
  const step = s.L / 10;
  h +=
    path(
      [
        [17, 218],
        [17, 222],
        [17 + scale * step, 222],
        [17 + scale * step, 218],
      ],
      'fill="none" stroke="#586c7a" stroke-width="1.3"',
    ) + text(25 + scale * step, 225, fmt(step) + " mm", 11, "#425966", "start");
  return h;
}
function renderFaces() {
  const views = poses.map((p) => W.measure(p, s.az, s.el, s.L));
  const bounds = views.map((z) => {
    const q = z.faces.flat(),
      x = q.map((p) => p[0]),
      y = q.map((p) => p[1]);
    return [
      [(Math.max(...x) + Math.min(...x)) / 2, (Math.max(...y) + Math.min(...y)) / 2],
      Math.max(...x) - Math.min(...x),
      Math.max(...y) - Math.min(...y),
    ];
  });
  const scale = Math.min(...bounds.map((b) => Math.min(348 / b[1], 159 / b[2])));
  $("cases").innerHTML = views
    .map((z, i) => {
      const note = {
        separate: "",
        touch: "三角面が接触",
        intersect: "三角面が交差",
        coplanar: "同一平面",
      }[poses[i].crossing];
      return (
        '<figure data-id="' +
        i +
        '"><figcaption><span class="letter">' +
        (i ? "B" : "A") +
        "</span>P <strong>" +
        n(angles[i]) +
        '°</strong><small class="' +
        (note ? "conf" : "") +
        '">' +
        (note || "距離 " + n(poses[i].distance) + " mm") +
        '</small></figcaption><svg role="img" aria-label="折り姿 ' +
        (i ? "B" : "A") +
        '" class="drawing" viewBox="0 0 418 235">' +
        geometry(i, z, bounds[i][0], scale) +
        '</svg><div class="metrics">' +
        [
          ["隙間の合計", z.open],
          ["最長区間", z.longest],
          ["投影距離", z.width],
        ]
          .map(([label, value]) => "<div><small>" + label + " mm</small><b>" + n(value) + "</b></div>")
          .join("") +
        "</div></figure>"
      );
    })
    .join("");
  $("cases").style.gridTemplateColumns = views.length === 1 ? "1fr" : "1fr 1fr";
  if (views.length === 1) $("cases").firstChild.style.maxWidth = "480px";
  $("caseID").options[1].disabled = views.length < 2;
  if (views.length < 2) $("caseID").value = "A";
  $("csv").disabled = $("recordOne").disabled = !views.length;
}
const left = 41,
  topY = 16,
  cw = 324,
  ch = 132;
function plot() {
  const mid = left + cw / 2,
    X = (a) => left + (cw * a) / 180;
  const bound = Math.ceil((Math.max(model.range[1], s.distance) * 1.06) / 10) * 10,
    Y = (x) => topY + ch * (1 - x / bound);
  let h = "";
  for (let k = 0; k <= 4; k++) {
    const x = X(45 * k),
      y = Y((bound * k) / 4);
    h +=
      path(
        [
          [left, y],
          [left + cw, y],
        ],
        'stroke="#dfe8e9"',
      ) +
      text(left - 7, y + 4, fmt((bound * k) / 4), 11, "#4d6570", "end") +
      text(x, topY + ch + 16, 45 * k + "°", 11);
  }
  const points0 = Array.from({ length: 181 }, (_, a) => [X(a), Y(model.pose(a).distance)]);
  h += path(points0, 'stroke="#174759" stroke-width="2.4" fill="none"');
  h += path(
    [
      [left, Y(s.distance)],
      [left + cw, Y(s.distance)],
    ],
    'stroke="#ce4823" stroke-width="1.4" stroke-dasharray="5 3"',
  );
  for (let i = 0; i < angles.length; i++) {
    const x = X(angles[i]),
      y = Y(s.distance);
    h +=
      path(
        [
          [x, y],
          [x, topY + ch],
        ],
        'stroke="' + colors[i] + '" stroke-dasharray="3 3"',
      ) +
      circle(x, y, 5.5, colors[i]) +
      text(x + (i ? 5 : -5), y - 10, i ? "B" : "A", 13, colors[i]);
  }
  $("chart").innerHTML = h + text(mid, 184, "P の折り角", 11);
}
function mapData() {
  const key = JSON.stringify([s.L, s.a, s.b, s.c, s.d, s.distance, s.upper]);
  if (oldKey === key) return;
  oldKey = key;
  samples.length = 0;
  mapScale = 0;
  if (!poses.length) return;
  for (let el = -90; el <= 90; el += 5)
    for (let az = -180; az < 180; az += 5) {
      const v = poses.map((p) => W.measure(p, az, el, s.L));
      const diff = v[0].open - (v[1]?.open || 0);
      samples.push({ az, el, v, diff });
      mapScale = Math.max(mapScale, Math.abs(diff));
    }
  const canvas = document.createElement("canvas");
  canvas.width = 73;
  canvas.height = 37;
  const ctx = canvas.getContext("2d");
  for (const { az, el, diff } of samples) {
    const q = Math.abs(diff) / (mapScale || 1),
      c = diff < 0 ? [53, 83, 155] : [8, 120, 118];
    ctx.fillStyle =
      "rgb(" + [239, 243, 238].map((b, j) => Math.round(b + (c[j] - b) * q)).join(",") + ")";
    ctx.fillRect((az + 180) / 5, (90 - el) / 5, 1, 1);
    if (az === -180) ctx.fillRect(72, (90 - el) / 5, 1, 1);
  }
  $("map").dataset.data = canvas.toDataURL();
}
function renderMap() {
  mapData();
  const dual = poses.length === 2;
  $("mapTitle").innerHTML = (dual ? "隙間の差 A − B" : "隙間の合計 A") + " <small>mm</small>";
  if (!poses.length) {
    $("map").innerHTML = "";
    $("scale").textContent = "";
    return;
  }
  const x = (az) => left + (cw * (az + 180)) / 360,
    y = (el) => topY + (ch * (90 - el)) / 180;
  let h =
    '<image x="' +
    (left - cw / 144) +
    '" y="' +
    (topY - ch / 72) +
    '" width="' +
    (cw * 73) / 72 +
    '" height="' +
    (ch * 37) / 36 +
    '" href="' +
    $("map").dataset.data +
    '" preserveAspectRatio="none" style="image-rendering:pixelated"/>';
  for (const a of [-180, -90, 0, 90, 180]) h += text(x(a), 165, a + "°", 11);
  for (const e of [-90, -45, 0, 45, 90]) h += text(left - 6, y(e) + 3, e + "°", 11, "#486471", "end");
  const px = x(s.az),
    py = y(s.el);
  h +=
    path(
      [
        [px, topY],
        [px, topY + ch],
      ],
      'stroke="white" stroke-dasharray="2 3"',
    ) +
    path(
      [
        [left, py],
        [left + cw, py],
      ],
      'stroke="white" stroke-dasharray="2 3"',
    );
  h += circle(px, py, 5.5, "#c74522") + text(199, 184, "横　方位角　　縦　仰角", 11);
  $("map").innerHTML = h;
  $("scale").innerHTML =
    '<div class="legendLine" style="' +
    (dual ? "" : "background:linear-gradient(90deg,#eff3ee,#087876)") +
    '"></div><div class="row"><span>' +
    (dual ? "B　−" + n(mapScale, 1) : "0") +
    "</span><span>" +
    (dual ? "0" : "") +
    "</span><span>+" +
    n(mapScale, 1) +
    "　A</span></div>";
}
function update() {
  sync();
  model = W.model(s);
  const sol = model.solve(s.distance);
  angles = sol.angles;
  poses = angles.map((a) => model.pose(a));
  const valid = angles.length > 0;
  $("message").hidden = valid;
  $("message").textContent =
    sol.kind === "continuum"
      ? "すべての折り角が同じ距離になります。別の条件を選択してください。"
      : "指定した距離になる折り角はありません。距離を曲線の範囲内に戻してください。";
  $("range").textContent = "距離の範囲　" + model.range.map((v) => n(v)).join(" – ") + " mm";
  const [a, b, c] = model.coefficients;
  $("eq").textContent =
    "P の折り角を θ とすると、空間距離の二乗は " +
    n(a, 3) +
    " " +
    (b < 0 ? "− " : "+ ") +
    n(Math.abs(b), 3) +
    " cos θ " +
    (c < 0 ? "− " : "+ ") +
    n(Math.abs(c), 3) +
    " sin θ（mm²、係数を丸めて表示）。";
  crease();
  plot();
  renderFaces();
  renderMap();
}
function view(a, e) {
  s.az = lo(a, -180, 180);
  s.el = lo(e, -90, 90);
  sync();
  renderFaces();
  renderMap();
}
$("reset").onclick = () => {
  Object.assign(s, W.defaults);
  update();
};
$("home").onclick = () => view(0, -10);
$("oblique").onclick = () => view(-35, 30);
$("over").onclick = () => view(0, -90);
function down(ev) {
  const target = ev.target.closest(".drawing,#map,#chart");
  if (!target) return;
  ev.preventDefault();
  const el = target.id ? target : $("cases");
  el.setPointerCapture(ev.pointerId);
  drag = {
    id: target.id,
    x: ev.clientX,
    y: ev.clientY,
    a: s.az,
    e: s.el,
    box: target.getBoundingClientRect(),
    pointer: ev.pointerId,
  };
  if (drag.id) move(ev);
}
function move(ev) {
  if (!drag || drag.pointer !== ev.pointerId) return;
  const { x, y, a, e, box, id } = drag;
  if (!id) {
    view(
      Math.round(a + ((ev.clientX - x) * 200) / box.width),
      Math.round(e + ((ev.clientY - y) * 145) / box.height),
    );
    return;
  }
  const u = lo((((ev.clientX - box.left) * 384) / box.width - left) / cw, 0, 1),
    v = lo((((ev.clientY - box.top) * 186) / box.height - topY) / ch, 0, 1);
  if (id === "map" && poses.length) view(Math.round(360 * u - 180), Math.round(90 - 180 * v));
  if (id === "chart") {
    s.distance = model.pose(u * 180).distance;
    update();
  }
}
document.addEventListener("pointerdown", down);
document.addEventListener("pointermove", move);
for (const t of ["pointerup", "pointercancel"]) document.addEventListener(t, () => (drag = null));
const columns = [
  "sheet_mm",
  "a",
  "b",
  "c",
  "d",
  "target_mm",
  "branch",
  "P_deg",
  "Q_deg",
  "azimuth_deg",
  "elevation_deg",
  "distance_mm",
  "projected_mm",
  "open_mm",
  "longest_mm",
  "intervals",
  "end_contact",
  "measured_mm",
  "residual_mm",
];
function row(i, az, el, v, obs = null) {
  return [
    s.L,
    s.a,
    s.b,
    s.c,
    s.d,
    s.distance,
    i ? "B" : "A",
    angles[i],
    s.upper,
    az,
    el,
    poses[i].distance,
    v.width,
    v.open,
    v.longest,
    v.intervals.length,
    poses[i].crossing,
    obs,
    obs == null ? null : obs - v.open,
  ];
}
function csv(rows, file) {
  download([columns, ...rows].map((r) => r.join(",")).join("\r\n") + "\r\n", "text/csv", file);
}
$("csv").onclick = () =>
  csv(
    samples.flatMap(({ az, el, v }) => v.map((z, i) => row(i, az, el, z))),
    "views.csv",
  );
$("save").onclick = () =>
  download(JSON.stringify({ version: 1, parameters: s }, null, 2), "application/json", "wave.json");
$("load").onclick = () => $("choose").click();
$("choose").onchange = async (ev) => {
  try {
    const file = ev.target.files[0];
    if (!file) return;
    if (file.size > 10000) throw Error("size");
    const { version, parameters: p } = JSON.parse(await file.text());
    if (version !== 1 || Object.keys(fields).some((k) => !Number.isFinite(p[k]))) throw Error("format");
    const next = Object.fromEntries(Object.keys(fields).map((k) => [k, p[k]]));
    if (
      p.a < 0.1 ||
      p.b > 0.9 ||
      p.b - p.a < 0.02 - 1e-9 ||
      p.distance < 0 ||
      p.distance > Math.ceil(1.415 * p.L) ||
      ["L", "c", "d", "upper", "az", "el"].some((k) => p[k] < fields[k][1] || p[k] > fields[k][2])
    )
      throw Error("range");
    W.model(next);
    Object.assign(s, next);
    update();
  } catch {
    alert("保存した条件ファイルを確認してください。");
  } finally {
    ev.target.value = "";
  }
};
$("pattern").onclick = () => download(crease(true), "image/svg+xml", "sheet.svg");
function records() {
  $("log").hidden = $("undo").disabled = $("logCSV").disabled = !measurements.length;
  $("count").textContent = measurements.length + " 件";
  $("log").querySelector("tbody").innerHTML = measurements
    .slice()
    .reverse()
    .map(
      (r) =>
        "<tr>" +
        [6, 7, 8, 9, 10, 11, 13, 17, 18]
          .map((i) => "<td>" + (r[i] === null ? "" : i === 6 ? r[i] : n(r[i])) + "</td>")
          .join("") +
        "</tr>",
    )
    .join("");
}
$("recordOne").onclick = () => {
  const i = $("caseID").selectedIndex,
    v = $("observed");
  if (!v.reportValidity() || !poses[i]) return;
  measurements.push(
    row(i, s.az, s.el, W.measure(poses[i], s.az, s.el, s.L), v.value === "" ? null : v.valueAsNumber),
  );
  v.value = "";
  records();
};
$("undo").onclick = () => {
  measurements.pop();
  records();
};
$("logCSV").onclick = () => csv(measurements, "measurements.csv");
update();
