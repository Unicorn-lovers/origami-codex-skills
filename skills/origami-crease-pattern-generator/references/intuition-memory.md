# 経験を条件付きで再利用する

角度を時点別に記録し、別の紙で予測を更新する場合は [v12 の試行帳](touch.md) へ。従来の自由記述や計算例を角度の実測として取り込まない。

試行ごとに**変更前の予測**と**変更後の証拠**を別に残す。以前の成功が次にも使えるかは、紙、構造、制作段階、視点、履歴で変わる。作業プロジェクト内の同じ `evidence/intuition` を次回も検索する。新しいプロジェクトで使う場合も、持ち込んだ記録または指定された記録だけを読む。資料や試行を配布用 Skill に混ぜない。

## 既存の計算を再生する

スキルのルートから実行する。これは同梱データで挙動を確かめる例。実際の新規試行と再生例の保存先を分ける。

```sh
mkdir -p work/replay
python3 scripts/intuition_memory.py plan work/replay assets/examples/intuition-plan.json \
  --file assets/examples/fox-face/validated/ruff/candidate.cp
python3 scripts/intuition_reserve.py assets/examples/fox-face/validated/ruff \
  --back --protect nose --gap left_ear right_ear --svg work/replay/open.svg > work/replay/open.json
# trials の e19-f1 の gain と図を確認したうえで、同梱の再生用結果と照合
python3 scripts/intuition_memory.py finish work/replay/ruff-brow assets/examples/intuition-result.json \
  --file work/replay/open.json --file work/replay/open.svg
python3 scripts/creative_intuition.py '隠れた三角 額' --only memory \
  --memory work/replay --context assets/examples/intuition-plan.json
```

[実験計画](../assets/examples/intuition-plan.json)では、隠れた三角が開いたときの輪郭増分を事前に二つの区間で定義した。[計算結果の記述例](../assets/examples/intuition-result.json)は A を支持する一方、耳の谷を犠牲にし得るため `mixed` と評価した。この評価は設計上の判断。人の識別実験は行っていない。

## 実際の一手に合わせる

1. [検索](../scripts/creative_intuition.py)して採用する ID と、今回と合わない点を把握する。新しい [計画](../assets/examples/intuition-plan.json) に固有の `id` を付ける。過去の推奨を再現する場合も、今回の観測は自分で書く。
2. `context` には `stage` と `structure` が必要。必要な比較軸を追加する。紙種、寸法、厚さ、紙目、層数、接触、以前に開いた回数、照明、視点、試作者、手順の版を、単位を含む同じキーでそろえる。値は文字列、数値、不明なら null。**題材を変えて探す**場合は題材名の代わりに、自由端・折り返し・根元の共有・動く層の関係を構造として記す。機構が違う例を同一条件へ押し込まない。
3. `observation` に実際の兆候、`changed` に主変数、`hold` に動かさない箇所、`watch` に遠い部位や失いたくない隙間も書く。カード指定時は A/B と予測、試験、停止条件を転記する。文脈に合わないものを個別に上書きする。独自の案なら `card` を省き `alternatives` と `expect` を各二文の配列、`probe`、`stop` を文章で与える。
4. 数値で区別できる場合だけ `metric` に名前、単位、A と B の閉区間を記す。測定誤差が判定をまたぐなら結果を保留する。質的な場合は `metric` ごと省く。`plan` で試行ディレクトリを作る。変更前の証拠は `--file` を必要数指定する。結果ファイルがない計画は未実施扱い。
5. 実際の結果の出所 `basis` は `paper` 実紙、`visual` 写真・映像の観察、`calculation` 計算、`author_report` 作者による報告、`synthetic` 合成例。混在する資料のうち何に依拠したかを `source` に、時刻や測定箇所と共に書く。元データの出所と試験結果を混ぜない。実紙は [紙の記録](paper-feedback.md)、実演は [観察記録](../intuition-v8/references/observation.md) の ID・対象を引き継ぐ。実験の代わりに想像した観測を残さない。
6. 数値では `value` を同じ単位で入れる。欠測は null。区間から支持を判定する。質的なら `outcome` に supports_a、supports_b、supports_both、supports_neither、inconclusive の一つを理由とともに記録する。理由は `observation` に含める。紙や操作を同時に変えた場合など、`confound` に交絡要因を書くと支持判定は inconclusive になる。造形への影響 `effect` は improved、worse、unchanged、mixed、unknown から別に選び、`next` に次の一手を書く。予想外の変化 `unexpected` と別用途・不成立条件 `reuse` は一緒に残す。
7. `finish` は試行ディレクトリを指定。合成例以外は空でない資料ファイルを最低一つ添付する。計画・結果の再書き込みは拒否される。訂正は別の試行 ID で旧 ID と理由を明記する。ファイル本体は移さずファイル名と SHA-256 を記録する。元資料を保持し、採用時にハッシュと内容を再照合する。値の転記や出所の正しさは人またはエージェントが確認する。チェックサムは不整合検出用で、本人確認や記録時刻の証明にはならない。

## 以前の失敗から何を変えるか

`--context` は計画ファイルか条件オブジェクト。検索語は今回の兆候や、探したい転用先。結果は同じ入力条件 `matched`、明示的な相違 `contrast`、欠測 `incomplete`、合成 `synthetic` に分ける。条件を省くと比較できない。条件が一致しても、未記入の条件や異なる証拠種別は同一にならない。文字列は同じ表記にそろえる。

- 高関連例のうち改善だけが並ぶときは、枠が二つ以上あれば別の結果も一件残す。共通証拠、未実施、破損は警告を読む。件数を成功率と見なさない。
- 同じ操作で結果が逆なら、条件差のうちひとつを変えられる次の試験を立てる。例として「湿らせた区画だけ後から戻る」なら、紙種も寸法も違う成功例は対照として不十分。まず同じ紙の同じ履歴で、観察時点をそろえる。
- 実際に試せないときは、どの予測をどの観測で区別できるかまで返す。採用しなかった枝の `reuse` も次の検索に使う。検索で参照する記憶であり、モデルの重みや公開カードは書き換えない。
