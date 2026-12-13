# v4 計算エンジン

設計→領域→CP→Oriedita直接編集→形状評価→3D造形。生成されたCPは作図計画として扱い、MCP接続時は実際の折り線編集を行い、予想図とモデルを評価する。既存v3の直接編集監査は必須。計算スクリプトの成功は完成判定ではない。

## 円・川領域とCP生成

`creative_design.py` の出力の `continuous[0]` または `grid_seed_candidates[0]` 等を独立した JSON に保存する。`points` と `audit.scale` が必要。`creative_river_regions.py` は端末円を紙面でクリップし、内部枝の切断両側の木距離から膨張円の差領域を構成・比較する。面積・干渉・未予約領域を出す。ただしこれは川領域の候補であり、厳密なLangの川の成立を証明しない。

```bash
python3 scripts/creative_river_regions.py spec.json layout.json work/regions.json
python3 scripts/creative_cp_engine.py construct spec.json layout.json work/candidates --method auto
```

対応する構成は、対辺方向の二端末ストリップ、角と辺中点8スロットのカエル基本形に近い放射モレキュール（川崎条件を数値求根）、直交蛇腹。入力木の実現性や各部位の独立性は未検証。外部TreeMaker等を使えるときは、実際に動作するラッパーの argv を `solver.json` に明示する。例はインターフェースの説明で、実在のTreeMaker CLIではない。

```json
{"command":["/absolute/path/to/your_tree_solver_wrapper","{input}","{output}"]}
```

`--solver-config solver.json --method tree` で呼び出す。入力JSONはspec、points、scale、layout_audit、座標規約。出力は正方形0..1000の分割済みCP。タイムアウト・エラー・局所不成立は報告する。汎用外部ソルバー自体は同梱しない。

## 蛇腹

```bash
python3 scripts/creative_cp_engine.py grid work/grid.cp --x .25 .5 .75 --y .25 .5 .75
python3 scripts/creative_cp_engine.py radial work/radial.cp --hx .715 --hy .710
```

格子CPは直交する蛇腹2系列の山谷を反転パリティで設定し、すべての交点を分割。任意の順序付き不等間隔の内部座標に対応。探索は部位の格子位置に基づく投影距離の近似ランキング。木距離は折り上がりのユークリッド距離と一般に同じではないため、スコアは探索補助のみ。汎用ストレッチ、内部カド、任意ガジェット接続の生成器ではない。

## 立体造形

```bash
python3 scripts/creative_cp_to_mesh.py verified.cp work/mesh.json --mountain -90 --valley 90
python3 scripts/creative_shape3d.py work/mesh.json work/pose --restarts 4
```

CP変換は分割済み正方形、凸面のみ対応。折り角は全山・谷の初期目標を指定し、`--overrides` で0始まりのCP行番号別角度JSONを渡す。未指定三角形対角線は0度に固定。数値最小二乗で辺長と符号付き二面角を合わせる。出力は pose.json、pose.obj。実際の部位位置・寸法・姿勢と比較し、折り角またはCPを修正する。任意の角度組が成立するとは限らない。辺長相対誤差1e-5以下、角度誤差0.1度以下を静的拘束の合格とする。AABB接触候補は粗い検出に過ぎず、衝突・層順・連続運動・紙厚・実紙はunknown。3DのCP修正には再度Orieditaループを通す。

外部MCPに `generate_box_pleat`、`simulate_3d` 等がある場合は実際のスキーマと出力を確認して補助利用可。これらでOriedita直接作図や画像視認を代用しない。

## v5の上書き規約
[数学的厳密性](mathematical-rigor-v5.md)を優先する。旧v4の放射状候補の一部は新しい必要条件で拒否される。局所合格という旧い証拠は再検査を要する。
