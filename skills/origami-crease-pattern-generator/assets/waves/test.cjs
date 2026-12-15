const assert = require("node:assert/strict");
const test = require("node:test");
const W = require("./geometry.js");
const close = (a, b, t = 1e-7) => assert.ok(Number.isFinite(a) && Math.abs(a - b) < t, a + " vs " + b);
const s = W.defaults,
  m = W.model(s);
test("two equal distances, different coverage", () => {
  const a = m.solve(54).angles;
  assert.equal(a.length, 2);
  close(a[0], 112.022772443);
  close(a[1], 176.901871973);
  const obs = a.map((t) => W.measure(m.pose(t), 0, -10, 150));
  a.forEach((t) => close(m.pose(t).distance, 54));
  close(obs[0].open, 49.8015001);
  close(obs[1].open, 0);
  close(obs[1].width, 21.65463108);
});
test("two disconnected intervals and tangent contact", () => {
  const t = W.model({ ...s, upper: 40 });
  const o = W.measure(t.pose(30), -35, -10, 150);
  close(o.open, 150 * 0.61539909698);
  close(o.longest, 150 * 0.48596524803);
  const v = W.exposure(
    [0, 0],
    [1, 0],
    [
      [
        [0.5, 0],
        [0.6, 1],
        [0.4, 1],
      ],
    ],
    1,
  );
  assert.equal(v.intervals.length, 2);
  close(v.longest, 0.5);
  close(v.open, 1);
});
test("no solution, endpoint, double root, continuum", () => {
  assert.equal(m.solve(0).kind, "none");
  assert.equal(m.solve(m.range[0]).kind, "single");
  assert.equal(W.model({ ...s, upper: 0 }).solve(150).kind, "single");
  const c = W.model({ ...s, a: 11 / 17, c: 0.25, upper: 180 });
  assert.equal(c.solve(c.pose(0).distance).kind, "continuum");
  assert.throws(() => W.model({ ...s, b: 0.1 }));
});
test("distance round trips and scale invariance", () => {
  for (const [a, b, c, d] of [
    [0.5, 0.75, 0.5, 0],
    [0.31, 0.94, 0.2, 0.3],
    [0.1, 0.12, 0.9, 0.9],
    [0.4, 0.85, 0, 0],
  ])
    for (const upper of [0, 20, 80, 120, 165, 180])
      for (let lower = 0; lower <= 180; lower += 9) {
        const small = W.model({ ...s, L: 1, a, b, c, d, upper }),
          large = W.model({ ...s, L: 200, a, b, c, d, upper });
        const v = small.pose(lower),
          r = small.solve(v.distance);
        assert.ok(
          r.kind === "continuum" || r.angles.some((x) => Math.abs(lower - x) < 0.00002),
          JSON.stringify([a, b, c, d, lower, upper, r]),
        );
        const x = W.measure(v, 15, -5, 1),
          y = W.measure(large.pose(lower), 15, -5, 200);
        close(x.open * 200, y.open);
        assert.ok(
          x.longest <= x.open + 1e-9 && x.open <= x.width + 1e-9 && x.width <= v.distance + 1e-9,
        );
      }
});
test("synthetic static intersections", () => {
  const base = [
    [0, 0, 0],
    [1, 0, 0],
    [0, 1, 0],
  ];
  assert.equal(
    W.contact(
      base,
      [
        [0.25, 0.1, -1],
        [0.25, 0.1, 1],
        [0.25, 0.6, 0],
      ],
      1,
    ),
    "intersect",
  );
  assert.equal(W.contact(base, base, 1), "coplanar");
  assert.equal(
    W.contact(
      base,
      [
        [0, 0, 0],
        [0, 0, 1],
        [1, 0, 1],
      ],
      1,
    ),
    "touch",
  );
});
