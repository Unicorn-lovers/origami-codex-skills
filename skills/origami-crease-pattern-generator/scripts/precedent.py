#!/usr/bin/env python3
"""Transfer a reported design decision by the roles of the parts, with abstentions."""

import argparse
import hashlib
import json
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ACCOUNTS = ROOT / "assets/precedents/accounts.json"
NEEDS = {
    "clearance",
    "continuity",
    "detail",
    "length",
    "slim",
    "support",
    "volume",
    "width",
}
HAS = {"bulk", "narrow", "offset", "pleats", "short", "surplus", "thin"}
LINKS = {"joins", "shares"}
PERMISSIONS = {"folds", "layout", "omit"}
# The moves and experiments below are editorial hypotheses. They do not quote the makers.
# x denotes the part with a need, y a neighbour in the specified relation.
MOVES = {
    "budget": (
        "layout",
        "「{x}」と「{y}」の配分境界を見直す。仕上げで隠れる分も先に紙上へ戻す。",
        "「{y}」から「{x}」へ配分を少し移した案を別に描く。紙を増やさず両方の根元を追う。",
        "「{x}」で使える長さか幅が増え、「{y}」の必要な輪郭と支えが残るか。",
        "先端の余裕が増えず根元だけずれる場合は、帯の向きと接続を調べる。",
    ),
    "reserve": (
        "layout",
        "「{y}」で空いている紙を「{x}」に転用する。折り上がりの位置と原紙上の位置を分けて考える。",
        "余りの端に目印を置き、留めは解かず「{x}」の根元へ届く範囲だけを別の試作で確かめる。",
        "「{x}」に新しい輪郭を作れ、離した後も「{y}」の姿が変わらないか。",
        "「{y}」の閉じが解けるか届かないなら、その紙を空きから外す。",
    ),
    "remap": (
        "layout",
        "「{x}」の見える位置を保ち、元になる紙の位置を替えて「{y}」につなぎ直す。",
        "同じ外形を狙い、「{x}」を別の辺や隅から取る小さな試作と現案を比べる。",
        "「{x}」の根元で重なりが減り、「{y}」に新しい厚い箇所を作らずに済むか。",
        "端からの経路が長過ぎるか「{y}」の場所が奪われるなら、仕上げの折り返しを調べる。",
    ),
    "split": (
        "folds",
        "「{y}」で一つのカドを割り、「{x}」に別々の縁を供給できるか調べる。",
        "複製でカドの中の分岐を一つ増やし、同じ姿勢にして両方の先端を見る。",
        "「{x}」に必要な数の縁が離れて見え、「{y}」側にしわが移らないか。",
        "先端の長さや独立性が足りなくなれば、割らずに輪郭で表す。",
    ),
    "route": (
        "folds",
        "「{x}」と「{y}」の接続で、ひだの通る位置を変える。",
        "二つの根元を固定する案で、干渉するひだの出口だけ移し、畳み始めと終わりを見る。",
        "「{x}」側で縁が通り、「{y}」側へ段やつぶれを移さずに済むか。",
        "同じ所で止まるなら閉じる順を別に比較する。固定点が動いた場合は判定保留。",
    ),
    "restore": (
        "folds",
        "「{x}」の直前の変更を戻して、「{y}」との接続を先に確かめる。",
        "旧版が残っていれば複製を並べ、最初に差が出る工程まで同じ支えで畳む。",
        "旧版で「{x}」を動かしやすくなり、「{y}」にも必要な面が残るか。",
        "旧版も詰まるなら変更だけに帰せない。旧版がなければ比較できない。",
    ),
    "omit": (
        "omit",
        "「{y}」の任意の表現を一つ省き、「{x}」の造形を優先する。",
        "省いた版で「{x}」の根元の動きを見て、別に題材名を伏せて見え方を比べる。",
        "「{x}」を独立して扱えるようになり、題材を区別する特徴も保てるか。",
        "省くと別の題材に見える場合は元に戻す。識別への影響が未確認なら採用を保留する。",
    ),
}
REJECTIONS = {
    "narrow": "接続の幅を狭くして角度を統一した案",
    "color": "裏色を出す経路を維持する案",
    "enclose": "今の構造のまま隣の部位を中に収める案",
}
OBSERVATIONS = {
    "clearance": "最初に縁が止まる工程と位置",
    "continuity": "接続の両側で線や面がずれる位置",
    "detail": "同じ向きと縮尺で見分けられる輪郭の数",
    "length": "実際の根元から先端までの露出長",
    "slim": "根元と先端寄りの同じ断面での幅と層数",
    "support": "手を離して同じ時間を置いた後の垂れ",
    "volume": "同じ二方向から見た厚みと面の連なり",
    "width": "同じ姿勢での最小の見付け幅",
}


def load():
    data = json.loads(ACCOUNTS.read_text(encoding="utf-8"))
    return [dict(c, publication=data["sources"][c["source"]]) for c in data["cases"]]


def strings(items):
    if not isinstance(items, list) or not all(
        isinstance(i, str) and i.strip() for i in items
    ):
        raise ValueError("文字列の配列を指定")
    return set(items)


def pairs(spec):
    """Bind distinct parts. A surplus in one neighbourhood cannot match a different one."""
    if not isinstance(spec, dict) or set(spec) - {
        "facts",
        "allow",
        "protect",
        "locked",
        "optional",
    }:
        raise ValueError("入力は facts, allow, protect, locked, optional のみ")
    if not isinstance(spec.get("facts"), list) or not spec["facts"]:
        raise ValueError("facts に三つ組を指定")
    links, names = set(), set()
    properties = defaultdict(set)
    for row in spec["facts"]:
        strings(row)
        if len(row) != 3:
            raise ValueError("各事実は三つ組")
        x, kind, y = row
        names.add(x)
        if kind in LINKS and x != y:
            links.update({(x, kind, y), (y, kind, x)})
            names.add(y)
        elif (kind == "needs" and y in NEEDS) or (kind == "has" and y in HAS):
            properties[x, kind].add(y)
        else:
            raise ValueError(f"未知の事実または同一部位 {row}")
    for name in names:
        if {"thin", "bulk"} <= properties[name, "has"]:
            raise ValueError(
                "同じ断面で thin と bulk は併用しない。根元と先などに分ける"
            )
    if not strings(spec.get("allow", [])) <= PERMISSIONS:
        raise ValueError("allow は layout, folds, omit の部分集合")
    strings(spec.get("protect", []))
    locked, optional = (strings(spec.get(key, [])) for key in ("locked", "optional"))
    if locked & optional or (locked | optional) - names:
        raise ValueError("locked と optional は入力に現れる別々の部位名")
    result = []
    for x, link, y in sorted(links):
        if properties[x, "needs"]:
            result.append(
                {
                    "focus": x,
                    "link": link,
                    "other": y,
                    "needs": sorted(properties[x, "needs"]),
                    "focus_has": sorted(properties[x, "has"]),
                    "other_has": sorted(properties[y, "has"]),
                }
            )
    return result, sorted(
        {x for x in names if properties[x, "needs"]} - {r["focus"] for r in result}
    )


def overlap(a, b):
    return len(set(a) & set(b)) / len(set(a) | set(b)) if a or b else 0


class Features(NamedTuple):
    link: bool = True
    roles: bool = True
    conflict: bool = True
    signs: bool = True


# All eight combinations keep the need term and sign overlap. The last two
# remove signs altogether. Each method uses the same held-out records.
MODELS = {
    "roles": Features(),
    "no_link": Features(link=False),
    "pooled_signs": Features(roles=False),
    "allow_conflicts": Features(conflict=False),
    "link_pooled": Features(roles=False, conflict=False),
    "tagged_only": Features(link=False, conflict=False),
    "conflicts_only": Features(link=False, roles=False),
    "without_roles": Features(link=False, roles=False, conflict=False),
    "link_needs": Features(roles=False, conflict=False, signs=False),
    "needs_only": Features(link=False, roles=False, conflict=False, signs=False),
}
FREQUENCY = ("most_frequent", "link_only")
SPLITS = ("work", "author", "family", "family_author")


def similarities(target, records, erase_roles=False, *, features=MODELS["roles"]):
    """No publication fields or final choices enter the similarity function."""
    if erase_roles:
        features = MODELS["without_roles"]
    for c in records:
        r = c["reading"]
        common = sorted(set(target["needs"]) & set(r["needs"]))
        if not common or (features.link and target["link"] != r["link"]):
            continue
        if features.conflict and any(
            {"thin", "bulk"} <= set(target[k] + r[k])
            for k in ("focus_has", "other_has")
        ):
            continue
        score = 2 * overlap(target["needs"], r["needs"])
        if features.signs:
            a, b = (
                [
                    (k if features.roles else "", w)
                    for k in ("focus_has", "other_has")
                    for w in v[k]
                ]
                for v in (target, r)
            )
            score += overlap(a, b)
        yield round(score, 9), common, c


def evidence(c):
    return {k: c[k] for k in ("id", "publication", "locator", "account")}


def options(target, spec, records):
    x, y = target["focus"], target["other"]
    blocked, available, cautions = [], defaultdict(list), []
    for score, common, c in similarities(target, records):
        r = c["reading"]
        move = r["move"]
        ref = {
            "id": c["id"],
            "matched": common,
            "similarity": score,
            "roles": [[r["focus"], x], [r["other"], y]],
            "alternative": r["alternative"],
            "unconfirmed": {
                k: sorted(set(r[k]) - set(target[k]))
                for k in ("focus_has", "other_has", "needs")
            },
        }
        if r["failed"]:
            cautions.append(
                {
                    "id": c["id"],
                    "failed_variant": REJECTIONS[r["failed"]],
                    "check": "試作で先にこの差を確認する。他作品でも失敗するとは限らない。",
                }
            )
        reasons = []
        if MOVES[move][0] not in spec.get("allow", []):
            reasons.append("変更範囲外 " + MOVES[move][0])
        if {x, y} & set(spec.get("locked", [])):
            reasons.append("変更禁止部にかかる")
        if move == "omit" and y not in spec.get("optional", []):
            reasons.append("省略できる部位の指定なし")
        if move == "reserve" and "surplus" not in target["other_has"]:
            reasons.append("供給側の余りが未確認")
        if move == "budget" and not set(common) & {
            "length",
            "width",
            "detail",
            "support",
        }:
            reasons.append("必要な紙量の増加を支持する条件がない")
        if reasons:
            blocked.append({"id": c["id"], "move": move, "reasons": reasons})
        else:
            available[move].append(ref)
    hypotheses = []
    for move, refs in available.items():
        refs.sort(key=lambda t: (-t["similarity"], t["id"]))
        fields = ("idea", "experiment", "prediction", "countercheck")
        steps = {k: v.format(x=x, y=y) for k, v in zip(fields, MOVES[move][1:])}
        hypotheses.append(dict(move=move, analogies=refs, **steps))
    hypotheses.sort(key=lambda p: (-p["analogies"][0]["similarity"], p["move"]))
    score = hypotheses[0]["analogies"][0]["similarity"] if hypotheses else None
    leaders = [
        p["move"] for p in hypotheses if p["analogies"][0]["similarity"] == score
    ]
    return {
        "pair": target,
        "status": "compare" if leaders else "withhold",
        "tied_best": leaders,
        "monitor": [OBSERVATIONS[n] for n in target["needs"]],
        "hypotheses": hypotheses,
        "excluded": blocked,
        "cautions": cautions,
    }


INSPECTIONS = {
    "bulk": "層を増やす前後で同じ断面を横から見て、重なりが集中するか調べる。",
    "narrow": "束の先が通る直前に入口の幅が足りるか、触れる端を追う。",
    "offset": "接続の手前と先に目印を取り、一方だけが横へ逃げるか見る。",
    "pleats": "重なる二筋の間の紙を裏からたどり、往復するひだかを見る。",
    "short": "根元を決めたまま、仕上げ前後で端が必要な位置まで届くか比べる。",
    "surplus": "隠れた端を紙上へ戻し、留めや隣の面で使う分を除いても余るか見る。",
    "thin": "端を横から見て、同じ役割の部分より層が少ないか調べる。",
}


def discriminators(trial, spec, records):
    """Ask about one unobserved descriptor only if adding it changes a decision."""
    t = trial["pair"]
    tests = []
    for role, key in (("focus", "focus_has"), ("other", "other_has")):
        possible = {
            h for _, _, c in similarities(t, records) for h in c["reading"][key]
        }
        for h in sorted(possible - set(t[key])):
            if {"thin", "bulk"} <= set(t[key]) | {h}:
                continue
            alt = options({**t, key: [*t[key], h]}, spec, records)
            unlocked = sorted(
                {p["move"] for p in alt["hypotheses"]}
                - {p["move"] for p in trial["hypotheses"]}
            )
            if alt["tied_best"] != trial["tied_best"] or unlocked:
                tests.append(
                    {
                        "if_observed": [t[role], "has", h],
                        "look": INSPECTIONS[h],
                        "would_lead": alt["tied_best"],
                        "new_options": unlocked,
                    }
                )
    return tests


def transfer(spec, records):
    roles, unlinked = pairs(spec)
    trials = [options(t, spec, records) for t in roles]
    usage = defaultdict(set)
    used = set()
    for t in trials:
        t["questions"] = discriminators(t, spec, records)
        for p in t["hypotheses"]:
            used.update(a["id"] for a in p["analogies"])
            if p["move"] in {"reserve", "budget", "remap"}:
                usage[t["pair"]["other"]].add(t["pair"]["focus"])
        used.update(a["id"] for a in t["cautions"])
    return {
        "status": "hypotheses_only"
        if any(t["hypotheses"] for t in trials)
        else "withhold",
        "test": "not_run",
        "protect": spec.get("protect", []),
        "control": "原案を保存し、複製で一案ずつ試す。同じ紙、向きと尺度で比較し、守る条件を外れたら保留。",
        "unlinked": unlinked,
        "comparisons": trials,
        "conflicts": [
            {
                "shared": y,
                "claimants": sorted(xs),
                "test": "原紙上で両方に使う範囲を重ねる。同じ紙を二度予算に入れない。",
            }
            for y, xs in sorted(usage.items())
            if len(xs) > 1
        ],
        "reports": [evidence(c) for c in records if c["id"] in used],
        "limit": "作者に帰属するのは account の要約だけ。部位対応・機序・転用・試験は編集上の仮説。",
    }


def top(items):
    best = max((score for score, _ in items), default=None)
    return sorted({move for score, move in items if score == best})


def article(url):
    """Keep copies of a publication out even under a second source key."""
    parts = urlsplit(url)
    return parts.netloc.casefold(), parts.path.rstrip("/")


def author_key(publication):
    return unicodedata.normalize("NFKC", publication["author"]).strip().casefold()


def partitions(records, by):
    if by not in SPLITS:
        raise ValueError("未知の除外単位")
    groups = defaultdict(list)
    for c in records:
        group = {
            "work": c["source"],
            "author": author_key(c["publication"]),
            "family": c["publication"]["family"],
            "family_author": c["publication"]["family"],
        }[by]
        groups[group].append(c)
    for group, held in sorted(groups.items()):
        works = {c["source"] for c in held}
        pages = {article(c["publication"]["url"]) for c in held}
        authors = {author_key(c["publication"]) for c in held}
        train = [
            c
            for c in records
            if c["source"] not in works
            and article(c["publication"]["url"]) not in pages
            and (
                by not in ("author", "family_author")
                or author_key(c["publication"]) not in authors
            )
        ]
        yield held[0]["publication"]["author"] if by == "author" else group, held, train


def predict(target, train):
    """Only pre-coded descriptors come from the target, never the outcome."""
    result = {}
    for key in FREQUENCY:
        counts = Counter(
            c["reading"]["move"]
            for c in train
            if key == "most_frequent" or c["reading"]["link"] == target["link"]
        )
        result[key] = top([(n, move) for move, n in counts.items()])
    matches = {}
    for key, features in MODELS.items():
        near = list(similarities(target, train, features=features))
        best = max((s for s, _, _ in near), default=None)
        leaders = [c for s, _, c in near if s == best]
        matches[key] = {"score": best, "ids": [c["id"] for c in leaders]}
        result[key] = sorted({c["reading"]["move"] for c in leaders})
    return dict(result, neighbours=matches["roles"]["ids"], matches=matches)


def counts(rows, key):
    correct = sum(r[key] == [r["observed_code"]] for r in rows)
    unique = sum(len(r[key]) == 1 for r in rows)
    return {
        "total": len(rows),
        "unique": unique,
        "correct_unique": correct,
        "ties": sum(len(r[key]) > 1 for r in rows),
        "no_match": sum(not r[key] for r in rows),
        "coverage": unique / len(rows),
        "correct_per_decision": correct / len(rows),
        "correct_when_unique": correct / unique if unique else None,
    }


def check(records, by):
    """Retrospective, deterministic group holdouts before applying user policy."""
    records = sorted(records, key=lambda c: c["id"])
    if not records or len({c["id"] for c in records}) != len(records):
        raise ValueError("資料には重複のない判断 ID が必要")
    models = (*FREQUENCY, *MODELS)
    rows, groups = [], []
    for group, held, train in partitions(records, by):
        test_rows = []
        for c in held:
            target = {
                k: c["reading"][k] for k in ("link", "needs", "focus_has", "other_has")
            }
            row = predict(target, train)
            observed = c["reading"]["move"]
            row.update(
                id=c["id"],
                source=c["source"],
                held_out=group,
                observed_code=observed,
                code_in_train=any(t["reading"]["move"] == observed for t in train),
            )
            test_rows.append(row)
        rows.extend(test_rows)
        groups.append(
            {
                "held_out": group,
                "test": [c["id"] for c in held],
                "train": [c["id"] for c in train],
                "counts": {k: counts(test_rows, k) for k in models},
            }
        )

    rows.sort(key=lambda r: r["id"])
    totals = {}
    for k in models:
        totals[k] = counts(rows, k)
        totals[k]["group_mean_correct"] = sum(
            group["counts"][k]["correct_per_decision"] for group in groups
        ) / len(groups)
    canonical = json.dumps(
        records, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return {
        "by": by,
        "records_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "units": {
            "decisions": len(records),
            "works": len({c["source"] for c in records}),
            "authors": len({author_key(c["publication"]) for c in records}),
            "families": len({c["publication"]["family"] for c in records}),
            "groups": len(groups),
        },
        "features": {name: f._asdict() for name, f in MODELS.items()},
        **totals,
        "absent_code_ids": [r["id"] for r in rows if not r["code_in_train"]],
        "groups": groups,
        "rows": rows,
        "scope": "既刊資料を事後に符号化した変更分類の再照合。同一作・同一作者の判断は独立とみなせない。実物の成否や新作の予測性能は未検証。",
    }


def replay(records):
    """Replay fixed external summaries without adding them to the source pool."""
    samples = json.loads((ACCOUNTS.parent / "replay.json").read_text(encoding="utf-8"))
    for item in samples:
        pool = [
            r
            for r in records
            if author_key(r["publication"]) != author_key(item)
            and article(r["publication"]["url"]) != article(item["url"])
        ]
        trial = transfer(item["spec"], pool)["comparisons"][0]
        item["current"] = trial["tied_best"]
        item["current_ideas"] = [
            h["idea"] for h in trial["hypotheses"] if h["move"] in item["current"]
        ]
    return {
        "rows": samples,
        "scope": "執筆済みの別作品での比較。comparison は forecast に対する編集時の対応付け。current は再計算した候補であり未採点。",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="task", required=True)
    sub.add_parser("transfer").add_argument("file", type=Path)
    sub.add_parser("replay")
    sub.add_parser("case").add_argument("id")
    sub.add_parser("check").add_argument(
        "--by", choices=(*SPLITS, "all"), default="author"
    )
    args = parser.parse_args()
    try:
        records = load()
        if args.task == "transfer":
            result = transfer(
                json.loads(args.file.read_text(encoding="utf-8")), records
            )
        elif args.task == "replay":
            result = replay(records)
        elif args.task == "case":
            result = next((c for c in records if c["id"] == args.id), None)
            if not result:
                raise ValueError("unknown case")
        else:
            result = (
                {by: check(records, by) for by in SPLITS}
                if args.by == "all"
                else check(records, args.by)
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
