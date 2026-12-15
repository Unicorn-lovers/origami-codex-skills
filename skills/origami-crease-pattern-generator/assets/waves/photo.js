// Manual measurements in the oriented source image's pixel coordinates.
"use strict";
(() => {
  const screen = $("imagePlane"),
    img = $("photoLayer");
  const points = [];
  let w = 0,
    h = 0,
    url = "",
    none = false;
  const gap = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
  const along = (t) => W.at(points[2], points[3], t);
  function fraction(p) {
    const [a, b] = points.slice(2, 4);
    return W.clip(
      ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / gap(a, b) ** 2,
      0,
      1,
    );
  }
  function read() {
    if (
      points.length < 4 ||
      points.length % 2 ||
      (!none && points.length === 4) ||
      !$("known").validity.valid
    )
      return null;
    const scale = $("known").valueAsNumber / gap(points[0], points[1]);
    const span = scale * gap(points[2], points[3]);
    const gaps = [];
    for (let i = 4; i < points.length; i += 2) gaps.push([fraction(points[i]), fraction(points[i + 1])]);
    const total = span * gaps.reduce((v, [a, b]) => v + b - a, 0);
    return {
      image_px: [w, h],
      ruler_px: points.slice(0, 2),
      reference_mm: $("known").valueAsNumber,
      mm_per_px: scale,
      P_px: points[2],
      Q_px: points[3],
      projected_mm: span,
      marked_px: points.slice(4),
      open_intervals: gaps,
      open_mm: total,
    };
  }
  function draw() {
    const count = points.length;
    const zoom = +$("zoom").value;
    screen.style.width = 100 * zoom + "%";
    const k = w / (screen.getBoundingClientRect().width || 900);
    let markup = "";
    const line = (a, b, c) =>
      path([a, b], 'stroke="' + c + '" stroke-width="' + 3 * k + '" fill="none"');
    if (count >= 2) markup += line(points[0], points[1], "#006b79");
    if (count >= 4) markup += line(points[2], points[3], "#263757");
    for (let j = 4; j < count - 1; j += 2)
      markup += line(along(fraction(points[j])), along(fraction(points[j + 1])), "#ec4510");
    points.forEach((p, j) => {
      const [x, y] = j > 3 ? along(fraction(p)) : p;
      markup += circle(x, y, 4 * k, j > 3 ? "#ec4510" : "#006b79");
      if (j < 4)
        markup += text(x + 8 * k, y - 5 * k, ["1", "2", "P", "Q"][j], 14 * k, "#0a3142", "start");
    });
    $("marks").innerHTML = markup;
    const tips = [
      "物差しの起点を選択",
      "基準の長さに対応する目盛りを選択",
      "先端 P を選択",
      "先端 Q を選択",
    ];
    $("step").textContent = none
      ? "隙間なし"
      : tips[count] ||
        (count % 2
          ? "隙間の終点を選択"
          : count === 4
            ? "隙間の始点を選択、または隙間なしと確定"
            : "次の隙間を追加、または測定点を保存");
    const data = read();
    $("back").disabled = $("erase").disabled = !count;
    $("zero").disabled = count !== 4 || none;
    const valid = !!data && !!poses[$("caseID").selectedIndex];
    $("annotate").disabled = $("copyGap").disabled = !valid;
    $("readout").textContent = !$("known").validity.valid
      ? "基準の長さを確認してください"
      : !data
        ? ""
        : "投影距離 " + n(data.projected_mm) + " mm　隙間 " + n(data.open_mm) + " mm";
  }
  function clearImage() {
    if (url) URL.revokeObjectURL(url);
    url = "";
    img.removeAttribute("href");
    points.length = 0;
    none = false;
    $("tool").hidden = true;
    $("photoInput").value = "";
  }
  $("photoInput").onchange = async (ev) => {
    const file = ev.target.files[0];
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      alert("JPEG・PNG・WebP の写真を選択してください");
      return;
    }
    const next = URL.createObjectURL(file),
      tmp = new Image();
    tmp.src = next;
    try {
      await tmp.decode();
    } catch {
      URL.revokeObjectURL(next);
      alert("写真を読み込めませんでした");
      return;
    }
    if ($("photoInput").files[0] !== file) {
      URL.revokeObjectURL(next);
      return;
    }
    if (url) URL.revokeObjectURL(url);
    url = next;
    points.length = 0;
    none = false;
    w = tmp.naturalWidth;
    h = tmp.naturalHeight;
    screen.setAttribute("viewBox", "0 0 " + w + " " + h);
    img.setAttribute("href", url);
    img.setAttribute("width", w);
    img.setAttribute("height", h);
    $("tool").hidden = false;
    $("zoom").value = "1";
    draw();
  };
  screen.addEventListener("click", (e) => {
    if (none) return;
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(screen.getScreenCTM().inverse());
    const pt = [W.clip(p.x, 0, w), W.clip(p.y, 0, h)],
      i = points.length;
    if ((i === 1 || i === 3) && gap(pt, points[i - 1]) < 1) {
      $("step").textContent = "離れた 2 点を選択してください";
      return;
    }
    if (i >= 5) {
      const last = fraction(points[i - 1]),
        t = fraction(pt);
      if (t < last || (i % 2 && t <= last + 1e-10)) {
        $("step").textContent = "P から Q へ順に指定してください";
        return;
      }
    }
    points.push(pt);
    draw();
  });
  $("zero").onclick = () => {
    none = true;
    draw();
  };
  $("back").onclick = () => {
    if (none) none = false;
    else points.pop();
    draw();
  };
  $("erase").onclick = () => {
    points.length = 0;
    none = false;
    draw();
  };
  $("closePhoto").onclick = clearImage;
  $("known").oninput = $("zoom").onchange = draw;
  $("photo").ontoggle = () => {
    if (url && $("photo").open) draw();
  };
  window.addEventListener("resize", () => {
    if (url) draw();
  });
  new MutationObserver(() => {
    if (url) draw();
  }).observe($("cases"), { childList: true });
  $("copyGap").onclick = () => {
    const result = read();
    if (!result) return;
    $("observed").value = result.open_mm;
    $("observed").focus();
  };
  $("annotate").onclick = () => {
    const result = read(),
      i = $("caseID").selectedIndex;
    if (!result || !poses[i]) return;
    download(
      JSON.stringify(
        { version: 1, parameters: s, branch: i ? "B" : "A", P_deg: angles[i], measurement: result },
        null,
        2,
      ),
      "application/json",
      "points.json",
    );
  };
})();
