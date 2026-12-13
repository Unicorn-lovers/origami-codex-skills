# 新規創作クイックスタート

Python 3 と numpy/scipy が必要（`python3 -m pip install -r requirements-creative.txt`、仮想環境推奨）。既存の Node/Oriedita/DEFOX 要件は変えない。

```
python3 scripts/creative_design.py assets/examples/winged-rabbit-design.json work/layout.json --restarts 12
python3 scripts/creative_geometry.py accordion work/pleat.cp --pleats 5
python3 scripts/creative_geometry.py audit work/pleat.cp work/local.json
python3 -m unittest discover -s tests -p 'test_creative_design.py' -v
```

配置案からCPへは [設計規約](creative-design-principles.md) に従う。自動で翼のあるうさぎが完成するコマンドではない。外部ソルバー・MCPのスキーマ・ライブラリの可用性を確認し、実際のCPの全体検証と部位評価を繰り返す。DEFOXで工程を表現する場合は既存手順を維持。

MCPが利用可能な創作・設計変更では[実機直接作図規約](oriedita-direct-loop.md)が必須。CP一括インポートでの代用は禁止。

## v4追加
[計算エンジン](creative-engines-v4.md) に従って領域候補、実CP候補、3D姿勢を計算する。追加依存はShapely。

## v5追加
[数学的厳密性の規約](mathematical-rigor-v5.md)を必ず参照し、`creative_exact.py cp` で実際に保存した候補を再検査する。全追加テスト: `python3 -m unittest discover -s tests -p 'test_*creative*.py' -v`。
