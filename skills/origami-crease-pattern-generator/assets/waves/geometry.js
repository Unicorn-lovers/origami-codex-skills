/* Orthographic measurements in sheet coordinates. Lengths are in mm. */
const Waves = (() => {
  "use strict";
  const rad = Math.PI / 180,
    eps = 1e-9;
  const dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0);
  const sub = (a, b) => a.map((x, i) => x - b[i]);
  const add = (a, b) => a.map((x, i) => x + b[i]);
  const mul = (a, k) => a.map((x) => x * k);
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
  const unit = (v) => mul(v, 1 / Math.hypot(...v));
  const length = (p, q) => Math.hypot(...sub(p, q));
  const xyCross = (a, b) => a[0] * b[1] - b[0] * a[1];
  const at = (a, b, t) => add(a, mul(sub(b, a), t));
  const clip = (v, a, b) => Math.min(b, Math.max(a, v));
  const defaults = { L: 150, a: 0.5, b: 0.75, c: 0.5, d: 0, upper: 90, distance: 54, az: 0, el: -10 };
  const eq = (a, b) => length(a, b) < 1e-10;
  function hinge(p, q, r) {
    const e = unit(sub(r, q)),
      h = add(q, mul(e, dot(e, sub(p, q)))),
      u = sub(p, h),
      v = [0, 0, -Math.hypot(...u)];
    return {
      h,
      u,
      v,
      q,
      r,
      point: (a) => add(h, add(mul(u, Math.cos(a * rad)), mul(v, Math.sin(a * rad)))),
    };
  }
  function model(s) {
    const { L, a, b, c, d, upper } = s;
    if (
      ![L, a, b, c, d, upper].every(Number.isFinite) ||
      !(
        L > 0 &&
        a > 0 &&
        b > a &&
        b < 1 &&
        c >= 0 &&
        c < 1 &&
        d >= 0 &&
        d < 1 &&
        upper >= 0 &&
        upper <= 180
      )
    )
      throw Error("sheet");
    const p = (x, y) => [x * L, y * L, 0];
    const lowerHinge = hinge(p(1, 0), p(d, 0), p(1, a)),
      upperHinge = hinge(p(1, 1), p(1, b), p(c, 1));
    const base = [p(0, 0), lowerHinge.q, lowerHinge.r, upperHinge.q, upperHinge.r, p(0, 1)].filter(
      (pt, i, v) => !i || !eq(pt, v[i - 1]),
    );
    const top = upperHinge.point(upper),
      { h, u, v } = lowerHinge,
      o = sub(h, top);
    // Squared separation is a single sinusoid, so every root on [0,pi] can be enumerated.
    const A = dot(o, o) + dot(u, u),
      B = 2 * dot(o, u),
      C = 2 * dot(o, v),
      amp = Math.hypot(B, C);
    function solve(distance) {
      if (!Number.isFinite(distance) || distance < 0) throw Error("distance");
      if (amp < eps * L * L)
        return {
          kind: Math.abs(distance * distance - A) < eps * L * L ? "continuum" : "none",
          angles: [],
        };
      const cosine = (distance * distance - A) / amp;
      if (Math.abs(cosine) > 1 + 1e-12) return { kind: "none", angles: [] };
      const phi = Math.atan2(C, B),
        delta = Math.acos(
          Math.abs(1 - Math.abs(cosine)) < 2e-14 ? Math.sign(cosine) : clip(cosine, -1, 1),
        ),
        angles = [];
      for (const sign of [-1, 1])
        for (const k of [-1, 0, 1]) {
          const t = (phi + sign * delta + 2 * Math.PI * k) / rad;
          if (t < -1e-8 || t > 180 + 1e-8) continue;
          const a = clip(t, 0, 180);
          if (angles.every((b) => Math.abs(a - b) > 1e-6)) angles.push(a);
        }
      return { kind: ["none", "single", "double"][angles.length], angles: angles.sort((a, b) => a - b) };
    }
    function pose(angle) {
      if (!Number.isFinite(angle) || angle < 0 || angle > 180) throw Error("angle");
      const bottom = lowerHinge.point(angle);
      const faces = [base, [lowerHinge.q, bottom, lowerHinge.r], [upperHinge.q, top, upperHinge.r]];
      return {
        angle,
        faces,
        bottom,
        top,
        distance: length(bottom, top),
        crossing: contact(faces[1], faces[2], L),
      };
    }
    const critical = [0, 180, (((Math.atan2(C, B) / rad) % 180) + 180) % 180];
    const distances = critical.map((a) => length(lowerHinge.point(a), top));
    return {
      base,
      lowerHinge,
      upperHinge,
      pose,
      solve,
      range: [Math.min(...distances), Math.max(...distances)],
      coefficients: [A, B, C],
    };
  }
  // Intersection of two noncoplanar closed triangles along their common plane line.
  function contact(a, b, L) {
    const normal = (f) => unit(cross(sub(f[1], f[0]), sub(f[2], f[0])));
    const na = normal(a),
      nb = normal(b),
      axis = cross(na, nb);
    const tol = eps * L;
    if (Math.hypot(...axis) < eps)
      return Math.abs(dot(na, sub(a[0], b[0]))) < tol ? "coplanar" : "separate";
    const e = unit(axis);
    function cut(f, o, n) {
      const t = f.map((p) => dot(sub(p, o), n)),
        vals = [];
      for (let i = 0; i < 3; i++) {
        const j = (i + 1) % 3;
        if (Math.abs(t[i]) < tol) vals.push(dot(f[i], e));
        if (t[i] * t[j] < 0) vals.push(dot(at(f[i], f[j], t[i] / (t[i] - t[j])), e));
      }
      return [Math.min(...vals), Math.max(...vals)];
    }
    const x = cut(a, b[0], nb),
      y = cut(b, a[0], na),
      span = Math.min(x[1], y[1]) - Math.max(x[0], y[0]);
    return span > tol ? "intersect" : span >= -tol ? "touch" : "separate";
  }
  function axes(az, el) {
    if (![az, el].every(Number.isFinite) || Math.abs(el) > 90) throw Error("view");
    const a = az * rad,
      b = el * rad,
      x = Math.cos(a),
      y = Math.sin(a),
      s = Math.sin(b),
      c = Math.cos(b);
    const u = [y, -x, 0],
      v = [s * x, s * y, -c],
      n = [c * x, c * y, s];
    return (p) => [dot(p, u), dot(p, v), dot(p, n)];
  }
  // Split at edge intersections. Test each open subinterval; count boundaries as material.
  function exposure(a, b, polys, L) {
    const line = sub(b, a),
      width = Math.hypot(line[0], line[1]),
      tol = L * L * 1e-10;
    const result = { width, open: 0, longest: 0, intervals: [] };
    if (width <= 1e-8 * L) return result;
    const crossings = [0, 1],
      active = [];
    for (const pts of polys) {
      const edges = pts.map((p, i) => [p, sub(pts[(i + 1) % pts.length], p)]);
      const area = edges.reduce((x, [p, e]) => x + xyCross(p, e), 0);
      if (Math.abs(area) <= 2 * tol) continue;
      active.push([edges, Math.sign(area)]);
      for (const [p, e] of edges) {
        const den = xyCross(line, e);
        if (Math.abs(den) < tol * 1e-3) continue;
        const t = xyCross(sub(p, a), e) / den;
        if (t > 0 && t < 1) crossings.push(t);
      }
    }
    crossings.sort((a, b) => a - b);
    const covered = (p) =>
      active.some(([edges, k]) =>
        edges.every(([q, e]) => k * xyCross(e, sub(p, q)) >= -2e-14 * L * Math.hypot(e[0], e[1])),
      );
    let previous = null;
    for (let i = 1; i < crossings.length; i++) {
      const lo = crossings[i - 1],
        hi = crossings[i];
      if (hi - lo < 1e-11) continue;
      const p = at(a, b, (lo + hi) / 2);
      if (covered(p)) {
        previous = null;
        continue;
      }
      if (previous && !covered(at(a, b, lo))) previous[1] = hi;
      else {
        previous = [lo, hi];
        result.intervals.push(previous);
      }
    }
    for (const [lo, hi] of result.intervals) {
      const w = (hi - lo) * width;
      result.open += w;
      result.longest = Math.max(result.longest, w);
    }
    return result;
  }
  function measure(pose, az, el, L) {
    const project = axes(az, el),
      faces = pose.faces.map((f) => f.map(project)),
      a = project(pose.bottom),
      b = project(pose.top);
    return { a, b, faces, ...exposure(a, b, faces, L) };
  }
  return { model, measure, exposure, defaults, axes, at, clip, contact };
})();
if (typeof module !== "undefined") module.exports = Waves;
