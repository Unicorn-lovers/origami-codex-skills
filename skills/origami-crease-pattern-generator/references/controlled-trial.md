# 未見の輪郭を使った条件比較

同じ基盤モデルで A は Skill なし、B は数学だけ、C は創作判断を追加、D は C に事前の創作経験を追加する。学習や調整に使った作品の別名・鏡映・近い変形を含めて評価から外す。評価開始前に課題、各条件の入力、モデル、記憶、試行数、時間を固定し、評価中は学習を止める。課題の未見性と条件の独立性は実験者が確認する。

```sh
python3 scripts/controlled_trial.py targets.json \
  --A /absolute/a --B /absolute/b --C /absolute/c --D /absolute/d \
  --trials 3 --seconds 30 --out comparison.json
```

4 本とも信頼できるオフラインの実行ファイルを絶対パスで指定する。比較器はシェルや外部サービスを使わない。子プロセスのファイル参照や通信は隔離しないため、外部通信を禁じた環境で実行する。条件の指定・モデルの読み込みは各実行ファイル側で行う。作業ディレクトリと HOME は試行ごとに空の一時領域になる。推論は同じ機材を使い、内部の計算量は別途記録する。

入力の `targets.json` は `id` と `outline` を持つオブジェクトの配列。座標は一辺 1 の正方形の左上を原点に右と下を正とする。課題は穴のない単純多角形で、同じ輪郭の重複を除く。各試行で全条件に同じ JSON を標準入力から渡す。次は通信形式の例。

```json
{"target":{"id":"sample","outline":[[0,0],[0.5,0],[0.5,1],[0,1]]},"trial":1,"seconds":30}
```

標準出力には折り順の JSON だけを返す。上限は 65536 バイト、1～24 手。`a` と `b` を通る直線で `p` 側の全層を折り返す。下へ入れる場合は `under` を true にする。

```json
{"steps":[{"a":[0.5,0],"b":[0.5,1],"p":[1,1]}]}
```

課題と試行番号の組ごとに先頭条件を交代させる。制限時間は一回の起動から応答・終了まで。採点時間は含めない。`records` に実行順、経過時間、入力ハッシュ、欠測や時間切れを残す。`identical_executables` は内容の同じ実行ファイルを示す。ハッシュが違っても内部のモデルや知識の差は証明できない。

採点は `packet_fold.simulate` で毎回やり直す。局所判定は出力した展開図の接続と内部頂点条件に限る。`local_pass_per_attempt` は全試行中で通過を確認できた割合。失敗と未判定、応答の欠測は内訳を分ける。輪郭 IoU は位置・向き・倍率を固定した共通面積と和集合面積の比。`mean_iou_scored` は採点できた試行、`mean_iou_paired` は全条件を採点できた組だけの平均。両方とも欠測を 0 点に置き換えない。比較時は `complete_blocks` と欠測の偏りを併記する。美しさ・独自性・実紙の折りやすさは未評価。

## 条件を伏せた人の評価

```sh
python3 scripts/trial_ratings.py prepare comparison.json --out survey
python3 scripts/trial_ratings.py summarize survey/key.json answers/*.json --out scores.json
```

`prepare` は採点できた案に無作為な符号を付け、順番を混ぜる。配るのは `survey/ballot.json` のコピーだけ。条件を復元する `survey/key.json` と元の比較結果は評価者に見せない。題材、紙の種類・寸法、作品の提示方法は条件間でそろえる。

評価者ごとに一意の仮名を `rater` に入れ、本人が評価したときだけ `human_confirmed` を true にする。`beauty` は造形の美しさ、`likeness` は題材らしさ、`originality` は独創性、`ease` は折りやすさ。1 を低い、5 を高いとする整数で記入し、判断できない項目は null のまま残す。`folded` は本人が実紙で折ったら true、折っていなければ false、無回答は null。`ease` は true の場合だけ記入できる。本人確認や実折りの事実は自己申告による。

回答は一人につき一ファイルで保存する。`summarize` は項目別に全回答の平均 `mean` と、同じ評価者・課題・試行で 4 条件がそろった組だけの平均 `paired_mean` を出す。案が得られなかった件数 `unavailable`、無回答 `unanswered`、折りやすさでの未実施 `not_folded` は分けて示す。完備組がなければ対応する平均は null になる。
