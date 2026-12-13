# 設計段階・失敗原因から知識を選ぶ

| 状況 | タグ | 次に実行すること |
|---|---|---|
| 部位や胴体が不足 | tree,flap,allocation | 必要部位を再定義し木・面要求を比較 |
| 配置不能またはサイズ不足 | packing,circle,river | 木距離の厳密検査、配置再探索、面要求の独立評価 |
| 配置→CPの変換に失敗 | active,molecule,box,gadget | 対応する既存アルゴリズムか外部ツールを検討。未実装を明記 |
| 基準点が複雑 | geometry,axiom,angle22,reference | 代数的作図と基準点探索 |
| Orieditaの局所エラー | flat,vertex,blb,crimp | 頂点の扇形・山谷を調べ、局所条件を修正 |
| 層順が不成立 | global,layer,flat | 独立ソルバー・面対応・層拘束を調査 |
| カドが埋没 | layer,visibility,reverse,sink | 紙面の位置と層アクセスを確認 |
| 頭や脚の形が違う | feature,shaping,technique | 折り上がりを視認し、部位の数値と造形を修正 |
| 立体が成立しない | 3d,hinge,rigid,collision | 面等長性・閉路・衝突を分けて調べる |
| 厚い／開いてしまう | paper,thickness,lock | 材料と紙面の配分を見直し実紙試験 |
| 模様・繰り返し構造 | tessellation,twist,grid | タイルの境界、局所・全体整合性 |
| 研究の評価・比較 | research,validation,metrics | 事前定義した要件、独立評価、実行ログ |

`creative_knowledge.py`は検索器であって、設計の全自動判断器ではない。AIが題材に合う項目を選択し、元の計算・検証を実行すること。
