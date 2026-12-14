"""Plan contrasts on a paper prototype. No physics solver, measurements, or trial results."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from itertools import combinations

SIGNS = {
    "resistance": ("felt", "指にかかる抵抗が増えた"),
    "slip": ("felt", "指にずれを感じた。滑った面は未同定"),
    "snap": ("felt", "指にかかる力が急に抜けた"),
    "stall": ("seen", "送っている途中で縁が止まる"),
    "drift": ("seen", "目印が横へそれる"),
    "rebound": ("seen", "離すと開く"),
    "bulge": ("seen", "一部が盛り上がる"),
    "lag": ("seen", "動き出しが遅れる"),
    "coupled": ("seen", "離れた部分も動く"),
    "old_line": ("seen", "既存の筋で曲がり始める"),
    "unknown": ("unknown", "判読できない区間がある"),
    "unsafe": ("stop", "損傷のおそれ、復元不能または必須条件への侵入"),
}


@dataclass(frozen=True)
class Mechanism:
    signs: str
    hypothesis: str
    use: str
    cost: str
    check: str


# Competing explanations. A sign can have several origins, even during one stroke.
M = {
    "finger_slip": Mechanism(
        "slip drift stall lag",
        "指と表の紙の間の摩擦で支えきれず、送りが逃げる",
        "持ち替えで止まった二つの位置を、同じ縁の開閉二姿にする",
        "手を放せば位置が決まらない",
        "指を外した二姿でも先と根元の距離が違うか",
    ),
    "layer_slip": Mechanism(
        "slip snap drift coupled lag resistance stall",
        "紙同士の摩擦で一度連れ動いた後、層間でずれる",
        "ずれて初めて出る裏色を細い縁取りにする",
        "覆いの掛かりが減る",
        "往復後も色の幅と覆い代を両立できるか",
    ),
    "pinch": Mechanism(
        "resistance stall bulge lag coupled",
        "支える指が可動層まで挟んでいる",
        "挟む間だけ止まる縁を折順の仮止めに使う",
        "手を離すと順番が崩れる",
        "もう一方の手で次の面を取れるか",
    ),
    "axis": Mechanism(
        "slip drift bulge old_line coupled rebound",
        "支点の際が意図しない曲げ軸になる",
        "指の際に現れる弧を、浅い稜の候補として写し取る",
        "保持だけで作った丸みかもしれない",
        "指を離した姿で弧の両端と高さを追えるか",
    ),
    "stack": Mechanism(
        "resistance stall bulge rebound",
        "層の束が段に当たり、厚みの逃げが尽きる",
        "閉じ残る幅を二枚の面の間の陰にする",
        "面が厚くなり次の差し込み幅が減る",
        "影を保ったまま次の縁が通るか",
    ),
    "trap": Mechanism(
        "resistance snap stall lag coupled bulge",
        "先が別の縁の下に捕まる",
        "捕まる直前に残る小窓で奥の色を切り取る",
        "先の出し入れに必要な道を塞ぐ",
        "窓を保って先の退路を目でたどれるか",
    ),
    "timing": Mechanism(
        "resistance snap stall lag bulge coupled",
        "先が通る前に別の口を閉じ始めている",
        "口が閉じる直前の二段の輪郭を最終姿の候補にする",
        "次の面が固定できなくなる",
        "先を通してからも二段を残せるか",
    ),
    "neighbor": Mechanism(
        "drift snap old_line rebound resistance bulge",
        "予定線の隣の筋へ曲げが移る",
        "主線と隣の筋の間を細い面として立て、二重の稜にする",
        "主面の見付け幅を使う",
        "隣を起こしても主面の端が隠れないか",
    ),
    "memory": Mechanism(
        "old_line drift rebound snap bulge",
        "以前に曲げた線へ戻る癖が効く",
        "戻る稜を輪郭に沿うもう一本の線として残す",
        "新しい輪郭の角度を奪う",
        "前の折りまで含めた別試作で線の位置を再現できるか",
    ),
    "spring": Mechanism(
        "resistance rebound bulge",
        "曲げた面が解放とともに開き返す",
        "開き返した隙間を、光が抜ける口にする",
        "時間とともに口幅が変わるかもしれない",
        "離した直後と置いた後で最小幅が保てるか",
    ),
    "slack": Mechanism(
        "lag coupled resistance stall",
        "二点を結ぶ帯のたるみが尽きる",
        "片方だけ動く区間と二つが揃う区間で二拍の動作を作る",
        "後半は両端を独立に開けない",
        "戻りでも同じ谷の深さで片側が止まるか",
    ),
}


@dataclass(frozen=True)
class Probe:
    mode: str
    needs: str
    hold: str
    action: str
    watch: str
    stop: str
    # A visible outcome can agree with several mechanisms, or have no prediction
    # for an alternative. Neither case distinguishes that pair.
    outcomes: dict[str, tuple[str, str]]


PROBES = {
    "interfaces": Probe(
        "observe",
        "sequence edges pad",
        "胴の二点を揃えた同じ視点",
        "撮影済みの送り始めを、先のずれが出る所まで一こまずつ見る",
        "指腹の目印 F、上の紙端 U、下の紙端 V、先 T の相対位置",
        "指腹の変形と移動が見分けられない、または面が奥へ回る",
        {
            "skin": ("F と U がずれ、U と V は揃う", "finger_slip"),
            "paper": ("F と U は揃い、U と V がずれる", "layer_slip"),
            "pivot": ("三点は揃うが指の際から T が弧を描く", "axis"),
        },
    ),
    "mouth": Probe(
        "observe",
        "sequence edges mouth",
        "口の両端が同時に見える斜めの視点",
        "止まる直前までの記録で、入口と先のどちらが先に止まるか追う",
        "束の断面、先と口の縁の前後、谷の底",
        "紙端と折り縁を識別できない、または接触部が隠れる",
        {
            "step": ("先は外に残り束の広い面が段に沿って止まる", "stack"),
            "hook": ("口は開いたまま先だけが縁の下を回って止まる", "trap"),
            "early": ("先が入口に来る前に口の両端が寄る", "timing"),
            "taut": ("入口には隙間が残り、奥の谷が伸び切る所で止まる", "slack"),
        },
    ),
    "ridge": Probe(
        "observe",
        "sequence lines pad",
        "既存の筋と予定線の両端、胴の向き",
        "記録を曲がり始めの直前で止め、最初の曲がりの両端を次のこまと比べる",
        "予定線・隣の旧線・指の際が離れて見える所",
        "線が投影で重なる、または折る前の筋の位置が不明",
        {
            "line": ("旧線に沿って端から角度が付く", "neighbor memory"),
            "hand": ("旧線を横切り指の際に沿って曲がる", "axis"),
            "bow": ("一本の筋によらず面全体がしなり、解放時に広く戻る", "spring"),
        },
    ),
    "onset": Probe(
        "observe",
        "sequence remote edges",
        "胴の二点と遠い先を同時に追える画角",
        "記録で遠い先が動き始める一こま前に戻り、間の帯を追う",
        "谷の深さ、重なった二縁のずれ、覆いと先の位置",
        "遠い先の動き出しを挟むこまが欠けている",
        {
            "straight": ("谷の底が伸び切る所で遠い先が動く", "slack"),
            "ride": ("谷を残し二縁が一緒に動き、ずれ始めると遠い先が止まる", "layer_slip"),
            "cover": ("覆いが先を巻き込み遠い先まで運ぶ", "trap"),
            "tilt": ("胴ごと指の際で傾き、胴と先の角は一定", "axis"),
        },
    ),
    "unpin": Probe(
        "release",
        "pad edges support mouth",
        "裏の支え、胴の向き、送り手の位置",
        "送りを止め、支える親指を帯側へわずかに転がし可動層だけから離す",
        "親指の外の谷口と、上下二枚の端、送り手の指腹",
        "支えた帯が動く、先が引き込まれる、または別の指に力が移る",
        {
            "free": ("親指から離れた所から谷口が閉じ、二縁のずれはない", "pinch"),
            "shear": ("谷口が閉じる前に二縁のずれが走る", "layer_slip"),
            "slide": ("送り手に対し二枚が一緒に滑る", "finger_slip"),
        },
    ),
    "unload": Probe(
        "release",
        "support lines",
        "根元の二点と胴の向き、離す前の開き",
        "根元を残し、曲げを与えている指だけを面に垂直に浮かせる",
        "解放直後と静置後の曲率、旧線の角度、裏当てとの位置",
        "根元まで動く、または自重で全体が倒れる",
        {
            "wide": ("広い面が連続して開き、旧線の角度は変わらない", "spring"),
            "crease": ("旧線の角度が先に戻り、先が続く", "neighbor memory"),
            "local": ("指が離れた箇所の隆起だけが消える", "axis"),
            "shelf": ("段の縁で止まり、その先だけが開く", "stack"),
        },
    ),
    "support": Probe(
        "reset",
        "support lines pad",
        "表の指、予定線の両端、送りの開始位置",
        "同じ出発姿勢で裏当てだけを筋と平行に隣へ置き直し、曲がり始めまで比べる",
        "最初の曲がりと、裏当て・旧線・段の縁との距離",
        "支え直す間にたるみや表の指まで移る",
        {
            "follows": ("曲がり始めが裏当てと共に移る", "axis"),
            "stays": ("裏当てから離れても同じ旧線が立つ", "neighbor memory"),
            "step": ("旧線を離れ、段上の同じ場所で持ち上がる", "stack"),
            "opens": ("挟まれていた側だけが自由に動き始める", "pinch"),
        },
    ),
    "order": Probe(
        "reset",
        "mouth edges pad",
        "先の経路、根元を支える指、口の初期幅、送りの上限",
        "口を閉じ始める時点だけを遅らせ、先を前回止まった位置の手前まで送る",
        "先の退路、束と段の隙間、口の側縁、支える指の際",
        "先が縁の裏へ入る直前、段に触れる直前、または抵抗が増す前",
        {
            "clear": ("前に狭まった入口が空き、先の前後に隙間が残る", "timing"),
            "catch": ("入口を開けても先が側縁の裏へ向く", "trap"),
            "full": ("退路はあるが束と段の間隔だけが尽きかける", "stack"),
            "pin": ("入口は開くが支えの際で片壁だけが止まり、その手前が膨らむ", "pinch"),
        },
    ),
    "history": Probe(
        "copies",
        "twins lines",
        "紙、層順、支え、初期角を揃えた比較用の別紙二枚",
        "隣の線を先に使った試作と使わなかった試作で、曲がり始めだけ比べる",
        "原紙の同じ二点を結ぶ線と、実際に先に動く線",
        "同じ途中形まで来られない、他の折り履歴も違う、または新線が付きそう",
        {
            "trained": ("先に使った試作だけが旧線へ戻る", "memory"),
            "both": ("どちらも同じ隣の位置で先に曲がる", "neighbor"),
        },
    ),
}

MODES = ("observe", "release", "reset", "copies")
BLOCKS = {
    "sequence": "動き始めの映像がない",
    "edges": "二枚の紙端が見分けられない",
    "pad": "指の位置を追えない",
    "mouth": "口や先の退路が見えない",
    "lines": "筋の位置が不明",
    "remote": "離れた点が見えない",
    "support": "支えを変えられない",
    "twins": "履歴だけが違う比較用の二枚がない",
    "touch": "現物を操作しない",
    "reset": "出発状態を再現できない",
}
EXITS = {
    "unknown": "見えない、または対照が崩れた。支持も反証もしない",
    "other": "比較できたが予測外。観察点か仮説を立て直す",
    "changed": "戻しても初期の層・角度・筋に戻らない。同じ紙での比較を中止",
    "unsafe": "傷みや必須条件への侵入のおそれ。中止",
}
STOP = "新しい筋、白化、急な抵抗、保護した点の動きが出る前に止める。無理に戻さない。"


def _keys(values, known, kind):
    if not isinstance(values, (list, tuple)) or any(
        not isinstance(k, str) or k not in known for k in values
    ):
        raise ValueError(f"invalid {kind} (see --list)")
    return set(values)


def _contrasts(probe, active):
    outcomes = {}
    for code, (description, mechanisms) in probe.outcomes.items():
        group = sorted(active.intersection(mechanisms.split()))
        if group:
            outcomes[code] = {"see": description, "compatible": group}
    return outcomes


def _read(history, active):
    if not isinstance(history, (list, tuple)):
        raise TypeError("expected a list of probe=outcome strings")
    records = {}
    for index, entry in enumerate(history):
        if not isinstance(entry, str):
            raise TypeError("expected probe=outcome")
        name, _, value = entry.partition("=")
        if name not in PROBES or name in records:
            raise ValueError("unknown or repeated probe")
        codes = value.split("+")
        outcomes = _contrasts(PROBES[name], active)
        groups = [p["compatible"] for p in outcomes.values()]
        if len(groups) < 2:
            raise ValueError("probe has no contrast for these signs")
        if value in EXITS:
            fits = set()
        elif len(set(codes)) == len(codes) and all(code in outcomes for code in codes):
            fits = {m for code in codes for m in outcomes[code]["compatible"]}
        else:
            raise ValueError("unknown or duplicate outcome for this contrast")
        records[name] = {
            "outcomes": codes,
            "compatible": sorted(fits),
            "weaker_as_sole_cause": sorted(set().union(*groups) - fits) if fits else [],
        }
        if value in ("changed", "unsafe", "other") and index + 1 < len(history):
            raise ValueError("start a new comparison after a stop or unpredicted result")
    return records


def _rank(matches, records, blocked):
    # Compare only explanations competing for at least one of the same signs.
    # No prediction for an explanation = abstain, never a negative observation.
    supported = {m for r in records.values() for m in r["compatible"]}
    split = {
        tuple(sorted((a, b)))
        for r in records.values()
        for a in r["compatible"]
        for b in r["weaker_as_sole_cause"]
    }
    pairs = {
        (a, b): matches[a] & matches[b]
        for a, b in combinations(sorted(matches), 2)
        if matches[a] & matches[b] and (a, b) not in split
    }
    plans, excluded = [], {}
    for name, probe in PROBES.items():
        if name in records:
            continue
        outcomes = _contrasts(probe, set(matches))
        group = {m: label for label, row in outcomes.items() for m in row["compatible"]}
        cuts = [(a, b) for a, b in pairs if a in group and b in group and group[a] != group[b]]
        if not cuts:
            continue
        needs = set(probe.needs.split())
        if probe.mode != "observe":
            needs.add("touch")
        if probe.mode == "reset":
            needs.add("reset")
        if needs & blocked:
            excluded[name] = sorted(needs & blocked)
            continue
        counts = {
            "follow_up": sum(a in supported or b in supported for a, b in cuts),
            "shared_signs": max(len(pairs[p]) for p in cuts),
            "coverage": len(set().union(*(pairs[p] for p in cuts))),
            "pairs": len(cuts),
        }
        plans.append(
            {
                "id": name,
                "mode": probe.mode,
                "counts": counts,
                "needs": sorted(needs),
                "separates": [list(p) for p in cuts],
                "predictions": outcomes,
            }
        )

    def order(row):
        c = row["counts"]
        effort = MODES.index(row["mode"])
        return (-c["follow_up"], -c["shared_signs"], -c["coverage"], effort, -c["pairs"], row["id"])

    return sorted(plans, key=order), excluded


def suggest(signs: list[str], *, policy="free", blocked=(), history=(), brief=None) -> dict:
    """Return a conditional plan. Inputs are reports, not inferred forces or probabilities."""
    requested = _keys(signs, SIGNS, "sign")
    unavailable = _keys(blocked, BLOCKS, "block")
    if policy not in ("free", "fixed") or (brief is not None and not isinstance(brief, str)):
        raise ValueError("expected free or fixed and an optional text brief")
    matches = {k: requested.intersection(m.signs.split()) for k, m in M.items()}
    matches = {k: cues for k, cues in matches.items() if cues}
    records = _read(history, set(matches))
    exits = {code for r in records.values() for code in r["outcomes"] if code in EXITS}
    result = {
        "status": "not_run",
        "policy": policy,
        "brief": brief,
        "signs": sorted(requested),
        "evidence": {
            kind: sorted(k for k in requested if SIGNS[k][0] == kind)
            for kind in ("felt", "seen", "unknown", "stop")
        },
        "reported": records,
        "mechanisms": [],
        "next": None,
        "ranked": [],
        "excluded": {},
        "ideas": [],
        "stop": STOP,
        "guard": "題材と必須条件を維持し、転用は別案に隔離。"
        if policy == "fixed"
        else "出発姿勢を残し、何もしない案とも比較。",
    }
    if "unsafe" in requested or exits.intersection({"unsafe", "changed"}):
        return result | {"decision": "stop", "reason": "同じ紙で続けず、状態と中止位置だけを残す。"}
    if not matches:
        return result | {
            "decision": "clarify",
            "reason": "折り手の報告か、見える二点の最初の変化を一つ記す。",
        }
    for key, clues in matches.items():
        result["mechanisms"].append(
            {
                "id": key,
                "hypothesis": M[key].hypothesis,
                "explains": sorted(clues),
                "compatible": [name for name, r in records.items() if key in r["compatible"]],
                "weaker_as_sole_cause": [
                    name for name, r in records.items() if key in r["weaker_as_sole_cause"]
                ],
            }
        )
    if "other" in exits:
        return result | {
            "decision": "review",
            "reason": "予測外の動きの位置・時点を残し、別の機構も考える。",
        }
    plans, result["excluded"] = _rank(matches, records, unavailable)
    result["ranked"] = [{k: v for k, v in row.items() if k in ("id", "mode", "counts")} for row in plans]
    if plans:
        first = plans[0]
        probe = PROBES[first["id"]]
        result.update(
            decision="probe",
            next=first
            | {
                "hold": probe.hold,
                "action": probe.action,
                "watch": probe.watch,
                "stop": probe.stop,
                "compare": "開始・最初の変化・戻りの同じ目印を比較。欠けた区間は unknown。"
                if probe.mode == "observe"
                else "最初の差で止め、無理なく戻せる範囲だけ戻す。開始時の層・姿勢・目印と違えば changed。",
                "exits": EXITS.copy(),
            },
        )
    else:
        result.update(decision="review", reason="今の条件で新たに区別できる対がない。別視点か別試作へ。")

    # Keep the creative fork tied to an observed branch, or to each divergent
    # prediction of the proposed probe before any discriminating observation.
    triggers = {}
    contested = {key for record in records.values() for key in record["weaker_as_sole_cause"]}
    for name, record in records.items():
        for code in record["outcomes"]:
            if code not in EXITS:
                group = set(PROBES[name].outcomes[code][1].split()) & set(matches)
                for key in group:
                    # Drop an ambiguous reading if a further contrast favored its rival.
                    if len(group) == 1 or key not in contested:
                        triggers[key] = (name, code, "reported")
    if not triggers and plans:
        for code, prediction in first["predictions"].items():
            for key in prediction["compatible"]:
                triggers[key] = (first["id"], code, "if_seen")
    for key in sorted(triggers):
        name, code, basis = triggers[key]
        m = M[key]
        result["ideas"].append(
            {
                "mechanism": key,
                "scope": "exploration" if policy == "free" else "side_study",
                "basis": basis,
                "when": PROBES[name].outcomes[code][0],
                "contested": key in contested,
                "use": m.use,
                "cost": m.cost,
                "check": m.check,
            }
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signs", nargs="*")
    parser.add_argument("--policy", choices=("free", "fixed"), default="free")
    parser.add_argument("--brief")
    parser.add_argument("--blocked", action="append", choices=BLOCKS, default=[])
    parser.add_argument("--observed", action="append", metavar="PROBE=OUTCOME", default=[])
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.list:
        result = {"signs": SIGNS, "blocked": BLOCKS, "exits": EXITS}
    else:
        try:
            result = suggest(
                args.signs,
                policy=args.policy,
                brief=args.brief,
                blocked=args.blocked,
                history=args.observed,
            )
        except ValueError as exc:
            parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
