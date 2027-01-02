#!/usr/bin/env python3
"""Counts how probable each kind of mistake is, from the typos made in real life (seed*.tsv).

Run it from the working folder:

    python3 /path/to/tools/calibrate.py

It prints one table per language and one for all languages together. The last column of the last table is
copied by hand into [weight] in gen.toml: gen.py uses the same weights for every language.

How a weight is counted, for one kind of mistake:
    made      how many of the seed typos are mistakes of this kind
    possible  how many typos of this kind gen.py makes out of the same seed words
    weight    made / possible, divided by the same ratio for 'swap'. So 'swap' always has the weight 1.
"""

import collections

import gen

NOT_MODELLED = '-'    # a seed typo that gen.py makes with none of its kinds of mistake


def print_weights(title, seeds):
    """seeds: [(typo, word, language)]"""
    made, possible = collections.Counter(), collections.Counter()
    for typo, word, lang in seeds:
        typos_of_word = gen.make_typos(word, gen.ALPHABET[lang])
        made[typos_of_word.get(typo, NOT_MODELLED)] += 1
        for kind in typos_of_word.values():
            possible[kind] += 1

    total = sum(made.values())
    swap_ratio = made['swap'] / possible['swap']
    print(f'{title}: {total} typos, not modelled {made[NOT_MODELLED] / total:.0%}')
    print('  kind    made share weight')
    for kind in sorted(possible, key=lambda kind: -made[kind]):
        share = made[kind] / total
        weight = made[kind] / possible[kind] / swap_ratio
        print(f'  {kind:7} {made[kind]:4} {share:4.0%}  {weight:5.2f}')


def main():
    seeds = {lang: [(typo, word, lang) for path in gen.find_seed_files(lang) for typo, word in gen.read_seeds(path)]
             for lang in sorted(gen.LANGUAGES)}
    for lang in seeds:
        print_weights(f'seed {lang}', seeds[lang])
    if len(seeds) > 1:
        all_seeds = [seed for lang in seeds for seed in seeds[lang]]
        print_weights(f'seed {" + ".join(seeds)} (the weights are shared by all languages)', all_seeds)


if __name__ == '__main__':
    main()
