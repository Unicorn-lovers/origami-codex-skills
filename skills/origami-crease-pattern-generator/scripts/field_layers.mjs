// One layer witness for the supplied geometry using the same pinned source as dotfold.
import fs from "node:fs";
import { pathToFileURL } from "node:url";
import path from "node:path";

const [root, input, output] = process.argv.slice(2);
globalThis.onmessage = null;
let reply;
globalThis.postMessage = m => { if (m.type === "end") reply = m; };
await import(pathToFileURL(path.join(root, "src", "compute.js")));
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
