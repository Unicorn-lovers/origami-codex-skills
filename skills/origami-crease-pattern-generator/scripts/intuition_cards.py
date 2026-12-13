"""Small, auditable Japanese decision records. No corpus download or model update."""
from collections import Counter
import json
import math
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "references" / "intuition"


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def pair(items):
    return (isinstance(items, list) and len(items) == 2 and all(map(nonempty, items))
            and items[0].strip() != items[1].strip())


def load_cards():
    cards = {}
    for source in sorted(LIBRARY.glob("*.jsonl")):
        for line, data in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
            if not data.strip():
                continue
            c = json.loads(data)
            key = c.get("id", "")
            report = c.get("basis") == "author_report"
            fields = ("title", "when", "cue", "probe", "cost", "stop", "transfer")
            if (not re.fullmatch(r"[A-Z][0-9]{2,4}", key) or key in cards or
                    key.startswith("D") or c.get("basis") not in ("author_report", "hypothesis") or
                    not all(nonempty(c.get(k)) for k in fields) or
                    not isinstance(c.get("tags"), list) or not c["tags"] or
                    not all(map(nonempty, c["tags"])) or not pair(c.get("alternatives")) or
                    not pair(c.get("expect"))):
                raise ValueError(f"{source.name}:{line} invalid or duplicate card {key}")
            if report:
                s = c.get("source")
                if (not nonempty(c.get("account")) or not isinstance(s, dict) or
                        not all(nonempty(s.get(k)) for k in ("title", "author", "url", "locator")) or
                        not s["url"].startswith(("https://", "http://"))):
                    raise ValueError(f"{key}: incomplete creator report")
            elif "account" in c or "source" in c:
                raise ValueError(f"{key}: do not mix attributed statements with hypotheses")
            cards[key] = c
    return cards


def by_id(key):
    if key.startswith("D"):
        for line in (ROOT / "intuition-v8/diagnostics.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["id"] == key:
                return dict(id=key, basis="hypothesis", title=row["title"], cue=row["cue"],
                            probe=row["probe"], stop=row["stop"],
                            alternatives=[row["hypothesis_a"], row["hypothesis_b"]],
                            expect=[row["result_a"], row["result_b"]])
    else:
        card = load_cards().get(key)
        if card:
            return card
    raise ValueError(f"unknown decision ID {key}")


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().strip()


def tokens(text):
    result = set()
    for word in re.findall(r"[ぁ-んァ-ヶ一-龠々ー]+|[a-z0-9_]+", normalize(text)):
        if word.isascii() or len(word) == 1:
            result.add(word)
        else:
            for n in (2, 3):
                result.update(word[i:i+n] for i in range(len(word)-n+1))
    return result


def rank(query, documents):
    """Search short weighted fields. Character n-grams handle unsegmented Japanese."""
    text = normalize(query)
    # Give content words more influence than shared endings such as 「見える」.
    terms = [w for w in text.split() if w not in {"見える", "消える", "したい", "部分", "できる"}]
    terms.extend(w for w in re.findall(r"[一-龠々]{1,}|[ァ-ヶー]{2,}", text)
                 if w not in terms and w not in {"見", "消", "変", "出", "折", "何", "部分"})
    # Expand common descriptions without changing the original query or record.
    for clues, extra in [
        (("板のよう", "ぺたんこ", "ぺちゃんこ", "平べった"), ["丸み", "厚み", "胴"]),
        (("あまり紙", "余った", "余って", "余る紙"), ["余り"]),
        (("見分け", "らしく", "何に見え"), ["識別"]),
        (("思いがけ", "たまたま", "予想外"), ["偶然"]),
        (("使い道", "使い回", "流用", "別の題材"), ["転用"]),
    ]:
        if any(clue in text for clue in clues):
            terms.extend(extra)
    terms = sorted(set(terms))
    wanted = tokens(query)
    freq, features = Counter(), {}
    for key, (primary, secondary) in documents.items():
        p, s = tokens(primary), tokens(secondary)
        freq.update(p | s)
        features[key] = (p, s, normalize(primary), normalize(secondary))
    scored = []
    for key, (p, s, title, body) in features.items():
        matches = wanted & (p | s)
        value = sum((3 if t in p else 1) * math.log1p(len(documents) / freq[t])
                    for t in sorted(matches))
        for term in terms:
            if term in title or term in body:
                value += (12 if term in title else 3) * min(5, len(term))
        if value:
            scored.append((round(value, 4), key))
    return sorted(scored, key=lambda x: (-x[0], x[1]))


def search(query, limit=3, basis=None):
    if not nonempty(query) or not 1 <= limit <= 10:
        raise ValueError("nonempty query and limit 1..10 required")
    cards = load_cards()
    docs = {key: (" ".join([c["title"], c["cue"], *c["tags"]]),
                  " ".join([c["when"], c["transfer"], c.get("account", ""),
                            c.get("source", {}).get("author", ""), *c["alternatives"]]))
            for key, c in cards.items() if basis is None or c["basis"] == basis}
    return [dict(cards[key], relevance=score) for score, key in rank(query, docs)[:limit]]
