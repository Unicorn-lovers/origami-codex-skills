# 途中の紙から別の作品を育てる

```sh
python3 scripts/expression.py branch work/practice/practice.json work/free
python3 scripts/expression.py branch work/design/design.json work/other --intent contrast --budget 24 --seed 17
```

[試作の記録](practice.md) を再生する。題材未定なら `practice.json`、元の狙いから外れた案を育てるなら `design.json` を使う。後者では元の採用案と最小誤差の案を除き、固定手順と厚さの上限を保つ。指定された題材や配色を変える案は別案として残す。評価専用の資料を練習に使わない。

## 何を残すか

`auto` では一手で急に変わった傾き、表裏の色の隔たり、最後の一手を途中で止めた高さを手掛かりに一つを選ぶ。直前の折りがあれば変化量を比べる。元の値の75%以上を残す条件で、下表の次の二項目から順に案を比べる。手動指定時は左からの順。これは探索上の仮定で、評価者が感じる強さの尺度は揃っていない。

|意図|観察する順序|対照の見方|
|---|---|---|
|`motion` 動勢|外接枠の細長さを加味した傾き、長軸方向への面積重心の偏り、細長さ|跳ぶ直前の緊張感と、倒れそうな不安定さを分ける。名前を伏せて動く向きが伝わるか聞く。|
|`body` 量感|円形度、輪郭の最大の方向転換の緩さ、外接枠の充足率|丸みを強めた案で骨格の角を失わないか。実際の曲率や体積は別に測る。|
|`contrast` 表裏|二色の重心の距離と長辺の比、少ない色の面積率の2倍、最大の裏色領域が裏色全体に占める割合|小さくても視線を集める色を、単に面積が小さい理由で消さない。|
|`relief` 立体感|最終手を90度で止めた高さ、閉じた輪郭の円形度、投影面積|保持した姿と閉じた姿を比べる。開口が影に隠れる角度を探す。|
|`abstraction` 誇張と省略|細長さ、二色の均等度、手数の逆数|細長さを誇張した形と、資料に対応する部位比を保った形を比べる。|
|`departure` 既存案からの変化|入力中で最も近い輪郭との違い、手数の逆数、二色の均等度|重心と外接枠の長辺を揃えた共通面積と和集合の比を1から引く。向きの差も含む。独創性は別に評価する。|

最初の一手を複数試す。ある案より全項目で同等以上で一項目でも優れた別案があれば、前者を外す。残った案から二手目を伸ばす。初期状態も含めて同じ方法で選び直す。最後に一手ずつ削って最初から折り直す。省略前と比べた各項目の低下が0.025以内で保存条件を満たす限り続ける。省略の対照と出発点は探索数の外。見せ場の消失、実物らしさ、生命感は [部位の関係](aesthetic.md) と人の観察で調べる。

`branch.json` で `source` の途中形、元目的なら選んだ `old_ranking_winner`、見立て別の `alternative_choices`、省略した `omission_history`、不採用も含む `trials` を追う。題材名は限られた語彙と形の関係を組み合わせた仮説。具体的な部位を指せないときは名前を外し、[別の意味](discovery.md) を探す。`candidate.cp` と `steps.json` は閉じた姿用。`held_last_fold` は最後の一手を途中で保持した各面の原紙座標と三次元座標。頂点の一致と面内距離を検査する。自己衝突、保持を解いた後の姿、実紙での成立は未検査。

## 人によって好みが違うとき

```sh
python3 scripts/expression.py fit work/survey/key.json work/answers/*.json --human --out work/profiles.json
python3 scripts/expression.py branch work/practice/practice.json work/personal --profiles work/profiles.json --rater p
```

学習用の [匿名評価票](controlled-trial.md) のうち、利用許可を得た人の回答だけを手元で使う。実験の評価用の回答は除く。同じ人には同じ仮名を用い、別の回を足すには学習時に `--more 別のkey.json その回の回答ファイル群` を付ける。本人性は自己申告。同一人・課題・試行内の美しさの点差を二案の順位に変換し、同点や欠測を除く。評価者ごとに [輪郭の選好](preference.md) と同じ作品群単位の検証を行う。支持が得られた人の予測を、残った候補すべてが範囲内の場合だけ優先する。人の選好を未知の色、動作、実紙での折りやすさへ広げない。

設計と目的を往復させる考え方は [Dorst と Cross の研究](https://www.sciencedirect.com/science/article/pii/S0142694X01000096)、複数の尺度で候補を残す考え方は [Deb らの非支配ソート](https://web.njit.edu/~horacio/Math451H/download/2002-6-2-DEB-NSGA-II.pdf) を参考にした。
