---
name: origami-crease-pattern-generator
description: 折り紙の創作、展開図の設計と検証、試作からの学習に使う。
---

# 創作折り紙の設計と試作

紙の変化を見て、次に何を試すか、何を残す価値があるかを決める。既定は正方形一枚、切断・糊なし。用紙、枚数、題材、必須部位、編集可能な範囲は依頼を優先する。保存済みの原作、ユーザーの未保存作業、採用済みの候補を保つ。紙に触れていないときは触感を、映っていないときは裏側を、語られていないときは作者の意図を断定しない。

## 試作から学ぶ

- 自由創作や技法の発見では [試作と学習](references/practice.md) を使う。目的を決めずに探索し、拾った変化を二通りに見立てる。一手ずつ外した対照と別の途中形で確かめる。指定された題材と保つ条件は動かさない。
- 折り上がりを先読みするときは [展開図からの予測](references/world-model.md) で、重なり、厚み、使えるかもしれない紙端をたどる。折り順がある場合は初手だけを変えて先まで追う。完成形から逆算する場合は輪郭や配色の目標、複数部位の寸法がある場合は [一枚への配置](references/composition.md) から始める。
- [人が選んだ輪郭](references/preference.md) と [実紙の観察](references/material-experience.md) は、利用を許された記録と検証済みの範囲だけで使う。選好、計算上の整合、折りやすさを別に報告する。
- 試作と予測誤差を作業先に残す。次の設計では同じプロジェクトで利用してよい記録を読み直し、反例と適用条件も調べる。能力を測るときは [条件をそろえた比較](references/controlled-trial.md) を使い、評価用の課題や回答を学習に戻さない。

## 自分の弱点を調べて発展させる

- 題名や参考画像から創作するときは[題材から一枚の紙に移す](references/studio.md)を使う。まず自分で題材の特徴と省略、根の共有、立体姿勢を決める。簡易推定が題材と合わない場合は設計意図を自分で組み直す。原紙から折り順を確認した案と、途中から仕上げを確認した案を区別する。

- 複雑な作品では[同じ作品で紙の配分と折り順を比べる](references/studio.md#同じ作品で紙の配分と折り順を比べる)。胴が縮むときは、帯の取り合わせ、向かい合う辺の深さ、片端の絞りと折り返しを見直す。先端を保って根をずらすには、左右の絞り角を変える。分岐が同じ隅を奪い合うときは、先端を起こす順序と根をずらせる範囲を調べる。長短の実測、胴の曲げ、分岐、薄い部分と途中の最大層数、原紙からの手順を同じ案で照合する。
- 多数のカドを持つ新作では[部位の配置と分岐](references/composition.md#複数のカドと分岐を設計する)から始める。長さを守る部位と根を共有する部位を決め、先の数・谷の隙間・胴の縮みを確かめる。局所修正の後は反対側のずれと層の集中も比べる。姿勢は平坦な基本形を確認してから別に作る。
- 部位を作り分けたいときは [弱点別の練習](references/workshop.md) で、胴体に隠れやすい長さ・根幅・位置の誤差を測る。練習と評価は先に分け、採用しなかった試行も残す。失敗した理由を推測だけで決めない。
- 複数の層、カド分け、沈め、ひねりや膨らみを試すときは [層を選ぶ操作](references/maneuvers.md) を使う。姿勢・配色・厚みのどれを守りたいか決め、折り直したときの変化をそれぞれ測る。
- 余り、連動する筋、省略や変更の余地は [筋と部位の対応](references/crease-roles.md) で調べる。技法を転用するときは、元の紙での作用、他の途中形での反例、既知技法との共通点を示す。
- 題材がないときや失敗案から別の造形が見えたときは [見立てと省略](references/expression.md) を使う。元の作品と新しい方向を分け、実測した変化と人が受ける印象を分ける。

## 構造を読み、別案で確かめる

- **表裏の色の差を使う作品**では [色替えと折り順](references/paper-colors.md) を使う。残したい色の境界を決め、最外層と原紙の対応を追う。表裏各一色を使い、模様を描き足さない。折り順と展開図を一緒に残す。
- **設計能力を比較したい、未知の題材で試したい**ときは [順序と寸法からの自動設計](references/comparison.md) を使う。試行数、配置できなかった案、未解決、根幅を含む適合を分ける。題材名だけで部位配分が決まったと主張しない。開発に使った例と新規入力を分ける。
- **創作中の判断を記録したい**ときは [一手の記録](references/observe.md) で予測を先に保存する。制作記からの推測、本人がその場で記した感覚、計算出力を分ける。

- **複雑な展開図を読みたい**場合は [紙のどの場所が一緒に働くか](references/structure.md) を使う。まず `python3 scripts/structure.py INPUT.cp --html work/map.html --out work/map.json`。原図の線番号を示し、筋・面・帯・扇の重なりから役割を仮定する。先端の個数、動かせる数、実際に外から読める数を混同しない。
- **美しさ・自然さ・写実性・何に見えるか**は [一つの違いを比べる](references/aesthetic.md) へ。先に無記名で見えるものを記録し、題材を明かした後の評価と分ける。狙いに応じて反対の解釈を作る。同じ投影条件の案があれば比較票を作成できる。人の回答がない場合は仮説と次の試験を示す。
- **人間の創作判断・未知の題材への転用**は [制作記を照合する](references/precedent.md) へ。変更前の紙の関係、欲しい作用、守る部位を抽出し、転用案と試せない理由の両方を調べる。別の作品で成り立つと考えた条件が消えたら候補を撤回する。
- **多くの脚・角・鰭などを一枚から独自設計できるか比較**するときは [部位を折り分ける設計と実験](references/field.md) を使う。作例は検証用。新作では先に必要な輪郭を決めてから下の設計規約に従う。形が似ていても既存案を主題名だけ替えて新作としない。

## ほかの依頼に合う入口

- **硬い、引っ掛かる、滑る、離すと戻る、前の筋に取られる、実紙で予想と違う**ときは、下の「手の情報から方針を変える」を先に行う。素材が発想に与える影響、経験の蓄積や未知の紙への転用もここから始める。

- **何に見えるか、何が作れそうか、自由創作、偶然の変形、別の展開を見たい**ときは [紙の変形から発想する](references/discovery.md) を使う。題材なしで始めてよい。下の「形から発想する」を先に行う。
- **折り途中の相談・写真や動画・違和感の原因**には [診断と試験](references/intuition-integration.md) を使う。現状、競合する読み、一か所だけ変える操作、選び直せる観察点を返す。未知の層は仮説のまま保つ。
- **指定された未知の題材**では、残す輪郭・面・動作、取り違えそうな対象、視点、紙の制約を決める。変形から新しい表現を探すときも題材は固定し、別題材の案は分ける。
- **指定 CP の編集、既知基本形、ドット絵、反復・ユニット、個人ライブラリ、バッチ、DEFOX、紙厚予算の計算**は [専用の設計・検証経路](references/legacy-SKILL.md) へ。8×8・16×16 の指定ビットマップは dotfold を優先。手元の原図の利用を求められた場合は出典と改変箇所を確認する。指定図の読み取り専用検証では形を変えない。
- **作家の制作過程の採取**は [作家の報告](references/intuition-human.md) と [実演の観察](intuition-v8/references/observation.md) へ。発言、直接見た動作、解釈、計算、実紙の追試を分離する。参照作品を新作として転用しない。

## 手の情報から方針を変える

1. 折り手が感じたこと、目で追える動き、計算、未確認の原因を分ける。どの指で何を止め、どの縁がいつ動いたか、離す前と後を区切る。損傷の兆候や不可逆な変化があれば停止。感触を再現するために強く押さない。
2. 質問への回答だけなら [兆候から小試験を選ぶ](references/touch-probes.md) を使う。たとえば `python3 scripts/touch_probe.py resistance stall`。競合する説明と、それぞれで最初に違う動きを示す一点を返す。計測値がない場面でも進められる。抵抗でできた隙間や遅れを残す案と消す案を比べ、次に失うものも伝える。
3. 記録・再予測・試作を依頼されたら [予測と経験の手引き](references/touch.md) へ。プロジェクトの試行帳で `touch.py plan` → 任意の `sense` → 実施後に `finish`。既に結果を知っているものを事前予測にしない。合成・映像・実紙を分け、誤差を出せない未知条件では数値を保留し、転用可能な試験を一つ選ぶ。
4. 探索中の姿勢があれば同じ手引きの `echo` で位置と背景の変化を再計算し、戻った姿からも分岐を作る。軸自体がずれたら一軸計算を中止し、支える順や面の配分を再検討する。指定題材は守る。[作家の素材判断](references/touch-evidence.md) と [公開実験の検算](references/touch-lab.md) は根拠の違いを示して使う。

## 形から発想する

1. ユーザーの必須条件と自分で置いた仮目標を分ける。始点を保存。折り切った姿、途中で止めた姿、開き直した姿をできる範囲で比べる。立った面に隣接する余り、囲まれた背景、支えや向きを変えた時だけ現れる差を見る。まだ題材名を付けない。
2. [探索の手引き](references/discovery.md) に従い、面と姿勢の対応を置けるなら `scripts/discovery.py explore` → `study` で複数の先を調べる。写真しかなければ映った点に戻れる小試験を作る。自由な発想を求められたら、既存作品の検索より先に自分で見立てを作る。
3. 同じ形に、次に守る部分が異なる二つの意味を与える。片方を崩す観察を先に決め、自由創作なら `follow` でその意味から次の操作を作り直す。旧案、変更案、何もしない案を比較。別角度・別の支えで崩れれば、仮目標か折り方を見直して再試行する。意味の提案は Codex が担当する。計算値から人の印象を断定しない。
4. 何を見つけ、どこで選択が分かれ、何を諦め、何が未確認かを伝える。着想だけの依頼では原図やアプリを変更しない。採用した形を作品にする依頼では、特徴と紙上の位置を定めて下の設計規約へ進む。

## 一手を決める

スキルのルートで実行し、作業ファイルはプロジェクト内に保存する。まず兆候を短く記す。検索語には題材名に加えて「指の先で谷だけ閉じない」のような部位・動き・条件を入れる。ゼロ件なら固定点、接触、見えている紙端から独自の仮説を立てる。

```sh
python3 scripts/creative_intuition.py '翼の脇 余り 胸の帯' --limit 2
python3 scripts/creative_intuition.py T01 --only card
```

検索は折り途中の診断、実紙・見え方・転用の仮説、作者記録、出典付き知識を分けて返す。作家に帰属させるのは `account` のみ。提案した試験と予測は未検証。過去の試行があれば [条件付きの記録](references/intuition-memory.md) に従い `--memory` と `--context` で反例も照合する。検索順位は確信度ではない。

|判断したいこと|使う資料と実行方法|
|---|---|
|指を離すと戻る、片側だけ止まる、先が埋もれる|[手と紙の観察](references/intuition-hand.md) で最初に動いた点、接触の順、離した後の戻りを見る。|
|見た目がおかしい、別の題材にも見える|[輪郭・転用・分岐](references/intuition-integration.md) の V・T 系列。向き、隙間、層の露出、色、影を分ける。|
|どの特徴を省き、どこへ紙を回すか|[手段の比較](references/intuition-choices.md) の `scripts/intuition_choices.py`。守る条件、取り違えそうな対象、競合する紙を指定。|
|隠れた紙を開けば何が作れるか|保存済みの層図があれば [紙の余りと輪郭](references/intuition-reserve.md) の `scripts/intuition_reserve.py`。動かせない材質点を指定。|
|折り線の位置や角度でどこまで動くか|[目印の予測](references/intuition-motion.md) の `scripts/intuition_motion.py`。動く束と軸の仮定を明示し、目標以外の点も監視。|
|次回に試行を生かす|[試行記録](references/intuition-memory.md) の `scripts/intuition_memory.py plan` で先に予測を固定し、実施後だけ `finish`。素材が違う成功と今回の失敗を合算しない。|

1. 目標があれば記し、変えてはいけない点を決める。現状の CP、面・材質点、折り段階、紙、視点、観測の根拠を対応させる。見えない層や不明な量は null。元の状態へ戻れる場所を残す。
2. 原因 A と B で異なる結果が見える小試験を選ぶ。支える点、動かす束、方向、動き出し、遠い部位への影響、中止条件を操作前に決める。主変数を一つにする。予想外の形は現状を保存し、転用案を別に残す。指定題材は変更しない。
3. 操作後に同じ尺度で比較し、予測への支持と造形の改善を別々に記録する。両方、どちらでもない、不明も許す。未実施は not_run。改善しない同じ手を繰り返さず、保持・折順・層順・面配分・基本形のうち差を説明できる段へ戻る。

## 展開図を作成・変更する場合

以下の数学・直接編集・証拠の規約を維持する。単軸の22.5度系には [SEARCH-22.5](references/search225.md) も選べる。実行環境・DBを確認し、類似性と折り可能性を区別する。正規化 FOLD に対する `intuition-v8/scripts/local_checks.py` は補助検査。

MCP 接続時の新規創作・変更は [Oriedita の直接編集](references/oriedita-direct-loop.md) が専用経路の一括インポートより優先。仮説の投影計算を編集完了や折り検証に数えない。実行時間、許可、安全な作業文書、実装範囲の限界で止まったときは未達条件と最後に確認した状態を明示する。時間切れは unknown。

提出時は編集可能な CP、実行した場合の FOLD・画像・証拠、部位対応、必要な折順と変更履歴を分ける。局所条件、大域層順、姿勢、視認、厚み、途中経路、実紙を個別に報告。選んだ理由は、見えた差と捨てた案の代償で説明する。

## 設計と数学の規約

## Creative design route (mandatory for novel original subjects)

Read [creative design principles](references/creative-design-principles.md), [method selection](references/design-method-selection.md), and [quickstart](references/creative-design-quickstart.md). Exploratory readings of temporary states may precede the choice of subject. For an original subject selected for construction, define target features, surfaces, relative dimensions, topology and pose **before** selecting a design route or editing any crease. Do not default to searching for a derivative of an existing subject. Compare applicable methods; known-base adaptation is one valid option, not a prerequisite. The user-supplied CP, pixel-art, modular, repeating-structure, and explicit edit routes remain unchanged.

For multi-flap tree-type subjects, prepare `assets/templates/creative-design-spec.json`, run `scripts/creative_design.py`, and compare meaningful allocations. Treat the metric layout as a necessary condition only: rivers, surfaces, width, actual molecules and crease generation are separate. See [tree theory](references/tree-theory.md), [circle/river](references/circle-river-packing.md), [box pleating](references/box-pleating.md), [22.5-degree design](references/22-5-degree-design.md) and [molecule construction](references/molecule-construction.md). Run `creative_river_regions.py` on selected layouts, then `creative_cp_engine.py construct` to produce actual candidate CPs via supported radial molecules, crossed accordions, or a configured external solver. Compare construction evidence and feature mapping; unsupported topology remains unresolved. Never claim that grid seeds or circle diagrams are a CP.

Construct a verified base, then shape material features with [folding techniques](references/folding-techniques.md) and [3D shaping](references/three-dimensional-shaping.md). Use [feature evaluation](references/feature-evaluation.md) with exact material correspondence, and [iteration](references/iterative-design.md) to drive the Oriedita edit/validate/inspect/revise loop. Require evidence for all requested gates; missing evidence is unknown, not pass. Do not change the target or relax essential constraints without explicit justification and user authorization. Preserve the legacy validation/delivery requirements. For 3D shaping, convert the verified CP with `creative_cp_to_mesh.py` when supported, then solve hinge targets with `creative_shape3d.py`; assess actual pose and iterate. The static pose is not collision-free motion or physical proof. Read [computational engines](references/creative-engines-v4.md) for commands and capability boundaries.


## Mandatory Oriedita direct edit and visual feedback

For original designs and design edits, follow [the mandatory Oriedita direct loop](references/oriedita-direct-loop.md) whenever MCP is connected. This rule takes precedence over any generic CP-import or batch-validation route for these tasks. Call actual edit tools (`add_line` or verified editing actions), read back the changed CP, calculate folding, acquire the actual folded image and model, inspect them, evaluate all frozen requirements, and revise actual creases in response to failed checks. Never substitute a CP import, theoretical construction, batch script, or high-level opaque design call for direct editing. A complete first-pass success needs no artificial change. Otherwise keep iterating until all requested gates pass or a genuine execution/safety blocker prevents continuation; report incomplete honestly. Save the raw tool evidence and run `scripts/oriedita_loop_gate.py` on the round ledger before claiming recorded direct-loop completion. This audit checks record consistency, not authenticity. Read-only validation of a supplied CP and user-requested nonediting tasks remain unchanged.

## Mathematical evidence policy

Read [mathematical rigor](references/mathematical-rigor-v5.md) before constructing or accepting any novel design. Distinguish exact arithmetic, theorem assumptions, numerical tolerance, heuristic search, and external solver evidence. Run `creative_exact.py tree` on adopted tree layouts and `creative_exact.py cp` on the exact serialized CP after every direct-edit candidate. Inspect strict local status and topology issues; reject failures, keep unknown distinct from proof, and preserve original Oriedita checks. Use `creative_angle22.py` to derive algebraic reference intersections when applicable. Approximate decimal exports must be audited again; do not claim exact irrational geometry from rounded coordinates. Do not call a heuristic river reservation an actual river, a grid accordion a general box-pleated tree base, or a radial family Universal Molecule. For unsupported families use an actual documented external construction tool or report unresolved. Never relax geometry constraints to create a success claim.

## Source-linked origami knowledge library

Read [knowledge index](references/knowledge/INDEX.md) and [failure routing](references/knowledge/routing.md). For each creative design stage, retrieve only the applicable knowledge records with `python3 scripts/creative_knowledge.py search --tags tree,packing --limit 6` (substitute actual stage tags, or `--query` for Japanese terms). Record selected knowledge IDs, checked assumptions, application, actual computations and evidence using `assets/templates/knowledge-usage.json`. Retrieve more records only when required; do not load the entire catalog at every iteration. If a candidate fails, use the actual error and routing table to choose the next relevant technique. The cards distinguish mathematical identities, theorems, algorithms, design principles, heuristic scores, estimates and tools. They are not substitutes for original proofs or executable solvers. Do not infer that a method is implemented because it is documented. Verify source assumptions against original literature for novel construction claims. The mathematical rules and direct Oriedita editing, image inspection and correction loop remain mandatory. Do not relax the user's paper and no-cut/no-glue constraints to use a different theorem.

