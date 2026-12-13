# 数学的厳密性の規約 (v5)

## 主張のレベルを分ける

- `exact`: 対象・仮定・入力表現を明示し、厳密演算で検査した性質だけを指す。
- `numeric`: 数値誤差・許容差・解法・入力ハッシュを記録。近似解を証明と呼ばない。
- `heuristic`: 探索候補の優先順位。成立性の判定には使わない。
- `external`: 外部ソルバーの名前、版、設定、入出力、適用条件、成功・失敗・不明を保存する。
- `unknown`: 判定対象外、実装未対応、タイムアウト、近似のみ、証拠不足。成功に繰り上げない。

紙は正方形一枚・無切断・無接着を既定とする。物理的折り順、層順、静的3D形状、連続剛体折り、紙厚、最終的な認識性は互いに異なる。定理の適用範囲を超えて結論を出さない。

## 1. 木距離・活性経路

単軸基本形に用いる重み付き木について、全末端対の紙面距離がスケール付き木距離以上であるという条件を検査する。木の定理は適切な単軸基本形のモデル・仮定のもとで適用するものであり、幅・特定の完成姿勢・折り順・全体最適性・任意の立体形状を保証しない。SLSQPは非凸探索。得られた数値を大域最適解と呼ばない。

```bash
python3 scripts/creative_exact.py tree spec.json layout.json work/tree-exact.json
```

有限10進数として解釈した入力値を有理数化し、全末端対で `squared_slack = ||p_i-p_j||² - (s*d_T(i,j))²` を厳密に計算。正・零・負を区別する。`active_exact` は距離等式が成立する対。TreeMakerの活性経路構築を完了したという意味ではない。浮動小数で解いた配置は、スケールを丸め幅だけ縮小し、証明可能な下界を保存する。近い等式を厳密な等式に置き換えない。JSON入力は標準JSONデコーダで解釈した数値の十進表現を対象とする。

## 2. 円川領域・モレキュール・蛇腹

`creative_river_regions.py` の円クリップ・拡張円差分は Shapely による多角形近似の領域予約候補で、円川理論の川構築の証明ではない。木距離を満たすだけでその実装の川やモレキュールが成立するとは主張しない。活性経路の非交差性、分割多角形の境界、モレキュールの生成、実際のカド・川・接続、山谷・層順を別々に確認する。

`radial_molecule` は特定の数値求根モデル。Universal Moleculeとは呼ばない。v4で通っていた `.74,.74` および `.8,.76` の山谷付き候補は、v5で厳密局所必要条件違反として拒否する。直交蛇腹は格子候補。投影点間距離と木距離の差は探索スコアであり、樹形図実現の検証にはしない。

汎用構築が必要なら、TreeMakerの実際のソース/実行環境、または箱蛇腹専用ソルバーを使用する。`creative_cp_engine.py construct --solver-config ...` は明示された実行可能ラッパー用であり、TreeMakerそのものを同梱していない。TreeMakerは [公式配布](https://langorigami.com/article/treemaker/) の対応OS・ライセンスを確認する。任意の蛇腹の場合は [Box Pleating Studio](https://bp-studio.github.io/) や [COrigami公開実装](https://github.com/google-deepmind/origami-design) を候補にする。COrigamiのCLIはPython 3.14+が必要と公式READMEに記載されている。これらは候補ツールであり、このパッケージとの結合は未実施。出力CPを無条件に信頼しない。外部手法と独自部分を研究記録で分離する。

## 3. 正方形・局所平坦折りの厳密検査

```bash
python3 scripts/creative_exact.py cp candidate.cp work/candidate-exact.json
python3 scripts/creative_geometry.py audit candidate.cp work/candidate-screen.json
```

CP行を有限小数から `Fraction` に変換し、座標・外周区間の被覆・重複・交差・分割・外部頂点を厳密に検査。軸平行正方形かつ既に交点分割済みのCPが対象。非対応入力は適切な前処理か別ツールを使い、勝手なスナップは禁止。実際のCPファイルの厳密検査には `creative_exact.py cp` を用いる（従来の`creative_geometry.py`はfloat読込と数値スクリーンを含む）。計算量は線分対の比較で最悪二次。グラフ非連結はunknownとする。

内部頂点について、非零の方向ベクトルを厳密な偏角順に整列する。隣接方向の内積・外積を複素数の実部・虚部とみなし、交互の扇形の積が負の実数となることを厳密検査する。扇形が正、全周が2πなら交互和は0と2πの間なので、これは川崎条件と同値。前川の山谷本数差も検査する。

加えて、厳密な局所最小扇形の両端が同じ山谷なら Big-Little-Big の必要条件に反する。川崎条件を厳密に満たす頂点では、反対山谷の非狭義局所最小をcrimpし、隣接角の和から最小角を引いた角に統合する。残る2角が等しく山谷が同じになるまでの証拠列を探索する。縮約後の角の総和は元の2πではないため、最後の2角をπと要求しない。実装の探索上限は10000状態、128本まで。証拠列を発見できない場合はunknownとし、一般の完全判定器とは呼ばない。厳密座標で川崎条件不一致だが数値誤差範囲内なら、意図した幾何が成立する可能性を考慮しunknownとする。近似スクリーンに通っても厳密証明とはしない。

境界頂点に内部頂点の川崎・前川条件を適用しない。局所判定と正方形の検査は大域の層順、面の衝突、折り順の証明ではない。

## 4. 22.5度の厳密代数作図

```bash
python3 scripts/creative_angle22.py assets/examples/angle22-intersection.json work/angle22.json
```

Q(√2)の元を有理数対 (a,b) として保持。方向ベクトル(1,√2−1) の複素積によって22.5度の整数倍の方向を構築する。2直線の交点も同じ体の四則演算で計算する。これは方向・基準点の厳密作図であり、全22.5度系モレキュールの生成ではない。実際のCPの有限小数出力は代数値の近似になるため、丸め方を記録して再検査する。

## 5. Orieditaと最終ゲート

直接編集ループは必須のまま。設計段階で確定した必要条件を候補ごとに検査し、拒否された候補の理由を記録する。近似数値で作成したCPは独立した局所/大域検証に渡せるが、strict local がunknownの場合に厳密な局所証明済みとは報告しない。Orieditaで0違反・計算完了・画像とモデル取得を確認し、必要な大域層順と部位対応を別途確認する。数学的に厳密な証明を要求されている項目はunknownでは合格しない。紙面の等長写像・面積・交差、層順を独立にチェックする。`creative_shape3d.py`の近似静的姿勢、AABB検出は連続無衝突の証明ではない。曲面、物理的衝突の完全判定、任意の折順は未実装。

## 参照文献・学習資料

- Thomas C. Hull, *The Combinatorics of Flat Folds: a Survey*, https://arxiv.org/abs/1307.1065
- MIT 6.849, Class 3: Single-Vertex Crease Patterns, https://ocw.mit.edu/courses/6-849-geometric-folding-algorithms-linkages-origami-polyhedra-fall-2012/resources/class-3-single-vertex-crease-patterns/
- Abel et al., *Flat Foldings of Plane Graphs with Prescribed Angles and Edge Lengths*, https://erikdemaine.org/papers/GraphFolding_JoCG/
- Robert J. Lang, *Origami Design Secrets*, 2nd edition, https://langorigami.com/publication/origami-design-secrets-2nd-edition/
- *Lang’s Universal Molecule Algorithm*, https://scholarworks.smith.edu/csc_facpubs/305/

文献は理論の参照先。v5のコードは独自の限定的な実装であり、文献の全アルゴリズムを移植したという意味ではない。
