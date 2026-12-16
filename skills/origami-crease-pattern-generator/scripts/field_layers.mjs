// One layer witness for the supplied geometry using the same pinned source as dotfold.
import fs from "node:fs";
import { pathToFileURL } from "node:url";
import path from "node:path";

const [root, input, output, precision] = process.argv.slice(2);
globalThis.onmessage = null;
let reply;
globalThis.postMessage = m => { if (m.type === "end") reply = m; };
await import(pathToFileURL(path.join(root, "src", "compute.js")));
// For dense fans the default auto epsilon may merge distinct short segments.
// Use the pinned intersection routine at a capped tolerance in this process only.
// The layer constraints and fixed-assignment checks are unchanged.
if (precision === "fine") {
  const { X } = await import(pathToFileURL(path.join(root, "src", "conversion.js")));
  const { M } = await import(pathToFileURL(path.join(root, "src", "math.js")));
  X.L_2_V_EV_EL = lines => {
    const d = M.min_line_length(lines);
    const i = Math.max(3, Math.ceil(Math.log2(d / 1e-7)));
    return [...X.L_eps_2_V_EV_EL(lines, d / 2 ** i), i];
  };
}
function request(type, ...args) {
  reply = null;
  globalThis.onmessage({data: {type, args}});
  if (!reply) throw Error("No result at " + type);
  return reply.arg;
}
request("setup");
const graph = JSON.parse(fs.readFileSync(input, "utf8"));
// The front-side loader without face lists reverses assignments. Undo that for a fixed CP.
graph.edges_assignment = graph.edges_assignment.map(m => m === "M" ? "V" : m === "V" ? "M" : m);
const f = request("doc_type_side_2_fold", JSON.stringify(graph), "fold", true);
const cell = request("get_cell");
if (process.argv[6] === "mesh") {
  fs.writeFileSync(output, JSON.stringify({fold: f, cell}), {flag:"wx"});
  process.exit(0);
}
// Optional extra constraints supplied by a motion. Never relax a crease
// assignment. The same propagation, consistency and layer checks still run.
if (graph.motion_orders) {
  const { SOLVER } = await import(pathToFileURL(path.join(root, "src", "solver.js")));
  const { M } = await import(pathToFileURL(path.join(root, "src", "math.js")));
  // A complete motion orders every pair in every cell. Its directed tournament
  // is transitive iff all out-degrees are distinct: remove the unique winner
  // and repeat. This checks *all* triples, including the solver's implied ones,
  // without the cubic enumeration. Incomplete orders still use propagation.
  const { CON } = await import(pathToFileURL(path.join(root, "src", "constraints.js")));
  const init = SOLVER.EF_EA_Ff_BF_BI_2_BA0;
  SOLVER.EF_EA_Ff_BF_BI_2_BA0 = (ef, ea, flips, pairs, index) => {
    const orders = init(ef, ea, flips, pairs, index);
    for (const [higher, lower] of graph.motion_orders) {
      const i = index.get(M.encode_order_pair([higher, lower]));
      const side = higher < lower ? 1 : 2;
      if (i == null || (orders[i] && orders[i] !== side)) throw Error("Incompatible motion order");
      orders[i] = side;
    }
    if (orders.every(a => a === 1 || a === 2)) {
      for (const faces of cell.CF) {
        const wins = new Uint32Array(faces.length);
        for (let i = 0; i < faces.length; i++) {
          for (let j = 0; j < i; j++) {
            const x = faces[i], y = faces[j];
            const id = index.get(M.encode_order_pair([x, y]));
            if (id == null || x === y) throw Error("Missing order in motion cell");
            wins[(orders[id] === 1) === (x < y) ? i : j]++;
          }
        }
        if (new Set(wins).size !== faces.length) throw Error("Cyclic motion order");
      }
      const unpack = SOLVER.unpack_cons;
      SOLVER.unpack_cons = (constraints, type, ...rest) =>
        type === CON.T.transitivity ? [] : unpack(constraints, type, ...rest);
    }
    return orders;
  };
}
request("build_variables");
request("build_constraints");
const pre = request("presolve");
if (pre[0] !== "ok") throw Error("Presolve conflict");
const [status, counts] = request("solve", 1);
if (status !== "success") throw Error("No layer witness");
const [stacks, orders] = request("Gi_2_CD_FO", counts.map(() => 0));
const above = new Set(orders.map(([a,b]) => a + "," + b));
const assigned = f.EF.map((e,i) => {
  if (e.length === 1) return "B";
  const [a,b] = e.slice().sort((x,y) => x-y);
  if (e.length !== 2 || f.Ff[a] === f.Ff[b] || above.has(a+","+b) === above.has(b+","+a)) {
    throw Error("Missing face order");
  }
  const m = above.has(b+","+a) !== f.Ff[a] ? "M" : "V";
  if (f.EA[i] !== "U" && f.EA[i] !== m) throw Error("Changed assignment at "+i);
  return m;
});
fs.writeFileSync(output, JSON.stringify({fold: {...f, EA: assigned}, cell, stacks, orders}), {flag:"wx"});
