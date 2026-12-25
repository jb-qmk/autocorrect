#!/usr/bin/env python3
"""How often each kind of mistake happens in real typos, per generated variant, relative to a transposition.

Run from the working folder:  python3 /path/to/tools/calibrate.py
Real typos: the seed*.tsv files, per language. Copy the numbers into [weight] in gen.toml.
"""

import collections

import gen


def stats(name, typos):
    """typos: (typo, word, language). One line per kind of mistake: its share of the typos, its weight."""
    seen, offered = collections.Counter(), collections.Counter()
    for t, c, lang in typos:
        v = gen.make_typos(c, gen.ALPHABET[lang])
        seen[v.get(t, '-')] += 1
        for k in v.values():
            offered[k] += 1
    total, swap = sum(seen.values()), seen['swap'] / offered['swap']
    print(f'{name}: {total} typos, not modelled {seen["-"] / total:.0%}')
    for k in sorted(offered, key=lambda k: -seen[k]):
        print(f'  {k:7} {seen[k]:4} {seen[k] / total:4.0%}  {seen[k] / offered[k] / swap:5.2f}')


def main():
    typos = {lang: [(t, c, lang) for f in gen.find_seed_files(lang) for t, c in gen.read_seeds(f)] for lang in ('en', 'pl')}
    for lang in typos:
        stats(f'seed {lang}', typos[lang])
    stats('seed en + pl (the weights are shared by both languages)', typos['en'] + typos['pl'])


if __name__ == '__main__':
    main()
