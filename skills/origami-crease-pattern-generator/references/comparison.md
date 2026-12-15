# 部位の順序と寸法から展開図を作る

脚や鰭が胴の左右に並ぶ題材で、根元の位置が隙間と重なりに及ぼす違いを比べる。入力は [クワガタムシ](../assets/examples/field-stag.json)、[ウミガメ](../assets/examples/field-turtle.json)、[クモ](../assets/examples/field-spider.json)、[イモリ](../assets/examples/field-newt.json)。四つとも開発中に使用した例。寸法は造形の目標値で、生物の実測値は含まない。

## 計算と再検査

スキルのディレクトリで Python 3.10 以上と Node.js を使う。最初の取得先は固定版の [Flat-Folder](https://github.com/origamimagiro/flat-folder)。手元に固定版がある場合はその場所を ROOT に指定する。出力先は新規フォルダを選ぶ。

```sh
python3 -m pip install -r requirements-creative.txt
ROOT=$(PYTHONPATH=scripts python3 -c 'from pathlib import Path; from dotfold import flat_source; print(flat_source(Path("work/cache")).resolve())')
python3 scripts/edge_review.py run work/results --flat-folder-dir "$ROOT"
python3 scripts/edge_review.py verify work/results
```

`review/index.html` を開く。部位ボタンで元の紙、平坦投影、根幅、突出長、該当する展開図の行を照合する。出力した展開図の行番号は 1 から数える。手元の入力には `--brief my-brief.json` を追加する。複数指定可。指定時はその入力だけを使う。

|出力|確認できる内容|
|---|---|
|各題材の `brief.json` と `schedule.json`|仕様、計算前に列挙した全候補、配置できない理由|
|`summary.json`|全試行、異なる展開図の数、未解決を含む各案の判定|
|`candidate.cp` と `state.json`|山谷を確定した展開図とその山谷で解き直した一つの平坦状態|
|`report.json` と `checks.json`|部位の元座標と投影座標、前後・左右・幅の照合、全頂点の再計算|
|`structure.json`|部位のラベルを与えずに抽出した候補と指定点の照合|
|`review/layers.json`|投影の各領域を覆う面と順序、山谷の整合性、層数で重み付けした総面積|
|`review/transfer.json`|制作記の各除外条件、参照対象、同点、該当なし、条件を外した比較|
|`manifest.json`|保存した各ファイルの SHA-256|

`verify` はファイル一覧と内容を照合し、仕様から配置候補を再生成して部位と構造を再計算する。保存された層順を面ごとの被覆、上下の関係、山谷と照合する。各面の対称差面積の許容値は 10⁻⁷。投影の各領域の面積に層数を掛けた総和を正方形の面積 160000 と突き合わせる。層順の探索は再実行しない。元の実行時に表示されたハッシュを別に保管した場合は `verify work/results --sha256 値` で一覧自体の差し替えも調べられる。試行時刻の証明にはならない。

## 自動で決まる量と指定する量

- 指定するのは `edge_order` の左右各辺で前から後ろ、上下各辺で左から右に並ぶ部位名、突出長、根幅、胴の寸法、面積、許容差。すべての末端を一度ずつ指定する。左右二対以上、左右同数、同じ辺の突出長は一定、左右同じ長さ、根幅は突出長の2倍が対象。配置には木の各末端の辺長を使い、木全体の実現は判定しない。
- 同じ辺に n 個の根元を置く。一辺 400 の座標系で、胴の辺長を L、根幅を w とする。等間隔では区画の中心 (i + 1/2)L/n、等しい余白では w/2 + iw + (i + 1)(L − nw)/(n + 1) を用いる。i は 0 から始め、中心は 0.5 刻みに丸める。[折り返し区間の逆算](field.md) で原紙へ戻す。必要な折り返しが収まらないときは棄却する。
- `--budget` は各方式 1〜6 案で既定は 4。順に直角、直角で四隅を折る、左右の最前・最後の扇を逆向きに傾ける、同じ傾きで四隅を折る、傾きを反転、その四隅を折る。途中で失敗しても案を追加しない。角の処理量は根元から端までの最小余白の半分を切り下げる。紙の割付、山谷、層順を出力する。題材名や既存の展開図から案を引かない。
- 各ソルバー呼出しの上限は 10 秒。角の処理なしは最大 2 回、ありは最大 3 回。同数の候補でも処理時間は異なる。時間切れは環境で変わる。局所条件の不成立、座標精度不足、時間切れを混ぜて折れないと数えない。同じ題材内の案や先端を、独立な作品とは数えない。

## 何を測ったか

`python3 scripts/structure_outline.py input.cp --out work/outline.json` は [紙面の構造](structure.md) と全折り筋を平坦にした面の和集合から、外周の各材質点を調べる。投影が閉じない場合は判定保留。開き角 60° 以下、輪郭の凸角、扇の対、別の外周頂点と重ならず凸角に残る扇の対を別々に集計する。正規化した座標で面の和集合を 10⁻⁹ 刻み、輪郭の単純化を 10⁻⁸、先端の照合を 10⁻⁷ とする。同じ構造から発生した指定点との一致は内部整合性の検査。部位名と前後が合っているかは [部位の照合](field.md) を別に行う。

`review/pairs` には等間隔の先頭二案が両方適合し、全先端が維持された場合の輪郭を保存する。[見え方の比較](aesthetic.md) で、題材名の有無と左右の割付を分けた空の票を作れる。人の評価を得る前に幾何量から好みや写実性を推定しない。

```sh
python3 scripts/aesthetic.py blind work/results/review/pairs/*.json --with-caption --out work/forms
python3 scripts/aesthetic.py audit work/forms
python3 scripts/precedent.py check --by all
```

[制作記の照合](precedent.md) は公表済みの記述を後から分類したもの。新しい一手を実際に試すときは [観察帳](observe.md) で試す前の予測と試した後の観察を分ける。
