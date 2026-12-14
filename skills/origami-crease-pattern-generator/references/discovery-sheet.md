# 紙上の点を追って、途中の姿から次の折りを試す

`scripts/discovery_sheet.py` は一枚の正方形を厚さゼロの剛体面に分け、紙上の同じ位置を折る前後で追跡する。途中で見えた隙間や張り出しを調べたいときは、その角度の状態を保存して次の候補を出す。面番号は分割で変わり得るので、守りたい先端や根元は元の紙の座標で記録する。

## 例　半分に閉じる途中で角を折る

スキルのルートで `requirements-creative.txt` の依存を導入して実行する。

```sh
PYTHONPATH=scripts python3 - <<'PY'
import discovery_sheet as sheet

start = sheet.square(100)
book = next(a for a in sheet.actions(start)
            if a["axis"] == [[50, 0, 0], [50, 100, 0]]
            and a["side"] == -1 and a["degrees"] == -180)
halfway = sheet.apply(start, dict(book, degrees=-90))
closed = sheet.apply(start, book)
corner = next(a for a in sheet.actions(halfway)
              if a.get("scope") == "face" and a["split"] == [0]
              and [75, 0] in a["material_axes"][0] and a["degrees"] == 60)
branch = sheet.apply(halfway, corner)

for state in (start, halfway, closed, branch):
    print("面数", len(state["paper"]), "先端", sheet.position(state, [100, 0]),
          "根元", sheet.position(state, [50, 0]))
PY
```

根元を固定したまま先端が高さ 50 まで上がり、閉じると元の紙の反対側の角と重なる。途中から分岐すると、立った面の角に新しい折り線が入り、面数が 2 から 3 になる。次にどの面を押さえどの角が動くかを手元で試す。指が届かない、ほかの層が追従する、面がたわむといった観察は別に記録する。

## 入力と再現

- `square(size)` は原点から一辺 `size` の正方形を作る。任意の状態では `paper[i][j]` が紙上の 2 座標、`pose[i][j]` が同じ点の現在の 3 座標。単位はそろえる。面は単純な凸多角形で、末尾で始点を繰り返さない。番号は 0 始まり。
- `from_fold(fold)` は 2 次元の `vertices_coords` と `faces_vertices` がある展開図を開いた状態で読む。各内部辺を動かす候補とし、元の山谷指定や折り角を拘束しない。補助的な三角分割を含む場合は、本来の面に戻してから使う。辺一覧だけの入力や切れ目には対応しない。
- `from_oriedita(folder)` は `assets/examples/fox-face/validated/ruff` のような保存先を取り、`intuition_reserve` のハッシュ検査と層図の照合を経て、折り畳まれた位置から始める。面番号は FOLD の配列順を使う。層の上下は変形後へ引き継がない。
- `validate(state)` は面の重なりや穴のない正方形分割、辺での連結、各面を伸縮なしで移せること、共有辺両端の一致を数値で検査する。長い辺の途中に別の面の頂点がある場合も、区間に分けて照合する。長さの基準許容差は紙の外接枠の長辺の約 1 億分の 1。判別できない細片や矛盾には `ValueError` を返す。
- `actions(state)` から選んだ辞書の `degrees` だけを変えて `apply(state, action)` に渡す。元の状態は保存される。回転角は現在の姿からの相対値で、軸 `axis` の第 1 点から第 2 点へ向かう右手系、−180 度から 180 度まで。候補は正負の 60・120・180 度と、既存の折り目で隣り合う二面を同一平面にそろえる角度。経過を並べるときは毎回同じ開始状態から計算する。新規折り線では 0 度も面の分割を残す。

## 候補の読み方と限界

`material_axes` は元の紙上の線分の一覧、`axis` は現在の空間の回転直線を定める 2 点、`moving` は分割後に動く面の番号。`kind=hinge` は空間で同一直線上にある共有辺をまとめ、その辺を除いてもつながっている面の束を一緒に回す。別の経路で両側がつながる場合は、その境界だけを独立には動かさない。

`kind=crease` では `split` に分割前の面番号を残す。負側の面は番号を維持し、正側の面は末尾に追加する。`side` が動かす側を示す。正側は軸に沿って進んだときの左側で、平らな束は +z 側から、立った面は原紙の +z 側を移した側から見る。

- `scope=stack` は全頂点が同じ高さにあるとき、現在の外接枠の対角線・中線・斜めの線・三等分線、端点同士を重ねる線から試す。横切る全層を分け、各辺の交点を同じ内分比で原紙に戻す。
- `scope=face` は高さがそろわないとき、面の一つの角を両隣の辺の中点で折る。動く部分と残る部分との接続が回転軸上に保たれる場合だけ候補にする。

これらは限られた単軸の仮説。層を指で分離できるか、途中で衝突しないか、厚みや摩擦を含めて姿が保てるかは別の検証が必要。同時に複数の軸を動かす折りや曲面は探索しない。候補が尽きても折れないことの証明にはならない。
