# SEARCH-22.5 — optional mathematical candidate generator

Upstream: https://github.com/theplantpsychologist/SEARCH-22.5 (GPL-3.0). Technical report: https://github.com/theplantpsychologist/SEARCH-22.5/blob/main/report/report.tex. Current implementation: `database/tilings/query.py`, `database/tilings/faiss_cache.py`, `interface/serialization.py`.

## Mathematical knowledge
- Restrict crease orientations to k*pi/8 in this route; tan(pi/8)=sqrt(2)-1. This restriction alone does not establish foldability.
- Enumerate axial crease topologies with Z3/SAT, realize metric tilings with MILP (including equidistance quadruplets and Big-M constraints). SAT feasibility, metric feasibility, local foldability and global layering are different properties.
- Rational four-coordinate representation (a,b,c,d): x=a+(b-d)/sqrt(2), y=c+(b+d)/sqrt(2). Keep exact rationals until export; use uniform scaling and preserve symmetry.
- Use straight skeletons, Kawasaki-compatible propagation and hinges to construct creases; track paper-layer instances separately from planar faces. Orthogonal slicing of the folded state and degree-two-node simplification recover metric trees.
- At interior single vertices, Kawasaki requires alternating sector sums pi, Maekawa requires |M-V|=2. These are not global guarantees.
- Report: weighted graph Laplacian L=D-A, edge conductance 1/length, HKT Z(t)=sum(exp(-lambda_i*t)). Current implementation instead computes 64-dimensional cumulative Wave Kernel Signatures (CWKS) from discretized metric-tree eigenvalues: sum Gaussian bands around log positive eigenvalues, accumulate, normalize by final mass. FAISS IndexFlatL2 returns squared L2 distance; not a probability, exact isomorphism or physical error.
- Spectral similarity ignores part semantics, central/edge/corner flap accessibility and exact pose; distinguish tree topology, length ratios, symmetry and layer order independently.

## Required workflow
1. Preserve the original skill's constraints. For a novel uniaxial 22.5-degree base, compare personal-library and bundled base candidates against SEARCH-22.5. Do not use this route for pixel art, multi-axis models or edits requiring preservation of an exact supplied CP.
2. Extract essential parts, connections, lengths, symmetry and visible cues. Keep labels/directions/importance in a separate feature map. Supply a connected acyclic weighted tree with explicit positive lengths in consistent upstream units. Do not independently rescale limbs.
3. Retrieve a bounded batch (default 5, maximum 20). Inspect manifest first; compare actual trees, flap correspondence and length ratios. Never equate nearest spectral neighbor with a successful model.
4. Inspect exact-cp.json, candidate.fold, candidate.cp and folded.json. The adapter preserves flat/auxiliary edges in FOLD and omits explicitly mapped flat edges in CP with a recorded count; review omissions. Unknown assignments and missing square perimeter fail closed. Preserve immutable retrieved geometry and work on copies.
5. Run Oriedita on the exact adopted CP, requiring unchanged original skill gates (zero violations, started/completed, folded figure/model). Review layer order and actual unlabelled folded shape; label unresolved global validity, pose, sequence and physical folding separately. Adapt and revalidate after every geometry change. Only use DEFOX for the adopted validated geometry; do not claim a sequence from retrieval.
6. Record input tree, semantic map, engine revision, database config/identity, IDs, squared distance, CP hash, modifications and evidence. Cache identical requests by revision, DB identity and query; avoid rerunning unchanged searches. Load only this reference and compact manifests until detailed candidate inspection is needed. When unavailable or unsuitable, fall back to the original design workflow; do not fabricate results.

## Install and run
Use a separate trusted checkout of upstream and its Python environment. Follow its README to build topology DB, tilings DB and FAISS cache for the same N/symmetry; start with small N. Published statistics are not a downloadable database. Do not deserialize untrusted pickles. This adapter imports the search engine directly instead of starting the upstream HTTP server, which initializes Google Sheets logging. No upstream GPL code or database is bundled; consider license obligations before distribution of combined software.

From the skill directory, using upstream's Python:

```bash
/path/to/SEARCH-22.5/.venv/bin/python scripts/search225.py \
  --engine-root /path/to/SEARCH-22.5 \
  --tree assets/examples/search225-tree.json --db 3_none --n 5 \
  --out-dir /tmp/search225-run
```

Use a fresh output directory. Missing cache/dependency is a blocker, not an empty successful search. All retrieved candidates remain unverified. No external network calls or automatic DB generation.

## Optional local MCP
Install `mcp` in the upstream Python environment, then configure Codex:

```bash
codex mcp add search225 \
  --env SEARCH225_ROOT=/absolute/path/SEARCH-22.5 \
  --env SEARCH225_OUTPUT=/absolute/path/search225-runs \
  -- /absolute/path/SEARCH-22.5/.venv/bin/python /absolute/path/to/skill/scripts/search225_mcp.py
```

Call `search225_status` then `search225_query`. Tools return compact manifests with local paths, not large geometry or images. Confirm installation and a successful query before claiming the tool works. Local stdio MCP is not automatically a remotely accessible ChatGPT plugin. Test real data locally before production.
