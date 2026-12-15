# 創作折り紙の設計と試作

[origami-crease-pattern-generator](skills/origami-crease-pattern-generator/SKILL.md) は、題材を選ぶところから、折り途中の診断、紙面配分、展開図の編集、折り上がりの検証までを扱う Codex Skill です。紙の状態だけを相談することもできます。

## v13.1　紙の表裏と部位の配置を調べる

[表裏の色替えと折り順](skills/origami-crease-pattern-generator/references/paper-colors.md) では、舟、雪山、ペンギン、色鉛筆を一枚の両面紙で作る手順を追えます。一手だけ折る向きを変えたときの配色や、紙を裏返したときに見える色を比較できます。

[部位の順序と寸法から自動で設計する](skills/origami-crease-pattern-generator/references/comparison.md) と、二つの配置方法を同数の案で比較できます。クワガタムシ、ウミガメ、クモ、イモリの入力例を収録しました。前後の取り違えや根幅の違いを調べ、展開図だけから見つけた先端を照合します。

[一手の記録](skills/origami-crease-pattern-generator/assets/precedents/observe.html) では、紙に触れる前の予測と、抵抗や変形を受けて方針を変えた場面を記録できます。[制作記の比較](skills/origami-crease-pattern-generator/references/precedent.md) では同じ作者や題材群を除外し、判断に使う手掛かりを変えて再計算できます。

## v13　展開図を読み、人の判断と新しい設計を比べる

[八案の比較画面](skills/origami-crease-pattern-generator/assets/field/study.html) を保存してブラウザで開くと、クワガタムシの大顎やウミガメの鰭が一枚のどの部分から来たかを追えます。折り姿・積層数・前案との差を切り替え、各案の CP を保存できます。

|試したいこと|入口|
|---|---|
|複雑な展開図のどこが一組で働くか|[筋、面、帯、扇と紙端の対応](skills/origami-crease-pattern-generator/references/structure.md)|
|自然さと実物らしさの判断が分かれる理由|[同じ条件で二案を比べる評価票](skills/origami-crease-pattern-generator/references/aesthetic.md)|
|作家が試作の何を残し、何を諦めたか|[本人の制作記と、部位の関係を使った転用試験](skills/origami-crease-pattern-generator/references/precedent.md)|
|未知の形を複数の紙端から作る|[配置から山谷と層順を求め、別の構造と比べる](skills/origami-crease-pattern-generator/references/field.md)|

```sh
cd skills/origami-crease-pattern-generator
python3 scripts/structure.py assets/field/stag.cp --html work/map.html
python3 scripts/precedent.py case P07
python3 scripts/precedent.py check --by family
```

二題材では一枚の正方形から8か所と6か所の突出を別々に残し、各四案を平坦折りで検証しました。実紙の折順や人の識別率は未確認です。作家8名・12作品の18判断を事後的に照合したところ、題材群を丸ごと除いた条件での単独首位の一致が5件、最頻の変更が6件でした。未知題材への転用では、提案を検証するための問いと反例を併記します。

## v12　手応えと予測のずれから学ぶ

「4層の耳を入れると指先が滑る。どこで止まるのかを見分けて、隙間を残す表現も考えたい」と相談できます。どの指がどの面を支え、どの紙端が先に動くかを手掛かりに、[競合する原因と小試験](skills/origami-crease-pattern-generator/references/touch-probes.md) を選びます。

[ひと折りの観察帳](skills/origami-crease-pattern-generator/assets/templates/touch-sheet.html) はローカルで開く入力フォームです。[試行帳の使い方](skills/origami-crease-pattern-generator/references/touch.md) に従い、折る前の予測、保持中の観察、離した後の結果を分けて保存します。過去の誤差から補正を推定し、未経験の組み合わせや矛盾では数値を保留します。[学習と検算の条件](skills/origami-crease-pattern-generator/references/touch-learning.md)、[作家が素材に応じて設計を変えた例](skills/origami-crease-pattern-generator/references/touch-evidence.md)、[公開実験の計算例](skills/origami-crease-pattern-generator/references/touch-lab.md) を収録しています。

```bash
cd skills/origami-crease-pattern-generator
python3 -m pip install -r requirements-creative.txt
python3 scripts/touch_probe.py slip stall --policy fixed
python3 scripts/touch_demo.py work/touch-demo
```

`work/touch-demo/review.html` で、角度の予測・途中の兆候・結果・輪郭を比較できます。`branch/gallery.html` は指を離して開いた姿勢から発想を続けた例です。試行データは合成で、別画面の白板紙の公表値とは分けています。紙厚や摩擦の力学シミュレーション、実紙による有効性の検証は行っていません。

## v11　折り途中の形から題材を発見する

「何を作るかは決めずに、折る途中でしか見えない形を拾って。別の見方をすると次の一手も変わるか、同じ紙から試して」と頼めます。題材を固定したいときはそのまま伝えてください。

[変形から発想する手引き](skills/origami-crease-pattern-generator/references/discovery.md) では、仮の折り線を入れる、途中で止める、開き直す、新たに現れた面や空間に用途を与える、という過程を記録します。数値目標の候補は変形から自動で作ります。Codex は形の異なる読み方を考え、観察で崩せる条件を書き、どの操作を選ぶかを再計算します。[作家の試行錯誤と聞き取りの例](skills/origami-crease-pattern-generator/references/discovery-practice.md) も参照できます。

### 細長さを追う途中で、二つの波の間に注目した例

一辺150 mmの紙の二隅が、大小の三角になって同じ側に立ちました。二つの先を54 mmまで近づけても、ある向きからその間に見える背景の長さは、折り方によって約49.8 mmと0 mmに分かれます。距離と見え方の両方を調べると、細長さを優先した場合とは別の角度が選ばれます。

```bash
cd skills/origami-crease-pattern-generator
python3 -m pip install -r requirements-creative.txt
python3 scripts/discovery.py explore assets/examples/discovery.json --out work/first
python3 scripts/discovery.py study work/first/report.json --node n64
python3 scripts/discovery.py follow work/first/report.json assets/examples/discovery-reading.json --out work/waves
```

`work/waves/gallery.html` を開き、「新しい狙い」と「同じ間隔の別案」を選びます。紙をドラッグして視点を変え、「観察方向」に戻すと二点間の背景の長さを確認できます。折りの経路から変更前の形に戻れます。全候補と観察値は各回の `report.json` に残ります。再実行時は別の出力先を指定してください。

[厚さゼロの単軸回転](skills/origami-crease-pattern-generator/references/discovery-sheet.md) と [複数方向の投影](skills/origami-crease-pattern-generator/references/discovery-vision.md) による比較です。層順、途中の干渉、実紙の抵抗や保持、作品が人にどう見えるかは個別に確認が必要です。

## 紙から次の一手を考える

例えば「翼の付け根のひだを引くと胸の白帯が細くなる。余った紙を翼に回していい？」と聞いてください。ひだが胸を覆うのに使われている可能性と、胴を丸くするために必要な可能性を分け、どの点を支え、何が動いたら止めるかを提案します。写真から見えない層や指先の抵抗は未確認のまま扱います。

[判断の引き方](skills/origami-crease-pattern-generator/references/intuition-integration.md) に、[指と紙の動き](skills/origami-crease-pattern-generator/references/intuition-hand.md) 30件、見え方の違和感12件、偶然の形の転用と取捨選択12件を収録しました。これら54件は仮説です。[10名の作家の判断例18件](skills/origami-crease-pattern-generator/references/intuition-human.md) では、本人の記述と、そこから考えた未実施の試験を分けています。旧版の数学知識・診断・合成ケースも引き続き使えます。

|場面|使い方|
|---|---|
|姿勢と題材らしさを両立したい|[カマキリの作例](skills/origami-crease-pattern-generator/references/intuition-choices.md) は、前脚を別々に出すか、片側の輪郭にまとめて触角や視線に紙を回すかを比較します。|
|隠れた紙を使いたい|[キツネの作例](skills/origami-crease-pattern-generator/references/intuition-reserve.md) では、今の層順と展開図を照合し、一つの折り返しを開いたと仮定して輪郭の増減を測ります。|
|先端を少し動かしても、頬の位置は残したい|[折り位置と角度の比較](skills/origami-crease-pattern-generator/references/intuition-motion.md) では、主役の点と離れた点を同時に追い、どこを見れば二案を区別できるか予測します。|
|失敗した試作を次に生かしたい|[試行の記録と検索](skills/origami-crease-pattern-generator/references/intuition-memory.md) で事前予測を保存し、証拠と結果を後から結びます。材料・折り段階・構造の違う経験や反例も参照できます。|

![キツネの耳を固定して隠れた三角を開いたときの輪郭の予測](skills/origami-crease-pattern-generator/assets/examples/intuition-reserve.svg)

この例では、耳先の位置を保っても、両耳を結ぶ線上の背景が中央で二つに分かれます。冠のような突起を試すか、耳の間の空白を守るかで、採る操作が変わります。図は保存されたモデルからの投影です。開く経路や実紙での再現性は別に調べます。

### コマンドで試す

リポジトリ直下から次のように実行します。最後の計算には Shapely が必要です。作例の再生で元の展開図や Oriedita の作業画面は変わりません。

```bash
cd skills/origami-crease-pattern-generator
python3 scripts/creative_intuition.py '胸 翼 余り ひだ' --limit 2
python3 scripts/creative_intuition.py '耳 厚い 前足' --only reports --limit 2
python3 scripts/intuition_choices.py assets/examples/intuition-choices.json --brief
python3 scripts/intuition_motion.py assets/examples/intuition-motion.json --brief
python3 scripts/intuition_reserve.py assets/examples/fox-face/validated/ruff \
  --back --protect nose --gap left_ear right_ear
```

## 展開図の設計と検証

題材の特徴とフラップ構成を計画し、Oriedita互換の `.cp` を生成・編集して、必要な深さまで検証します。

動物・生物の創作では、題材の特徴抽出、複数の領域配置案、比率の決め方、紙と構造の相互作用、実紙試作、再現性までを扱います。

基本形のカドが足りないときや、閉じると内側に埋もれるときの[展開図の修正方法](skills/origami-crease-pattern-generator/references/design-revisions.md)を収録しています。[繰り返し構造の設計](skills/origami-crease-pattern-generator/references/repeating-structures.md)では、ひねり模様の接続、器の断面から求める蛇腹の寸法、ユニットの差し込みと配色を扱います。

「羽の生えた猫」を既存の原図から作りたい場合は、[手元の展開図ライブラリ](skills/origami-crease-pattern-generator/references/pattern-library.md)から猫の原図を検索します。編集できるCP・FOLDと書籍の該当ページを引き、元の折り上がりを確認してから両翼を加えた候補をOrieditaで検証します。元図のファイルは各自の端末で登録できます。

条件に合う元図がないときは、鶴・カエル・魚・正方・風船・座布団・凧・風車の8基本形を比較し、頭や脚、尾に使う紙の位置と重なりを調べます。候補を選ぶと、角を開く、向きを変える、二つの先端に分けるといった操作を展開図に反映し、Orieditaで折り上がりを検証できます。

座布団の基本形から二つの耳と尾を作る[設計例](skills/origami-crease-pattern-generator/assets/examples/two-ear-study.json)、[改造手順](skills/origami-crease-pattern-generator/references/base-adaptation.md)、[各基本形の折り方](skills/origami-crease-pattern-generator/references/base-fold-sequences.md)を収録しています。

正方形一枚で作るキツネの顔では、耳の間隔と額の折り方を変えた4案を比較しました。採用した案は、紙の裏色が左右の頬に出ます。[4案の折り上がり](skills/origami-crease-pattern-generator/assets/examples/fox-face/paper.svg)・[採用案の折り図](skills/origami-crease-pattern-generator/assets/examples/fox-face/fold-guide.svg)・[作り方と比較結果](skills/origami-crease-pattern-generator/references/fox-face-study.md)

通常は1件の展開図を扱うStandardモードを使います。次の要求がある場合だけ、同じスキル内のProductionモードへ進みます。

- 複数候補の探索とバッチ評価
- 再現可能な検証記録
- DEFOX用の折り工程
- 紙厚予算と実紙向けの評価

## Install

必要なスキルフォルダをCodexの個人スキルディレクトリへコピーします。

```bash
git clone https://github.com/Unicorn-lovers/origami-codex-skills.git
cp -R origami-codex-skills/skills/origami-crease-pattern-generator ~/.codex/skills/
```

Codexを再起動すると、`$origami-crease-pattern-generator` として利用できます。

旧版の `$origami-crease-pattern-production` をインストール済みの場合は、統合後に `~/.codex/skills/origami-crease-pattern-production` を削除してからCodexを再起動してください。

## Requirements

- Python 3.10 以上。創作設計や層図の計算にはスキルのルートで `python3 -m pip install -r requirements-creative.txt` を実行。画像入力には Pillow も必要です。
- Node.js
- Orieditaのビルド済みJAR、または利用可能なOriedita MCP
- Productionモードの追加検証を使う場合は、各リファレンスに記載された外部検証器

Oriedita JARが自動検出されない場合は、`ORIEDITA_JAR` に絶対パスを設定します。

## Validation policy

各スキルは、構文妥当性、局所平坦折り可能性、計算されたレイヤー状態、題材との視覚的一致、実際の折りやすさを別々の主張として扱います。Orieditaで計算が完了しただけでは、題材への一致や実紙での折り工程まで証明されたことにはしません。
