# 手応えから次の予測と見立てを変える

計算が示すのは「仮定した軸で、指定したところまで回せたらどう見えるか」。実紙では、そこまで送れるか、指が離れても残るか、しばらく後にどこへ落ち着くかで判断が変わる。この三つの差を次の紙へ持ち越す。

**入口**　[感触だけの相談](touch-probes.md)　[記録を始める](#実紙や映像を記録する)　[合成例の再生](#合成例で一巡する)　[計算と適用限界](touch-learning.md)　[作者の例](touch-evidence.md)　[論文の検算](touch-lab.md)

## 感触を手掛かりにする

「硬かったので折り線をずらした」で済ませず、折り手の指、直接押された紙、離れた縁を別々に追う。発話はそのままの意味を保ち、推論は仮説だと明記する。力の数値や裏面の挙動は映像だけでは補わない。

|気付いた順序|まず比べること|修正案と、残す案|
|---|---|---|
|押す指だけが先を越え、紙端がついて来ない|指腹の縁と表の目印、表と下層の目印を同じこまで見る。下層まで同時に動いたか。|持ち替えで送りを回復する。ずれで現れる裏色を縁取りに使うなら、放した後の幅も調べる。|
|ほとんど閉じた所で硬さが急に増す|束の先と入口を横から見直す。先が段に当たる前に入口の幅が減ったなら、閉じる順も疑う。|束を減らす案と、段差の陰を残す案。後の差し込みが通る幅を使い切らないか。|
|指を動かす前に折り筋が勝手に決まる感じがする|古い筋が先に動くか、支点の際が先に曲がるか。未使用の別紙で同じ姿を作れるか。|古い線を使わずやり直す案と、戻り先の違いを二つの姿勢に使う案。次回も同じ履歴を作れるか。|
|指を外す瞬間だけ隙間が開く|最後に離した指、端の移動、影の消失を別に記す。見ていた方角を保ち、指そのものの遮蔽と区別。|支えを移す案と、離す動作を演出にする案。静置展示が必須なら後者は別案。|
|抵抗が抜けた直後に遠い部位が動く|押した点と二つ先の端が同じ向きに動くか、どこを境に追従が切れるか。急な変化ならそこで止める。|先に張りを解く案と、遠い二部位が同時に動く構造として残す案。連動をほどくと失われる輪郭も控える。|

これらは検証を始めるための仮説。指に滑りが伝わる条件は、接触面や皮膚の変形にも左右される。[部分滑りの知覚実験](https://pmc.ncbi.nlm.nih.gov/articles/PMC5935679/) と [指腹の変形と神経応答の実験](https://pmc.ncbi.nlm.nih.gov/articles/PMC8169108/) は透明な板を使っている。折り紙へ数値を移さず、「滑った感覚がないので紙は動いていない」と決めずに二点を追う。

**試験を選ぶ。** スキル直下で以下を実行する。2行目は指と表紙がずれたと実際に確認できた場合だけ使う。`next.predictions` で機構によって動きの違う目印を先に指定する。結果を見てから予測を差し替えない。

```sh
python3 scripts/touch_probe.py slip stall --policy fixed
python3 scripts/touch_probe.py slip stall --policy fixed --observed interfaces=skin
python3 scripts/touch_probe.py resistance stall --blocked touch
```

停止条件がある場合は中止。観察できない結果は `unknown`。指を離す、筋をなぞり直す、逆に折る作業自体が履歴を変え得る。次の操作を加える前に残す形を選び、対照にはできる限り別紙を使う。

## 実紙や映像を記録する

[ひと折りの観察帳](../assets/templates/touch-sheet.html) をブラウザーで開けば、その段階の入力を JSON として保存できる。端末内で完結し、自動保存されない。紙を持ちながら入力を強いると、保持時間や握り方が変わる。同席者による記録、前もって固定したカメラ、短い音声メモを使う。手を離した後にしか書けない場合、途中の予測は飛ばす。記録済み動画の再生は、先をまだ見ていない時点で止め、観測するこまを先に決め、再生による検証と明記する。

試行帳の保存先はプロジェクトの非公開フォルダ。スキルの配布物、他人の映像や未発表の作品と混ぜない。別の紙にも生かしたいときは、同じ帳面か、指定された試行だけをまとめた帳面を使う。素材の実測、映像だけの判定、合成例の三系統を分ける。

```sh
SKILL="$HOME/.codex/skills/origami-crease-pattern-generator"
python3 "$SKILL/scripts/touch.py" predict touch-memory plan.json
python3 "$SKILL/scripts/touch.py" plan touch-memory plan.json
```

- `predict` は読み取りだけ。`plan` で計画とその時点の予測を固定する。`id` は試行ごとに新しくし、同じ一枚を折り直した場合は `specimen` を変えない。紙の個体名と銘柄は別。
- 予定した向きが正。**動かす直前を0度**として相対回転量をすべて同じ符号で測る。90度曲げた紙を150度まで曲げるなら `start_deg=90`、`turn_deg=60`。解放後に曲げ角130度なら記録値は40度。正面の写真から、傾いた軸の真の二面角を勝手に決めない。角度を読めない動きは [小試験](touch-probes.md) と [従来の定性記録](intuition-memory.md) で扱う。
- `resolution_deg` は見分けられる最小の角度差を保守的に。目印、どの面を動かし、どこを支え、いつを解放とするかを決める。握ったままの時間と解放後の読取時刻を区別する。最終状態をまだ見ていない間に次のコマンドを実行できるときだけ途中予測を残す。

```sh
python3 "$SKILL/scripts/touch.py" sense touch-memory/ID sense.json --file hold-note.txt
python3 "$SKILL/scripts/touch.py" finish touch-memory/ID result.json --file release-note.txt
python3 "$SKILL/scripts/touch.py" view touch-memory/ID --out review.html
python3 "$SKILL/scripts/touch.py" audit touch-memory
```

`ID` は計画の `id` に置換。実紙・映像の `--file` はその段階の観察メモ、計測表、映像など。元ファイルを保持する。写真や動画だけなら `basis=visual`。触感は本人の観察に基づく `paper` で折り手の仮名 `observer` を記す。`sense` を省いた場合のみ `result.json` で `held_deg` を入れられる。結果を知った後の感触で途中予測をさかのぼって作らない。

- `sense` は保持中の観測だけから解放後の予測を計算する。合う経験がなければ補正を保留。過去の別題材から `analogies` を引く場合も、持ち越すのは見分け方。原因や角度の一致は再試験が必要。
- `finish` は手の下で届かなかった分、離した直後、そこから静置後までの変化と、各段階での予測誤差を別に出す。測らなかった角度は null。初めから軸が違うなら `off_axis`。中断は `stopped`、数値がなければ `unmeasured`。意図した条件と違った場合は `confound` に残す。改善・悪化と予測の正しさは別。
- `view` は完了した一試行をローカル HTML で表示する。`audit` では予測を出せた件数、誤差と、補正を保留した件数を一緒に見る。効果が落ちたら紙目、層、観測者、記録手順、折り癖のどれが変わったかを確認する。[学習条件と限界](touch-learning.md) を参照。

## 変形を v11 の探索へ返す

一つの軸と動く束を同定できる場合だけ、上記の `plan` の代わりに次の形を使う。`NODE` は [探索](discovery.md) の一手の終点で、紙を動かす直前はその親。入力角はこの一手の回転量の絶対値。方針は一致させる。同じ軸・同じ目印・同じ支持条件かは手元で確かめる。

```sh
python3 "$SKILL/scripts/touch.py" plan touch-memory plan.json --report study/report.json --node NODE
# その後、必要なら sense、実施後に finish
python3 "$SKILL/scripts/touch.py" view touch-memory/ID --report study/report.json --out comparison.html
python3 "$SKILL/scripts/touch.py" echo touch-memory/ID study/report.json --out projected
```

`projected/echo.json` の `ideal`、`projections`、`tests` を見る。対象段階の投影があり、制約違反がない場合、別の新しい出力先で `echo` に `--branch from_reading --phase later_deg` を加えると、戻った角度から候補を作り直す。`branch/gallery.html` の形に用途を与え、自由創作なら [見立てを再考する](discovery.md) 手順に戻る。未実施の予測を調べる場合の `--branch before`、保持中からの `--branch during` は仮説。新しい軸への移行、面の曲がり、ねじれ、紙の横滑りを回転角だけに押し込まない。

## 合成例で一巡する

スキル直下で `requirements-creative.txt` の依存を導入して実行。実紙の記録は一切使わない。実行先には新しいフォルダを指定する。

```sh
python3 scripts/touch_demo.py work/touch-demo
python3 scripts/touch.py audit work/touch-demo/synthetic
python3 scripts/touch_lab.py
```

[計画](../assets/examples/touch/plan.json)・[途中](../assets/examples/touch/sense.json)・[結果](../assets/examples/touch/result.json) は挙動を試すための仮想入力。作った18件の例には、紙厚と回転量の異なる組で、同じ角度まで届いても「動き出しが遅い」と「抵抗が増えて止まる」で戻りが違うという条件を人為的に置いた。

- `review.html` は未使用の仮想銘柄での比較。初めに狙った約61度の回転は、保持中54度、離した直後47度、10秒後43度という設定。操作前に約45.5度、保持時の兆候を加えると約43.0度と予測する。生成規則に依存する結果で、実紙での精度を示さない。
- `start/gallery.html` では顎の両端を25 mmまで寄せる。戻りを仮定すると約40 mmまで開く。「かみ合う直前」を守るなら、別紙でどこまで角度を調整できるか比較する。「声を出す前の口」という別案なら、目標から外れた開きを残す。`branch/gallery.html` はその姿から再び探索したもの。題材らしさはまだ確認できていない。
- 実測値を使う別の検算は [公開実験の再計算](touch-lab.md) を読む。作者が素材の扱いを変えた事例は [制作記録](touch-evidence.md) にある。各資料で何を裏付けられるかを分ける。
