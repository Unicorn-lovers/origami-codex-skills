# Origami Intuition v7 — 創作折り紙の判断知識拡張

既存 v6 用の追加skill。`SKILL.md`を入口とし、`scripts/retrieve.py`で該当するケースを検索する。Python 3標準ライブラリだけで動く。

## 導入
ZIPを展開し、利用中のAgent Skillsの配置場所に `origami-intuition-v7` フォルダを置く（既存v6の上書きは不要）。Codexに `SKILL.md` の手順を使うよう指定する。Orieditaなどの実ツールは既存の接続を利用する。本パッケージ単体はCPソルバを実装していない。

```sh
python scripts/retrieve.py '金魚 尾柄 太い 層数' --limit 5
python scripts/retrieve.py '紙が閉じない 頂点' --category collapse --json
python scripts/build.py
```

## 文字数とデータ品質
`manifest.json` が実測値。ケース本文は空白除去後に50万文字以上。100個の基本判断×120個の場面テンプレート（分類別に組合せ、一部適用外を除外）から展開した合成ケースで、繰り返しの文型と同じ判断の場面別再利用を含む。独立した50万文字の人間観察記録ではない。動画は候補の説明を確認したのみで、観測済み動画イベントは0件。既存v6は未取得のため完全な統合済みSkillではない。ケースの実証は未実施である。

実験や発表では合成ケース数・基本判断数・実観測数・実証済み数を区別すること。動画の実観測を増やす方法は `references/observation-protocol.md` を参照。
