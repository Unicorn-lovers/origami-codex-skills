---
name: origami-crease-pattern-generator
description: 創作折り紙の題材分析、紙面配分、展開図設計・編集、折り畳み・造形、Oriedita検証、紙の変形からの直感的診断、実作者の動画観察と知識更新を統合する。CP/FOLD、折順、3D、設計改善に使用する。
---
# Origami Creative Design v9 — integrated intuition-driven design

## 絶対条件と優先順位
正方形一枚・切断なし・糊なしを既定とし、ユーザーが別条件を明示した時だけ変更。平坦ベースと立体仕上げを別状態として扱う。見た目・局所条件・大域層順・途中経路・実紙再現は別の主張。未知を成功に変換しない。外部ツールを実行していないのに検証値を作らない。創作者の暗黙知を完全に再現したとは主張しない。

## ルーティング（v9）
- まず `references/intuition-integration.md` を読む。既存のGitHub Skillを導入済みの場合は `references/legacy-SKILL.md` の専用経路（dotfold、基本形、反復構造、個人ライブラリ、バッチ、DEFOX、紙厚）を保つ。未導入の機能は使用可能と見なさない。
- 新規創作は下記のv6設計・数学規約を必ず適用。参照画像・観測から違和感を特定し、`python3 scripts/creative_intuition.py '症状 部位 構造' --tags tree,packing` などで診断候補と数学知識を別々に検索する。タグは実際の状況に合わせる。必要時のみ `python3 intuition-v7/scripts/retrieve.py '症状 場面' --limit 4` を実行する。
- SEARCH-22.5は適用可能な単軸22.5度系の候補生成経路の一つ。`references/search225.md` を参照。実行環境・DBが確認できないときは別経路へ。候補の類似度は折り可能性の証拠ではない。
- **MCP接続時、新規創作・設計変更ではOrieditaへの実機直接編集が必須**。候補生成スクリプトや検索結果は設計入力であり、CP一括インポートで直接編集を代替しない。`references/oriedita-direct-loop.md` が優先。読み取り専用検証は例外。
- 動画・実紙の観察には `intuition-v8/references/observation.md` を使い、観測・推定・作者確認・再現試験を分離する。

## 実行ループ（必須）
1. **目標の分解**：題材の識別に不可欠な部位、接続、露出長・幅・姿勢、色、必須条件、妥協可能な特徴を定義。参照画像があれば視点と隠れた領域も記録。
2. **候補構造**：既存図を適法に検索し出典を記録。基本形の比較、樹形図/円川、箱蛇腹、22.5度系、局所モレキュール、曲げ・立体化から適切な候補を選ぶ。どの枝がどの紙領域を使うか明記。ソフトがなければ数学的な構成案と未検証状態を明示。
3. **状態の保存**：CP/FOLD、面と部位ID、山谷、画像視点、層情報、紙条件、検証値、ハッシュを保存。隠れた層・紙厚・力は観測がなければnull。
4. **兆候の抽出**：紙端の位置、浮き、反発、曲がり、局所の抵抗、面の接触・重なり、輪郭、部位比率。観察事実と解釈を分離。3D画像から触覚を推測で測定しない。
5. **直感を行動に変える**：診断ルールを検索し、競合原因A/Bと区別できる予測を選ぶ。一度に一つの主要変数を変え、最も可逆・低コストな試験を優先。何を観察すれば仮説を棄却できるかを先に決める。
6. **操作**：紙の実験では固定点・動かす面・目標角・中止条件を記録。デジタルではCP複製または分岐を作成し、正確な対象線/頂点を編集。MCP接続時は直接編集規約に従い実機で変更する。実行不可の場合は試行案として記録。
7. **検証**：交点分割、境界、重複、必要な平坦条件を検査。正規化FOLDには `python3 intuition-v8/scripts/local_checks.py model.fold` を補助として使用。Orieditaでは直接編集後のCP照合（読み取り専用検証ならインポート）、局所違反、折り計算、画像・モデルの取得。層順・折順・紙厚・実紙の検証は別途行う。
8. **結果と更新**：変更前後の同一条件で比較。supports_a / supports_b / supports_both / supports_neither / inconclusive / not_run のどれかを記録。改善しない場合に同じ操作を反復しない。証拠IDを付けた試験ログに追記。既存の成功候補は保持。合成知識の信頼度を試験なしに上げない。
9. **再設計**：同じ構造上の失敗が繰り返すなら基本形・部位配分から分岐。必須条件を満たす候補の間でのみ造形評価を比較。探索予算・停止条件はユーザーの指定を優先。
10. **提出物**：編集可能なCP、FOLD/画像/検証値（実行済みの場合）、部位マップ、折順案、直感による変更履歴、未確認事項。物理試作なしでは「実際に折れる」と断定しない。

## トークン・探索制御
小さい診断候補集合、必要な参照だけ、候補ハッシュでのキャッシュ（ツール版・設定もキーに含む）、バッチの要約を優先。外部計算タイムアウトはunknown。複数エージェントは利用可能かつ許可される時だけ、独立した候補評価などに限定。探索/厳密監査/形状評価の役割を分けるがモデル名や利用可能性を仮定しない。

## 知識データ
`intuition-v8/diagnostics.jsonl` の38個は人手の観察ではなく、AIが作成した未検証の競合仮説。v7は100基本判断・1,178件の合成ケース。出典と実測を区別する。`intuition-v8/scripts/intuition.py` は検索と記録の検査・集計を行う。自動学習や自動的な仮説の真偽確定は行わない。

## v6設計・数学規約（継承、必須）

## Creative design route (v5, mandatory for novel original subjects)

Read [creative design principles](references/creative-design-principles.md), [method selection](references/design-method-selection.md), and [quickstart](references/creative-design-quickstart.md). For novel original subjects, define target features, surfaces, relative dimensions, topology and pose **before** selecting a design route or editing any crease. Do not default to searching for a derivative of an existing subject. Compare applicable methods; known-base adaptation is one valid option, not a prerequisite. The user-supplied CP, pixel-art, modular, repeating-structure, and explicit edit routes remain unchanged.

For multi-flap tree-type subjects, prepare `assets/templates/creative-design-spec.json`, run `scripts/creative_design.py`, and compare meaningful allocations. Treat the metric layout as a necessary condition only: rivers, surfaces, width, actual molecules and crease generation are separate. See [tree theory](references/tree-theory.md), [circle/river](references/circle-river-packing.md), [box pleating](references/box-pleating.md), [22.5-degree design](references/22-5-degree-design.md) and [molecule construction](references/molecule-construction.md). Run `creative_river_regions.py` on selected layouts, then `creative_cp_engine.py construct` to produce actual candidate CPs via supported radial molecules, crossed accordions, or a configured external solver. Compare construction evidence and feature mapping; unsupported topology remains unresolved. Never claim that grid seeds or circle diagrams are a CP.

Construct a verified base, then shape material features with [folding techniques](references/folding-techniques.md) and [3D shaping](references/three-dimensional-shaping.md). Use [feature evaluation](references/feature-evaluation.md) with exact material correspondence, and [iteration](references/iterative-design.md) to drive the Oriedita edit/validate/inspect/revise loop. Require evidence for all requested gates; missing evidence is unknown, not pass. Do not change the target or relax essential constraints without explicit justification and user authorization. Preserve the legacy validation/delivery requirements. For 3D shaping, convert the verified CP with `creative_cp_to_mesh.py` when supported, then solve hinge targets with `creative_shape3d.py`; assess actual pose and iterate. The static pose is not collision-free motion or physical proof. Read [computational engines](references/creative-engines-v4.md) for commands and capability boundaries.


## Mandatory Oriedita direct edit and visual feedback

For original designs and design edits, follow [the mandatory Oriedita direct loop](references/oriedita-direct-loop.md) whenever MCP is connected. This rule takes precedence over any generic CP-import or batch-validation route for these tasks. Call actual edit tools (`add_line` or verified editing actions), read back the changed CP, calculate folding, acquire the actual folded image and model, inspect them, evaluate all frozen requirements, and revise actual creases in response to failed checks. Never substitute a CP import, theoretical construction, batch script, or high-level opaque design call for direct editing. A complete first-pass success needs no artificial change. Otherwise keep iterating until all requested gates pass or a genuine execution/safety blocker prevents continuation; report incomplete honestly. Save the raw tool evidence and run `scripts/oriedita_loop_gate.py` on the round ledger before claiming recorded direct-loop completion. This audit checks record consistency, not authenticity. Read-only validation of a supplied CP and user-requested nonediting tasks remain unchanged.

## Mathematical evidence policy (v5; mandatory)

Read [mathematical rigor](references/mathematical-rigor-v5.md) before constructing or accepting any novel design. Distinguish exact arithmetic, theorem assumptions, numerical tolerance, heuristic search, and external solver evidence. Run `creative_exact.py tree` on adopted tree layouts and `creative_exact.py cp` on the exact serialized CP after every direct-edit candidate. Inspect strict local status and topology issues; reject failures, keep unknown distinct from proof, and preserve original Oriedita checks. Use `creative_angle22.py` to derive algebraic reference intersections when applicable. Approximate decimal exports must be audited again; do not claim exact irrational geometry from rounded coordinates. Do not call a heuristic river reservation an actual river, a grid accordion a general box-pleated tree base, or a radial family Universal Molecule. For unsupported families use an actual documented external construction tool or report unresolved. Never relax geometry constraints to create a success claim.

## Source-linked origami knowledge library (v6; mandatory retrieval)

Read [knowledge index](references/knowledge/INDEX.md) and [failure routing](references/knowledge/routing.md). For each creative design stage, retrieve only the applicable knowledge records with `python3 scripts/creative_knowledge.py search --tags tree,packing --limit 6` (substitute actual stage tags, or `--query` for Japanese terms). Record selected knowledge IDs, checked assumptions, application, actual computations and evidence using `assets/templates/knowledge-usage.json`. Retrieve more records only when required; do not load the entire catalog at every iteration. If a candidate fails, use the actual error and routing table to choose the next relevant technique. The cards distinguish mathematical identities, theorems, algorithms, design principles, heuristic scores, estimates and tools. They are not substitutes for original proofs or executable solvers. Do not infer that a method is implemented because it is documented. Verify source assumptions against original literature for novel construction claims. The v5 mathematical rules and v3 direct Oriedita editing, image inspection and correction loop remain mandatory. Do not relax the user's paper and no-cut/no-glue constraints to use a different theorem.

