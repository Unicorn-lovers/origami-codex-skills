"""Write only reproducible, condition-specific suggestions from practice."""

from practice_learning import rotate

DIRECTION = ("右", "右下", "下", "左下", "左", "左上", "上", "右上")
EFFECT = {"compactness": "円形度", "reverse": "裏色の面積比", "area": "投影面積"}


def _explain(move):
    d, depth, under = move
    side = "奥" if under else "手前"
    return f"{DIRECTION[d]}端から全幅の {depth}/8 を{side}へ"


def _steps(steps):
    return " → ".join(_explain(move) for move in steps)


def suggestions(memory):
    text = [
        "# 別の途中形で試せた折り方",
        "",
        "一辺 1 の正方形から始め、紙の向きは固定する。その時点の輪郭を指定方向に測り、端から指定した割合だけ戻った位置で、その方向と直角に全層を折る。計算上の候補で、実紙での再現性と新規性は未確認。",
        "",
    ]
    for t in memory["techniques"]:
        if not t["active"]:
            continue
        op = "増やす" if t["sign"] > 0 else "減らす"
        checks = t["checks"]
        valid = [trial for trial in checks if "gain" in trial]
        case = max(valid, key=lambda trial: trial["gain"])
        prefix = case["prefix"]
        moves = rotate(t["motif"], 2 * (prefix[-1][0] // 2))
        info = "、".join(f"{x:.3f}" for x in case["controls"])
        text.extend(
            [
                f"## {EFFECT[t['metric']]}を{op}候補",
                "",
                "- 準備　" + _steps(prefix),
                "- 試す二手　" + _steps(moves),
                f"- 同じ途中形で未操作、一手目だけ、二手目だけ、二手目を直角に回した対照は順に {info}。二手を続けると {case['observed']:.3f}。最多層数の増減は {case['extra_layers']:+d}。",
                f"- 別の途中形 {len(checks)} 件中 {t['wins']} 件で、全対照より狙う方向へ 0.01 を超えて変化。未解決は {len(checks) - len(valid)} 件。",
            ]
        )
        worst = min(valid, key=lambda trial: trial["gain"])
        if worst["gain"] <= 0.01:
            text.append(
                f"- 利点を確認できなかった準備例　{_steps(worst['prefix'])}。試す二手は {_steps(rotate(t['motif'], 2 * (worst['prefix'][-1][0] // 2)))}。"
            )
        text.append("")
    if len(text) == 4:
        text.append("対照と比較できた途中形が少ないか、採用基準を満たす候補がない。")
    return "\n".join(text) + "\n"
