"""題名・単体の切り抜きから、折り分ける部位と姿勢の仮説を作る。

python3 scripts/subject_form.py '飛び立つツバメ' --style dynamic
python3 scripts/subject_form.py '翼のある獣' --image shape.png

Only the title, optional family, style and optional local image are inputs.
This is a small morphology grammar, not a species identifier. Dimensions
are design choices in 400-unit paper coordinates. A silhouette supersedes
the name-derived dimensions. Its camera axes are kept fixed. Use a single
solid figure on transparent or plain contrasting ground. Hidden parts,
fine contours, swept tips and photographic scene segmentation are outside
the model. No external requests, image storage or folding validation.
"""

import argparse
import itertools
import json
import re
import unicodedata
from dataclasses import dataclass

FAMILIES = {
    "insect": "昆虫",
    "bird": "鳥類",
    "reptile": "爬虫類",
    "mammal": "哺乳類",
    "human": "人物",
    "plant": "植物",
    "fantasy": "幻想生物",
}
STYLES = ("natural", "dynamic", "cute", "geometric")

# Recognise common Japanese kana variants without treating every single
# syllable as a taxon.
LEXICON = {
    "fantasy": "ドラゴン|竜|龍|妖精|妖怪|天使|悪魔|幻獣|怪獣|グリフォン|ペガサス|ユニコーン|麒麟|人魚|不死鳥|鳳凰|キメラ|dragon|fairy",
    "insect": "昆虫|虫|クワガタ|カブトムシ|カミキリ|ゾウムシ|コガネ|ハナムグリ|オオカブト|スズメバチ|ミツバチ|テントウ|カマキリ|バッタ|キリギリス|コオロギ|ナナフシ|トンボ|ヤンマ|チョウ|アゲハ|蝶|蛾|ガ$|蝉|セミ|蜂|ハチ|蟻|アリ|蜘蛛|クモ|ムカデ|beetle|butterfly|mantis|insect",
    "bird": "鳥|トリ$|ハチドリ|ツバメ|燕|鶴|ツル|鷺|サギ|白鳥|ハクチョウ|鷹|タカ$|鷲|ワシ|フクロウ|ミミズク|カワセミ|ペンギン|カラス|雀|スズメ|フラミンゴ|クジャク|孔雀|インコ|オウム|アヒル|鴨|カモ$|鳩|ハト|bird|owl|swan",
    "reptile": "爬虫|ハ虫|恐竜|ティラノ|トリケラトプス|トカゲ|ヤモリ|カナヘビ|イグアナ|カメレオン|ワニ|鰐|亀|カメ|蛇|ヘビ|コブラ|スネーク|サウルス|ラプトル|lizard|turtle|snake",
    "mammal": "哺乳|獣|猫|ネコ|犬|イヌ|狐|キツネ|狼|オオカミ|兎|ウサギ|リス|鼠|ネズミ|馬|ウマ|獅子|ライオン|虎|トラ|鹿|シカ|牛|ウシ|羊|ヒツジ|山羊|ヤギ|熊|クマ|パンダ|狸|タヌキ|象|ゾウ|キリン|コウモリ|蝙蝠|イルカ|鯨|クジラ|カンガルー|ハムスター|cat|dog|rabbit|fox",
    "human": "人物|人間|子供|子ドモ|少年|少女|男性|女性|老人|踊リ子|ダンサー|バレエ|バレリーナ|走者|選手|侍|忍者|着物|魔法使|人$|human|dancer",
    "plant": "植物|花|草|樹|木|桜|サクラ|梅|バラ|薔薇|ユリ|百合|チューリップ|蓮|ハス|ヒマワリ|向日葵|蘭|タンポポ|紅葉|モミジ|カエデ|楓|葉|竹|松|サボテン|flower|tree|plant",
}


def _interpret(name, family):
    text = unicodedata.normalize("NFKC", name).casefold()
    text = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in text)
    # Normalize only counts directly attached to anatomical phrases.
    text = re.sub(
        r"[1-9](?=本|尾|枚|脚|足|角)",
        lambda m: "〇一二三四五六七八九"[int(m[0])],
        text,
    )
    if family is not None:
        family = {v: k for k, v in FAMILIES.items()}.get(family, family)
        if family not in FAMILIES:
            raise ValueError("unknown family")
        return text, family, "指定された分類を使用"
    # Long common compounds such as ウサギ vs サギ and ハクチョウ vs
    # チョウ take priority. Prefer the head noun on ties.
    matches = [
        (len(m[0]), m.end(), key, m[0])
        for key, pattern in LEXICON.items()
        for m in re.finditer(pattern, text)
    ]
    if matches:
        _, _, key, word = max(matches)
        return text, key, f"「{word}」から分類を推定"
    for pattern, key in [
        ("触角|大顎|[六八](本ノ?)?[脚足]|翅", "insect"),
        ("嘴|クチバシ|尾羽", "bird"),
        ("四(本ノ?)?[足脚]|耳|蹄", "mammal"),
        ("両手|片手|踊|腕", "human"),
        ("花弁|茎|根", "plant"),
    ]:
        if re.search(pattern, text):
            return text, key, "部位から分類を推定"
    return text, "fantasy", "分類不明。架空の生物と仮定"


@dataclass
class _Part:
    label: str
    side: str
    t: float
    width: float
    length: float
    role: str


def _anatomy(text, family):
    """Build the body first, then the repeated limbs and distinguishing tips."""
    parts, forks = [], []

    def has(pattern):
        return bool(re.search(pattern, text))

    def add(label, side, t, width, length, role):
        parts.append(_Part(label, side, t, width, length, role))

    def pair(label, t, width, length, role, edge=None, offset=0.2):
        # Only two children on the same anatomical base form a fork.
        for sign, prefix, side in [(-1, "左", "L"), (1, "右", "R")]:
            add(
                prefix + label,
                edge or side,
                0.5 + sign * offset if edge else t,
                width,
                length,
                role,
            )
        if edge:
            forks.append([p.label for p in parts[-2:]])

    view = "上から背を見る。頭が上"
    action = "胴を浮かせて脚を張る"
    omit = ["表面の模様" if family == "plant" else "目と表面の模様"]
    wings = has(
        "有翼|翼|翅|羽ノ|羽ガ|羽ヲ|羽根|ペガサス|グリフォン|天使|妖精|鳳凰|不死鳥|ドラゴン"
    )
    fly = has("飛|羽バタ|舞イ上|滑空")
    horns = has(
        "(?<!触)角(?!度)|ツノ|鹿|シカ|牛|ウシ|羊|ヒツジ|ヤギ|ドラゴン|(?<!恐)竜|龍|ユニコーン|トリケラトプス|麒麟"
    )
    ears = has("耳|ミミ")
    if family == "insect":
        spider = has("蜘蛛|クモ")
        long_body = has("トンボ|ヤンマ|ナナフシ|カマキリ|ムカデ")
        butterfly = has("チョウ|アゲハ|蝶|蛾|ガ$")
        w, h = (68, 172) if long_body else (98, 146)
        if butterfly:
            w, h = 62, 145
        jaws = has("クワガタ|大顎|大アゴ")
        if jaws:
            pair("大顎", None, 24, 38, "jaw", "T")
        elif has("カブトムシ|オオカブト|頭角|一本ノ?角"):
            add("頭角", "T", 0.5, 30, 46, "horn")
            if not has("一本ノ?角"):
                pair("胸角", None, 14, 25, "horn", "T", 0.33)
        elif not spider:
            pair(
                "触角",
                None,
                15,
                44 if has("カミキリ|キリギリス") else 26,
                "feeler",
                "T",
            )
        if spider:
            pair("触肢", None, 16, 15, "feeler", "T")
        count = 4 if spider else 6 if has("ムカデ") else 3
        if count == 6:
            omit.append("胴の反復は脚六対までに集約")
        for i in range(count):
            label = ["前脚", "中脚", "後脚"][i] if count == 3 else f"第{i + 1}脚"
            t = 0.18 + (0.50 if long_body else 0.64) * i / (count - 1)
            width, length = (16, 33) if spider else (18, 23)
            if i == 0 and has("カマキリ|鎌"):
                label, width, length = "鎌状前脚", 25, 44
                action = "前脚を持ち上げ、先を返す"
            if i == count - 1 and has("バッタ|コオロギ|キリギリス"):
                width, length = 32, 48
            pair(label, t, width, length, "claw" if "鎌" in label else "leg")
        if butterfly or fly or wings or has("トンボ|ヤンマ|蜂|ハチ|バチ|セミ|蝉"):
            pair("前翅", 0.30, 36 if butterfly else 22, 65 if butterfly else 52, "wing")
            if butterfly or has("トンボ|ヤンマ|四枚"):
                pair("後翅", 0.59, 32 if butterfly else 22, 45, "wing")
            action = "前翅を高く広げる"
        else:
            omit.append("閉じた翅と腹部を一面にまとめる" if not spider else "腹の細部")
        if has("ハサミムシ|尾鋏"):
            pair("尾鋏", None, 16, 24, "jaw", "B")
        elif has("トンボ|ヤンマ|蜂|ハチ|バチ|ナナフシ"):
            add("腹端", "B", 0.5, 23, 46 if long_body else 18, "tail")
    elif family == "bird":
        long_neck = has("鶴|ツル|鷺|サギ|白鳥|ハクチョウ|フラミンゴ|長イ首")
        diving = has("ペンギン")
        w, h = (108, 158) if diving else (89, 127)
        if has("ミミズク|耳羽"):
            pair("耳羽", None, 19, 19, "ear", "T", 0.30)
        add(
            "首と嘴" if long_neck else "嘴",
            "T",
            0.5,
            32 if long_neck else 23,
            56 if long_neck else 37 if has("カワセミ|ハチドリ") else 19,
            "neck" if long_neck else "beak",
        )
        folded = diving or has("翼ヲ閉|翼ヲ畳|休ム|留マ|トマル")
        pair("翼", 0.40, 37 if folded else 60, 28 if folded else 69, "wing")
        if has("ツバメ|燕|二又|二股"):
            pair("尾羽", None, 21, 41, "tail", "B")
        elif not diving:
            fan = has("孔雀|クジャク")
            add("尾羽", "B", 0.5, 64 if fan else 36, 54 if fan else 27, "tail")
        if long_neck or folded or has("脚|足|着地|鷲|ワシ|鷹|タカ"):
            pair("脚", None, 16, 43 if long_neck else 20, "leg", "B", 0.34)
        else:
            omit.append("脚は腹の下へ収める")
        action = "翼を脇に寄せる" if folded else "翼を張って滑空"
        omit.append("羽毛の重なり")
    elif family == "reptile":
        turtle = has("亀|カメ(?!レオン)")
        snake = has("蛇|ヘビ|コブラ|スネーク") and not has("カナヘビ")
        w, h = (136, 144) if turtle else (54, 196) if snake else (83, 156)
        add(
            "吻" if has("ワニ|鰐") else "頭",
            "T",
            0.5,
            42,
            49 if has("ワニ|鰐") else 27,
            "head",
        )
        if has("ティラノ|ラプトル"):
            pair("前肢", 0.27, 16, 15, "arm")
            pair("後肢", 0.69, 43, 51, "leg")
        elif not snake:
            pair("前肢", 0.26, 39 if turtle else 26, 35, "leg")
            pair("後肢", 0.75, 34, 26 if turtle else 39, "leg")
        if has("コブラ|エリマキ"):
            pair("襟", 0.19, 45, 31, "wing")
        add("尾", "B", 0.5, 20 if turtle else 40, 13 if turtle else 64, "tail")
        if snake:
            action = "首を起こして尾を伏せる"
        omit.append("鱗の境目")
    elif family == "human" or family == "fantasy" and has("妖精|天使|人魚"):
        w, h = 91, 124
        view = "正面、頭が上"
        add("頭", "T", 0.5, 43, 35, "head")
        pair(
            "袖" if has("着物|袖|和服") else "腕",
            0.30,
            45 if has("袖|着物|和服") else 27,
            47,
            "arm",
        )
        if has("人魚"):
            pair("尾鰭", None, 28, 33, "tail", "B")
        else:
            pair("脚", None, 30, 56, "leg", "B")
        action = (
            "踊る" if has("ダンサー|バレエ|バレリーナ|踊リ子") else "両腕を軽く前に出す"
        )
        omit.extend(["指と足先", "衣装のしわ"])
    elif family == "plant":
        view = "正面、茎が下"
        action = "葉を交互に起こす"
        if has("樹|木|松|竹|サボテン|枝"):
            w, h = 65, 161
            add("梢", "T", 0.50, 36, 36, "leaf")
            for i, side in enumerate("LRLR"):
                add(f"枝{i + 1}", side, 0.15 + 0.19 * i, 32, 26 + 5 * i, "leaf")
        elif has("紅葉|モミジ|カエデ|楓|葉$"):
            w, h = 91, 102
            add("中央裂片", "T", 0.50, 32, 45, "leaf")
            pair("上裂片", None, 19, 27, "leaf", "T", 0.33)
            pair("側裂片", 0.38, 37, 33, "leaf")
            pair("下裂片", 0.76, 24, 18, "leaf")
            add("葉柄", "B", 0.5, 16, 34, "stem")
        else:
            w, h = 98, 87
            action = "中央を包むように花弁を起こす"
            add("中央花弁", "T", 0.5, 34, 32, "petal")
            if not has("チューリップ"):
                pair("上花弁", None, 22, 24, "petal", "T", 0.34)
            pair("側花弁", 0.33, 37, 32, "petal")
            pair("葉", 0.77, 26, 27, "leaf")
            add("茎", "B", 0.5, 17, 42, "stem")
        omit.append("葉脈と小さな鋸歯")
    else:
        aquatic = has("鯨|クジラ|イルカ")
        bat = has("コウモリ|蝙蝠")
        rabbit = has("兎|ウサギ")
        elephant = has("象|ゾウ")
        w, h = (111, 133) if rabbit or elephant else (88, 145)
        if aquatic:
            add("吻", "T", 0.5, 28, 25, "beak")
            pair("胸鰭", 0.39, 35, 30, "wing")
            pair("尾鰭", None, 31, 25, "tail", "B")
            action = "尾鰭で水を打つ"
        else:
            if elephant or has("キリン|長イ首"):
                add("鼻" if elephant else "首", "T", 0.5, 30, 52, "neck")
            if ears or not horns and family == "mammal":
                pair(
                    "耳",
                    None,
                    22,
                    42 if rabbit else 19,
                    "ear",
                    "T",
                    0.30 if elephant else 0.21,
                )
            elif not horns:
                add("頭", "T", 0.5, 37, 31, "head")
            if bat:
                pair("翼", 0.38, 62, 68, "wing")
                action = "翼を張る"
            elif not has("二足|二脚"):
                pair("前脚", 0.28, 27, 26, "leg")
            pair("後脚", 0.76, 35, 43 if rabbit or has("カンガルー") else 30, "leg")
            bushy = has("狐|キツネ|リス|タヌキ|狼|オオカミ")
            if has("二尾|二股|二又|猫又"):
                pair("尾", None, 20, 36, "tail", "B")
            else:
                add("尾", "B", 0.5, 43 if bushy else 22, 13 if rabbit else 46, "tail")
            omit.append("指と毛先")
    # A count attached to an anatomical noun overrides the family prior.
    if family in ("insect", "mammal", "fantasy", "reptile"):
        legs = re.search(r"([二四六八])(?:本ノ?)?[脚足]", text)
        if legs:
            n = "〇二四六八".index(legs[1])
            if sum(p.role in ("leg", "claw") for p in parts) != 2 * n:
                parts[:] = [p for p in parts if p.role not in ("leg", "claw")]
                for i in range(n):
                    pair(f"第{i + 1}脚", (i + 0.5) / n, min(30, h / (2 * n)), 29, "leg")
        tails = re.search(r"([一二三四五六七八九])(?:本ノ?)?(?:尾|尻尾|シッポ)", text)
        if tails:
            n = "〇一二三四五六七八九".index(tails[1])
            if sum(p.role == "tail" for p in parts) != n:
                parts[:] = [p for p in parts if p.role != "tail"]
                if n == 2:
                    pair("尾", None, 20, 36, "tail", "B")
                else:
                    for i in range(n):
                        t = (i + 0.5) / n
                        add(
                            f"尾{i + 1}",
                            "B",
                            t,
                            min(27, w / (1.5 * n)),
                            42 - 24 * abs(t - 0.5),
                            "tail",
                        )
    # Additional anatomy can be requested independently of the family.
    if family not in ("insect", "plant") and has("触角"):
        pair("触角", None, 13, 25, "feeler", "T", 0.33)
    roles = {p.role for p in parts}
    if family not in ("plant", "insect") and horns:
        if has("一本ノ?角|一角|ユニコーン"):
            add("角", "T", 0.5, 19, 38, "horn")
        else:
            pair("角", None, 20, 32, "horn", "T", 0.28)
    if wings and "wing" not in roles and family not in ("insect", "plant"):
        pair("翼", 0.51, 42, 53, "wing")
    if has("四枚ノ?(翼|羽|翅)") and sum(p.role == "wing" for p in parts) == 2:
        pair("後翼", 0.68, 31, 38, "wing")
    if fly and any(p.role == "wing" for p in parts):
        action = "翼の付け根を起こし、先を返す"
    return w, h, parts, forks, view, action, omit


def _mask(image):
    import numpy as np
    from PIL import Image, ImageOps
    from scipy.ndimage import binary_fill_holes, find_objects, label

    def read(src):
        result = ImageOps.exif_transpose(src).convert("RGBA")
        result.thumbnail((256, 256))
        return np.asarray(result).astype(float)

    if isinstance(image, Image.Image):
        a = read(image)
    else:
        with Image.open(image) as src:
            a = read(src)
    border = np.concatenate((a[0], a[-1], a[:, 0], a[:, -1]))
    if np.median(border[:, 3]) < 128:
        mask = a[:, :, 3] >= 128
        method = "透過度"
    else:
        bg = np.median(border[:, :3], axis=0)
        delta = np.max(abs(a[:, :, :3] - bg), axis=2) * (a[:, :, 3] / 255)
        mask = delta > max(24, 0.35 * delta.max())
        method = "外周との色差"
    labels, n = label(mask)
    if not n:
        raise ValueError("画像に背景から区別できる輪郭がありません")
    i = int(np.argmax(np.bincount(labels.ravel())[1:])) + 1
    region = labels[find_objects(labels)[i - 1]] == i
    if min(region.shape) < 8 or region.sum() < 64:
        raise ValueError("画像の対象が小さすぎます")
    return binary_fill_holes(region), method


def _core(mask):
    """Largest inscribed axis-aligned rectangle, using a histogram stack."""
    best = (0, None)
    heights = [0] * (mask.shape[1] + 1)
    for y, row in enumerate(mask, start=1):
        stack = []
        for x, bit in enumerate([*row, False]):
            heights[x] = heights[x] + 1 if bit else 0
            start = x
            while stack and stack[-1][1] > heights[x]:
                start, h = stack.pop()
                area = (x - start) * h
                if area > best[0]:
                    best = area, (start, y - h, x, y)
            if not stack or stack[-1][1] < heights[x]:
                stack.append((start, heights[x]))
    return best[1]


def _measure(image, parts):
    import numpy as np
    from scipy.signal import find_peaks
    from shapely import box, union_all

    mask, method = _mask(image)
    x, y, r, b = _core(mask)
    w, h = r - x, b - y
    if min(w, h) < 4:
        raise ValueError("画像から胴の面を抽出できません")
    # Sample each ray only up to its first exit. A distant, detached
    # overhang must not become a second root. Valleys divide joined lobes.
    lobes = []
    for side, strip in [
        ("T", mask[:y, x:r][::-1]),
        ("B", mask[b:, x:r]),
        ("L", mask[y:b, :x][:, ::-1].T),
        ("R", mask[y:b, r:].T),
    ]:
        depth = np.cumprod(strip, axis=0).sum(axis=0)
        threshold = max(2, round(0.04 * max(w, h)))
        peaks = (
            find_peaks(
                np.r_[0, depth, 0],
                height=threshold,
                prominence=threshold,
                distance=max(2, len(depth) // 12),
            )[0]
            - 1
        )
        for j, peak in enumerate(peaks):
            lo = (
                0
                if j == 0
                else peaks[j - 1] + np.argmin(depth[peaks[j - 1] : peak]) + 1
            )
            hi = (
                len(depth)
                if j + 1 == len(peaks)
                else peak + np.argmin(depth[peak : peaks[j + 1]]) + 1
            )
            while lo < peak and depth[lo] == 0:
                lo += 1
            while hi > peak + 1 and depth[hi - 1] == 0:
                hi -= 1
            if hi - lo >= 2:
                lobes.append(
                    (
                        side,
                        float((lo + hi) / (2 * len(depth))),
                        int(hi - lo),
                        int(depth[peak]),
                    )
                )
    if not lobes:
        raise ValueError(
            "胴から伸びる突起を識別できません。単体のシルエットを指定してください"
        )
    scale = min(172 / max(w, h), 262 / max(mask.shape))
    measured = []
    remaining = parts[:]
    for side, t, width, length in sorted(lobes, key=lambda l: -l[2] * l[3])[:16]:
        near = min(
            (p for p in remaining if p.side == side),
            key=lambda p: abs(t - p.t),
            default=None,
        )
        if near and abs(t - near.t) < 0.23:
            name, role = near.label, near.role
            remaining.remove(near)
        else:
            name = {"T": "上端", "B": "下端", "L": "左端", "R": "右端"}[side] + str(
                len(measured) + 1
            )
            role = "tip"
        measured.append(_Part(name, side, t, width * scale, length * scale, role))
    # Keep contour coordinates relative to the inferred trunk in the same
    # units as subject. No filename, EXIF or raster is retained.
    spans = []
    for j, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        for a, z in edges.reshape(-1, 2):
            spans.append(box(a - x, j - y, z - x, j - y + 1))
    contour = union_all(spans).simplify(max(mask.shape) / 180)
    info = {
        "method": method + "で最大の連結領域を抽出。最大内接長方形を胴と仮定",
        "frame": "胴の左上を原点。右がx正、下がy正。部位寸法と同じ単位",
        "contour": [
            [round(u * scale, 3), round(v * scale, 3)]
            for u, v in contour.exterior.coords
        ],
        "unmatched": [p.label for p in remaining],
        "discarded_lobes": max(0, len(lobes) - len(measured)),
    }
    return w * scale, h * scale, measured, info


# First slope and *change* in slope in articulate.py's body-relative frame.
BENDS = {
    "leg": (12, -54),
    "claw": (55, -83),
    "arm": (21, 13),
    "tail": (13, -26),
    "ear": (38, -12),
    "horn": (33, 11),
    "neck": (42, -55),
    "jaw": (18, 14),
    "head": (20, -24),
    "beak": (10, -28),
    "feeler": (31, -20),
    "wing": (29, -39),
    "leaf": (27, -23),
    "stem": (-9, 12),
    "petal": (26, 18),
    "tip": (18, -12),
}


def _pose(p, style, action):
    a, delta = BENDS[p.role]
    side = -1 if p.label.startswith("左") else 1
    if p.role in ("arm", "leg") and action in ("走る", "踊る"):
        a += (1 if p.role == "arm" else -1) * side * 26
    if p.role == "leg" and action in ("跳び上がる", "座る", "伏せる"):
        a, delta = (42, -98) if action == "跳び上がる" else (7, -72)
    if (
        p.role == "arm"
        and "挙げ" in action
        and (action[0] == "両" or p.label.startswith(action[0]))
    ):
        a, delta = 56, 12
    if p.role == "wing" and "起こし" in action:
        a, delta = 52, -62
    if action == "威嚇" and p.role in ("jaw", "head", "horn", "claw"):
        a = 55
    if style == "geometric":
        return [[0, (1 if a > 0 else -1) * max(15, 15 * round(abs(a) / 15))]]
    factor = {"natural": 1, "dynamic": 1.22, "cute": 0.74}[style]
    first = round(a * factor)
    last = max(-76, min(76, round((a + delta) * factor)))
    return [[0, first], [0.55, last - first]] if last != first else [[0, first]]


def _adjust(parts, text, style, w, h):
    """Apply local modifiers, then reserve disjoint roots on each edge."""

    def mentions(noun, adjective):
        return re.search(
            f"({noun})(ガ|ノ|ヲ)?({adjective})|({adjective})(イ|ナ|メノ)?({noun})", text
        )

    for p in parts:
        noun = {
            "wing": "翼|翅|羽",
            "ear": "耳|ミミ",
            "horn": "ツノ|角",
            "leg": "足|脚",
            "feeler": "触角",
            "tail": "尾|シッポ|尻尾",
            "arm": "腕|袖",
            "neck": "首|鼻",
        }.get(p.role, p.label.lstrip("左右"))
        if mentions(noun, "長|ナガ"):
            p.length *= 1.50
        if mentions(noun, "短|ミジカ"):
            p.length *= 0.60
        if mentions(noun, "太|広|幅広|大キ"):
            p.width *= 1.38
        if mentions(noun, "細|狭"):
            p.width *= 0.68
        if style == "cute":
            face = p.role in ("head", "ear", "beak", "petal")
            p.width *= 1.18 if face else 1.07
            p.length *= 1.15 if face else 0.74
        elif style == "dynamic":
            p.length *= (
                1.20 if p.role in ("wing", "arm", "tail", "leg", "claw") else 1.06
            )
        elif style == "geometric":
            p.width = max(8, 8 * round(p.width / 8))
            p.length = max(8, 8 * round(p.length / 8))
    for side in "TBLR":
        edge = sorted((p for p in parts if p.side == side), key=lambda p: p.t)
        if not edge:
            continue
        span = w if side in "TB" else h
        scale = min(1, (span - 3 * (1 + len(edge))) / sum(p.width for p in edge))
        at = 3
        for p in edge:
            p.width *= scale
            p.t = max(p.t, (at + p.width / 2) / span)
            at = p.t * span + p.width / 2 + 3
        at = span - 3
        for p in reversed(edge):
            p.t = min(p.t, (at - p.width / 2) / span)
            at = p.t * span - p.width / 2 - 3


def brief(name, family=None, style="natural", image=None):
    """Return a JSON-safe design hypothesis. No human dimensions required."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("expected subject name")
    if style not in STYLES:
        raise ValueError("unknown style")
    text, family, inference = _interpret(name, family)
    w, h, parts, forks, view, action, omit = _anatomy(text, family)
    for pattern, role in [
        ("翼|翅|羽", "wing"),
        ("尾|尻尾|シッポ", "tail"),
        ("耳", "ear"),
        ("(?<!触)角", "horn"),
        ("触角", "feeler"),
        ("脚|足", "leg"),
    ]:
        if re.search(
            f"無({pattern})|({pattern})(ノ|ガ|ハ)?(ナシ|ナイ|無イ|不要)", text
        ):
            parts = [p for p in parts if p.role != role]
    for pattern, verb in [
        ("右(手|腕).*(挙|上ゲ)", "右手を挙げる"),
        ("左(手|腕).*(挙|上ゲ)", "左手を挙げる"),
        ("(手|腕).*(挙|上ゲ)", "両手を挙げる"),
        ("走|駆", "走る"),
        ("舞ウ|踊|ダンス", "踊る"),
        ("跳|ジャンプ", "跳び上がる"),
        ("座|スワル", "座る"),
        ("伏セ", "伏せる"),
        ("威嚇", "威嚇"),
    ]:
        if re.search(pattern, text):
            action = verb
            break
    limits = ["分類と部位名は仮説。見え方・折り順・実紙は未検証"]
    image_data = None
    if image is not None:
        unknown = inference.startswith("分類不明")
        w, h, parts, image_data = _measure(image, [] if unknown else parts)
        view = "画像の上下左右をそのまま使用"
        omit = ["穴と細かな凹凸、奥に隠れた部位"]
        if unknown or all(p.role == "tip" for p in parts):
            action = "突起を浅く起こす"
        limits.append(
            "単色背景の単体向け。胴からの直線上で測定し、曲がりと斜めの張り出しは近似"
        )
    else:
        if style == "cute":
            w, h = w * 1.15, h * 0.86
        _adjust(parts, text, style, w, h)
        limits.append("題名から選んだ比率は実測値ではない")
    if not parts:
        raise ValueError("no visible parts")
    if ("翼" in action or "翅" in action) and not any(p.role == "wing" for p in parts):
        action = "胴を浅く丸める"
    if "脚" in action and not any(p.role in ("claw", "leg") for p in parts):
        action = "胴を浅く丸める"
    rows = [
        [p.label, p.side, round(p.t, 5), round(p.width, 3), round(p.length, 3)]
        for p in parts
    ]
    profile = {p.label: _pose(p, style, action) for p in parts}
    # A third root in between the two tips prevents a direct fork.
    groups = []
    for side in "TB":
        order = sorted((p for p in parts if p.side == side), key=lambda p: p.t)
        groups.extend(
            [a.label, b.label]
            for a, b in itertools.pairwise(order)
            if [a.label, b.label] in forks
        )

    # Select two different silhouette cues, retaining their left/right
    # counterparts. Appendages with a special function outrank generic legs.
    def salience(p):
        return (p.role in ("jaw", "claw", "horn", "neck"), p.role != "stem", p.length)

    chosen = {}
    for p in sorted(parts, key=salience, reverse=True):
        chosen.setdefault(p.label.lstrip("左右"), p)
        if len(chosen) == 2:
            break
    keep = [p.label for p in parts if p.label.lstrip("左右") in chosen]
    cues = [
        f"{label}の長さを胴の縦の{p.length / h:.0%}にする"
        for label, p in chosen.items()
    ]
    cues.extend("・".join(g) + "は根を共有" for g in groups)
    intent = {
        "view": view,
        "action": action,
        "keep": keep,
        "omit": omit,
        "cues": cues,
        "inference": inference,
        "limits": limits,
        "style": style,
    }
    if image_data:
        intent["image"] = image_data
    return {
        "family": family,
        "subject": [FAMILIES[family], name, round(w, 3), round(h, 3), rows],
        "profile": profile,
        "arch": [
            "x",
            {"cute": -23, "natural": -14, "dynamic": -19, "geometric": -15}[style],
        ],
        "branches": groups,
        "intent": intent,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--family", choices=FAMILIES)
    parser.add_argument("--style", choices=STYLES, default="natural")
    parser.add_argument("--image")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                brief(**vars(args)), ensure_ascii=False, allow_nan=False, indent=2
            )
        )
    except (OSError, ValueError, ImportError) as error:
        parser.error(str(error))
