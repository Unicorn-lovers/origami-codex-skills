#!/usr/bin/env python3
"""Find design knowledge, contrasting probes, creator reports and optional local trials."""
import argparse
import json
import sys
from pathlib import Path

import creative_knowledge as knowledge
import intuition_cards as cards

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'intuition-v8/scripts'))
import intuition


def retrieve(query, tags='', limit=4, *, memory=None, context=None):
    if not query.strip() or not 1 <= limit <= 10:
        raise ValueError('nonempty query and limit 1..10 required')
    catalog, sources = knowledge.load()
    knowledge.check(catalog, sources)
    hits = knowledge.search(catalog, tags.split(','), query, limit=limit)
    result = {
        'status': 'hypotheses_only',
        'diagnosis': intuition.diagnose(query, limit),
        'practice': cards.search(query, limit, 'hypothesis'),
        'reports': cards.search(query, min(2, limit), 'author_report'),
        'knowledge': {'cards': hits, 'sources': {s: sources[s] for s in sorted(
            {s for c in hits for s in c['source_ids']})}},
        'next': '照合した条件と不一致を記し、異なる結果を予測する試験を一つ選ぶ。編集時は既存の検証経路へ。',
        'warning': '関連度は確率ではない。作家の報告は account と source の範囲。提案した解釈と試験は仮説。',
    }
    if memory is not None:
        from intuition_memory import recall
        result['experience'] = recall(memory, query, context or {}, limit)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('query')
    p.add_argument('--tags', default='')
    p.add_argument('--limit', type=int, default=3, help='1..10 per group (default 3)')
    p.add_argument('--only', choices=['practice', 'reports', 'card', 'memory'])
    p.add_argument('--memory', type=Path)
    p.add_argument('--context', type=Path, help="context JSON or a spec containing context")
    a = p.parse_args()
    if (a.context or a.only == 'memory') and not a.memory:
        p.error('--memory is required for this option')
    try:
        if a.only == 'card':
            result = cards.by_id(a.query)
        elif a.only in ('practice', 'reports'):
            result = {'records': cards.search(a.query, a.limit, 'hypothesis' if a.only == 'practice'
                                               else 'author_report'),
                      'scope': '作家に帰属させるのは account のみ。試験と予測は仮説。'}
        else:
            data = json.loads(a.context.read_text(encoding='utf-8')) if a.context else {}
            if 'record' in data and 'sha256' in data:
                from intuition_memory import unseal
                data = unseal(a.context)
            ctx = data.get('context', data)
            if a.only == 'memory':
                from intuition_memory import recall
                result = recall(a.memory, a.query, ctx, a.limit)
            else:
                result = retrieve(a.query, a.tags, a.limit, memory=a.memory, context=ctx)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError, TypeError, AttributeError, KeyError) as e:
        p.error(str(e))


if __name__ == '__main__':
    main()
