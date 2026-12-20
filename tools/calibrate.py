#!/usr/bin/env python3
"""How often each kind of mistake happens in real typos, per generated variant, relative to a transposition.

Needs pyarrow (requirements.txt). Run from the working folder:  .venv/bin/python /path/to/tools/calibrate.py
Real typos: dict/train.parquet (GitHub Typo Corpus, huggingface.co/datasets/chirunder/github_typo_corrections),
downloaded when missing and reduced to single-word replacements in dict/pairs.tsv on the first run, and the seed*.tsv files.
"""

import collections
import difflib
import os
import re
import urllib.request

import gen

PAIRS = 'dict/pairs.tsv'
PARQUET = 'dict/train.parquet'
PARQUET_URL = 'https://huggingface.co/api/datasets/chirunder/github_typo_corrections/parquet/default/train/0.parquet'


def github_pairs():
    if not os.path.exists(PAIRS):
        import pyarrow.parquet as pq
        if not os.path.exists(PARQUET):
            os.makedirs('dict', exist_ok=True)
            print(f'Downloading {PARQUET_URL}')
            urllib.request.urlretrieve(PARQUET_URL, PARQUET)
        word = re.compile(r'[A-Za-z]+')
        pairs = collections.Counter()
        for r in pq.read_table(PARQUET).to_pylist():
            a, b = word.findall(r['text']), word.findall(r['correction'])
            if abs(len(a) - len(b)) > 2:
                continue
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if op == 'replace' and i2 - i1 == 1 and j2 - j1 == 1:
                    t, c = a[i1].lower(), b[j1].lower()
                    if t != c and 4 <= len(c) <= 14 and gen.FREQ['en'].get(t, 0) < 30 and gen.FREQ['en'].get(c, 0) >= 300:
                        pairs[t, c] += 1
        with open(PAIRS, 'w', encoding='utf-8') as out:
            for (t, c), n in pairs.most_common():
                out.write(f'{t}\t{c}\t{n}\n')
    return [(t, c, int(n)) for t, c, n in (l.split('\t') for l in open(PAIRS, encoding='utf-8'))]


def stats(name, pairs, lang):
    seen, offered = collections.Counter(), collections.Counter()
    for t, c, n in pairs:
        v = gen.variants(c, gen.LETTERS[lang])
        seen[v.get(t, '-')] += n
        for k in v.values():
            offered[k] += n
    total, swap = sum(seen.values()), seen['swap'] / offered['swap']
    print(f'{name}: {total} typos, not modelled {seen["-"] / total:.0%}')
    for k in sorted(offered, key=lambda k: -seen[k]):
        print(f'  {k:7} {seen[k] / total:4.0%}  {seen[k] / offered[k] / swap:5.2f}')


def main():
    stats('GitHub', [p for p in github_pairs() if set(p[1]) <= gen.EN_LETTERS], 'en')
    for lang in ('en', 'pl'):
        stats(f'seed {lang}', [(t, c, 1) for f in gen.seed_files(lang) for t, c in gen.seeds(f)], lang)


if __name__ == '__main__':
    main()
