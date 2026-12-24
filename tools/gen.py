#!/usr/bin/env python3
"""Typo list generator for Polish (Programmer's layout, RightAlt letters) and English.

Run from the working folder (it holds the inputs and receives the output)

1. words_pl.txt / words_en.txt: the words to protect, picked from dict/*_wordfreq.txt (made from the wordfreq package when missing). gen.py only appends to them
   (when WORD_COUNT grows), so they can be edited by hand: delete a line to drop a word, add a line to add one,
   '#' starts a comment.
2. out/typos_pl.tsv, out/typos_en.tsv: typo, word, kind of mistake. Tab-separated, best ranked first.
3. out/report.txt: which typos of the seed*.tsv files (made in real life) the output covers, at several sizes.
4. real_pl.txt / real_en.txt: words that look like typos of other words. Kept by hand, see REAL_HEADER.
   out/real_pl_new.txt, out/real_en_new.txt: the typos of the output that are words and are not listed there yet.
"""

import collections
import glob
import os
import tomllib

CONFIG_FILE = 'gen.toml'
CONFIG = tomllib.load(open(CONFIG_FILE, 'rb')) if os.path.exists(CONFIG_FILE) else {}
SETTINGS = set()


def setting(name, default):
    """The value from gen.toml in the working folder, else the default. A table is merged key by key."""
    SETTINGS.add(name)
    if isinstance(default, dict):
        unknown = set(CONFIG.get(name, {})) - set(default)
        if unknown:
            raise SystemExit(f'{CONFIG_FILE}: unknown key(s) in [{name}]: {", ".join(sorted(unknown))}')
        return {**default, **CONFIG.get(name, {})}
    return CONFIG.get(name, default)


ALT = {'ą': 'a', 'ć': 'c', 'ę': 'e', 'ł': 'l', 'ń': 'n', 'ó': 'o', 'ś': 's', 'ż': 'z', 'ź': 'x'}
BACK = {v: k for k, v in ALT.items()}
ALTABLE = set(ALT.values())

MIN_LEN, MAX_LEN = 2, 16
# Shorter words get only RightAlt mistakes: "sie", "żę". A letter mistake in them would hit another word.
LETTER_MIN_LEN = 4
WORD_COUNT = setting('word_count', {'pl': 60000, 'en': 20000})
# Size of out/typos_<lang>.tsv. None: every typo of every word.
TYPO_COUNT = setting('typo_count', {'pl': 32000, 'en': 8000})
# Sizes compared in the report, as a fraction of TYPO_COUNT.
REPORT_SCALE = (0.125, 0.25, 0.5, 1, 2, None)
PL_LETTERS = set('abcdefghijklmnoprstuwyz') | set(ALT)
EN_LETTERS = set('abcdefghijklmnopqrstuvwxyz')

# How likely one typo of each kind is, relative to one transposition. Counted from real typos (calibrate.py).
# The RightAlt kinds have few samples.
WEIGHT = setting('weight', {'swap': 1.0, 'miss': 1.0, 'extend': 3.9, 'drop': 3.4, 'strip': 1.2, 'shift': 0.75,
                            'double': 0.1, 'insert': 0.03, 'subst': 0.03, 'vowel': 0.6})
# Letter mistakes never touch the first letter: the start of a word is typed deliberately.
# RightAlt mistakes can happen anywhere.
PROTECTED = 1
ALT_KINDS = {'strip', 'drop', 'shift', 'extend'}

# A typo is a real word when its own language uses it at least this often relative to the target.
# Polish web text is full of words typed without RightAlt ("moze"), so those forms get more room.
REAL_RATIO = setting('real_ratio', 0.02)
REAL_RATIO_ALT = setting('real_ratio_alt', 0.15)
# Or when the other language uses it at least this often (per billion words) and more than its own language.
REAL_OTHER = setting('real_other', 300)

# A typo of the output is offered for real_<lang>.txt when a spelling dictionary knows it and wordfreq counts it at
# least this often (per billion words). Rarer ones stay typos without being offered.
REAL_FLOOR = setting('real_floor', 300)
REAL_HEADER = """\
# Words that look like typos of other words, but are words: gen.py never makes a typo out of a word listed here.
# One word per line. A number after it (uses per billion words) and a comment after a '#' are optional.
# With '#' in front, the word stays a typo and gen.py does not offer it again.
# gen.py offers the words it finds in out/real_{lang}_new.txt: move their lines here, with or without '#' in front.
"""

ROWS = ('qwertyuiop', 'asdfghjkl', 'zxcvbnm')
NEAR = collections.defaultdict(set)
for r, row in enumerate(ROWS):
    for i, c in enumerate(row):
        for rr, ii in ((r, i - 1), (r, i + 1), (r - 1, i), (r - 1, i + 1), (r + 1, i - 1), (r + 1, i)):
            if 0 <= rr < len(ROWS) and 0 <= ii < len(ROWS[rr]):
                NEAR[c].add(ROWS[rr][ii])


def load_dict(path):
    freq = {}
    for line in open(path, encoding='utf-8'):
        p = line.split()
        if len(p) == 2:
            freq[p[0]] = int(p[1])
    return freq


# Each use of a word in my own messages (own_<name>.txt, counted by own_words.py) adds this much frequency.
# Only for words already known: my typos are in there too.
OWN_BOOST = setting('own_boost', 10000)
OWN_KNOWN = setting('own_known', 100)

if set(CONFIG) - SETTINGS:
    raise SystemExit(f'{CONFIG_FILE}: unknown setting(s): {", ".join(sorted(set(CONFIG) - SETTINGS))}')

def wordfreq_file(lang):
    """dict/<lang>_wordfreq.txt, exported from the wordfreq package (needs it) when missing. Frequency per billion."""
    path = f'dict/{lang}_wordfreq.txt'
    if not os.path.exists(path):
        from wordfreq import get_frequency_dict
        os.makedirs('dict', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as out:
            for w, f in sorted(get_frequency_dict(lang, 'large').items(), key=lambda x: -x[1]):
                n = round(f * 1e9)
                if n >= 1 and w.isalpha():
                    out.write(f'{w} {n}\n')
    return path


FREQ = {lang: load_dict(wordfreq_file(lang)) for lang in ('pl', 'en')}

# English words inflected the Polish way ("tasków", "commitem", "jirą") are words, never typos.
# stems_en.txt lists the English words: own_words.py appends the ones it finds in my messages.
STEMS = 'stems_en.txt'
ENDINGS = ('a', 'u', 'owi', 'em', 'iem', 'ie', 'y', 'i', 'e', 'ów', 'om', 'ami', 'ach',    # task: tasków, taskiem
           'ek', 'ka', 'ki', 'kę', 'ką',                                                    # label: labelek
           'ować', 'uje', 'uję', 'ują', 'ował', 'owany', 'owanie', 'owy', 'owa', 'owe')     # commit: commitować
SOFT = {'r': 'rze', 'd': 'dzie', 't': 'cie'}    # docker: dockerze, build: buildzie, commit: commicie


def inflections(stem):
    out = {stem + e for e in ENDINGS}
    if stem[-1] == 'a':
        out = {stem[:-1] + e for e in ('y', 'i', 'ę', 'ą', 'om', 'ami', 'ach')}    # jira: jiry, jirą
    if stem[-1] == 'e':
        out |= {stem[:-1] + e for e in ENDINGS}    # release: releasu, merge: mergować
    if stem[-1] in SOFT:
        out.add(stem[:-1] + SOFT[stem[-1]])
    return out


def load_stems():
    """(stems in use, stems commented out with '#')"""
    used, dropped = [], []
    if os.path.exists(STEMS):
        for line in open(STEMS, encoding='utf-8'):
            line = line.strip()
            word = line.lstrip('#').split('#', 1)[0].split()
            if len(word) == 1:
                (dropped if line.startswith('#') else used).append(word[0].lower())
    return used, dropped


INFLECTED = {form for stem in load_stems()[0] for form in inflections(stem)}


def load_real(lang):
    """real_<lang>.txt, made when missing -> (words that are never typos, words kept as typos: '#' in front)"""
    path = f'real_{lang}.txt'
    if not os.path.exists(path):
        open(path, 'w', encoding='utf-8').write(REAL_HEADER.format(lang=lang))
    real, typos = set(), set()
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        p = line.lstrip('#').split('#', 1)[0].split()
        if p and p[0].isalpha() and (len(p) == 1 or len(p) == 2 and p[1].isdigit()):
            (typos if line.startswith('#') else real).add(p[0].lower())
    return real, typos


# A word is judged once, whichever of the two files lists it.
REAL, REAL_TYPOS = (set().union(*sets) for sets in zip(*(load_real(lang) for lang in ('pl', 'en'))))
OTHER = {'pl': 'en', 'en': 'pl'}
LETTERS = {'pl': PL_LETTERS, 'en': EN_LETTERS}


def add_own_words():
    """own_<name>.txt: counts of independent sources (made by own_words.py), so they add up."""
    totals = collections.Counter()
    for path in sorted(glob.glob('own_*.txt')):
        totals.update(load_dict(path))
    for w, n in totals.items():
        lang = max(FREQ, key=lambda lang: FREQ[lang].get(w, 0))
        if FREQ[lang].get(w, 0) >= OWN_KNOWN:
            FREQ[lang][w] += OWN_BOOST * n
    if totals:
        for lang in FREQ:
            FREQ[lang] = dict(sorted(FREQ[lang].items(), key=lambda x: -x[1]))


add_own_words()


def to_keys(w):
    return [(ALT[c], 1) if c in ALT else (c, 0) for c in w]


def from_keys(ks):
    return ''.join(BACK[k] if a and k in BACK else k for k, a in ks)


def variants(w, letters):
    """typo -> kind of mistake"""
    ks, n, out = to_keys(w), len(w), {}

    def add(kind, k2, first):
        s = from_keys(k2)
        if kind not in ALT_KINDS and (first < PROTECTED or n < LETTER_MIN_LEN):
            return
        if s != w and s not in out:
            out[s] = kind

    alts = [i for i, (_, a) in enumerate(ks) if a]
    if alts:
        add('strip', [(k, 0) for k, _ in ks], min(alts))
        for i in alts:
            k4 = list(ks); k4[i] = (ks[i][0], 0); add('drop', k4, i)
            for j in (i - 1, i + 1):
                if 0 <= j < n and ks[j][0] in ALTABLE and not ks[j][1]:
                    k2 = list(ks); k2[i] = (ks[i][0], 0); k2[j] = (ks[j][0], 1); add('shift', k2, min(i, j))
                    k3 = list(ks); k3[j] = (ks[j][0], 1); add('extend', k3, j)
    for i in range(n - 1):
        if ks[i] != ks[i + 1]:
            k2 = list(ks); k2[i], k2[i + 1] = k2[i + 1], k2[i]; add('swap', k2, i)
    if n >= 5:
        for i in range(n):
            add('miss', ks[:i] + ks[i + 1:], i)
    for i in range(n):
        if (i + 1 >= n or ks[i + 1] != ks[i]) and (i == 0 or ks[i - 1] != ks[i]):
            add('double', ks[:i + 1] + ks[i:], i)
    # A neighbouring key pressed together with the intended one: before or after it.
    for i in range(n):
        for c in NEAR[ks[i][0]]:
            if c in letters:
                add('insert', ks[:i] + [(c, 0)] + ks[i:], i)
                add('insert', ks[:i + 1] + [(c, 0)] + ks[i + 1:], i + 1)
                add('subst', ks[:i] + [(c, 0)] + ks[i + 1:], i)
    # a and e mixed up ("tamplate", "jekiś"): not neighbours, but a frequent mistake of mine.
    for i, (k, a) in enumerate(ks):
        if k in 'ae':
            add('vowel', ks[:i] + [('ea'[k == 'e'], a)] + ks[i + 1:], i)
    return out


def is_real_word(typo, lang, target_freq, kind):
    own = FREQ[lang].get(typo, 0)
    other = FREQ[OTHER[lang]].get(typo, 0)
    ratio = REAL_RATIO_ALT if kind in ALT_KINDS else REAL_RATIO
    return (own > ratio * target_freq or (other >= REAL_OTHER and other > own) or typo in INFLECTED
            or typo in REAL)


def surviving_variants(w, lang):
    f = FREQ[lang].get(w, 1)
    return {t: k for t, k in variants(w, LETTERS[lang]).items() if not is_real_word(t, lang, f, k)}


def usable(w, lang):
    return MIN_LEN <= len(w) <= MAX_LEN and set(w) <= LETTERS[lang]


def pick_words(lang):
    picked = []
    for w in FREQ[lang]:    # the dictionary is sorted by frequency
        if usable(w, lang) and surviving_variants(w, lang):
            picked.append(w)
            if len(picked) == WORD_COUNT[lang]:
                break
    return picked


def words_file(lang):
    path = f'words_{lang}.txt'
    lines = open(path, encoding='utf-8').read().splitlines() if os.path.exists(path) else []
    done = max((int(l.split()[-1]) for l in lines if l.startswith('# generated up to ')), default=0)
    if done < WORD_COUNT[lang]:
        with open(path, 'a', encoding='utf-8') as out:
            if not lines:
                out.write(f'# Most frequent words, {MIN_LEN}-{MAX_LEN} letters, frequency per billion words from '
                          f'dict/{lang}_wordfreq.txt.\n# Delete what you never type, add what is missing. '
                          f'gen.py only appends here, when WORD_COUNT grows.\n')
            out.write(f'# generated up to {WORD_COUNT[lang]}\n')
            for w in pick_words(lang)[done:]:
                out.write(f'{w}\t{FREQ[lang][w]}\n')
        lines = open(path, encoding='utf-8').read().splitlines()
    words = []
    for line in lines:
        line = line.split('#', 1)[0].strip()
        if line:
            words.append(line.split()[0].lower())
    return words


def typos_all(lang, words):
    """All unambiguous typos of the words, best first: (score, typo, word, kind)."""
    targets = set(words)
    # Ambiguity is judged against every word that could outrank a target, not only the chosen ones.
    floor = min(FREQ[lang].get(w, 1) for w in targets) * min(WEIGHT.values()) / 10
    top2 = {}
    for w in [w for w, f in FREQ[lang].items() if f >= floor and usable(w, lang)] + [w for w in targets
                                                                                      if w not in FREQ[lang]]:
        f = FREQ[lang].get(w, 1)
        for t, kind in surviving_variants(w, lang).items():
            hit = (f * WEIGHT[kind], w, kind)
            cur = top2.get(t)
            if cur is None:
                top2[t] = [hit, None]
            elif hit > cur[0]:
                cur[1] = cur[0]; cur[0] = hit
            elif cur[1] is None or hit > cur[1]:
                cur[1] = hit
    rows = []
    for t, (best, second) in top2.items():
        if best[1] not in targets:
            continue
        if second and second[0] * 10 > best[0]:
            continue    # two plausible targets: a replacement would be a guess
        rows.append((best[0], t, best[1], best[2]))
    rows.sort(reverse=True)
    return rows


def seed_files(lang):
    return sorted(f for f in os.listdir('.') if f.startswith('seed') and f.endswith(f'_{lang}.tsv'))


def seeds(path):
    out = []
    for line in open(path, encoding='utf-8'):
        p = line.split('#', 1)[0].split()
        if len(p) >= 2:
            out.append((p[0], p[1]))
    return out


# Morfeusz knows archaic, dialect and rare forms too: as typos they are more likely than as words.
RARE_FORMS = ('daw.', 'przest.', 'gwar.', 'hist.', 'rzad.')


def polish_speller():
    import morfeusz2
    analyser = morfeusz2.Morfeusz()

    def is_word(interpretation):
        _, lemma, tag, _, qualifiers = interpretation
        lemma = lemma.split(':')[0]
        return (tag != 'ign' and not tag.startswith('brev') and lemma == lemma.lower()    # no names
                and not any(rare in q for q in qualifiers for rare in RARE_FORMS))

    def known(word):
        # Morfeusz may cut a word into segments ("byłem": "był" + "em"): every segment has to be a word.
        analyses = analyser.analyse(word)
        reached = {0}
        for start, end, interpretation in analyses:
            if start in reached and is_word(interpretation):
                reached.add(end)
        return max(end for _, end, _ in analyses) in reached

    return known


def english_speller():
    from spylls.hunspell import Dictionary
    return Dictionary.from_files('en_US').lookup


def offer_real(spellers, chosen):
    """Writes out/real_<lang>_new.txt -> how many words each holds.

    Both spellers check the typos of both languages ("cos" is a typo of the Polish "coś" and an English word).
    A word of both languages is offered once, for the language that uses it more."""
    offered = {lang: {} for lang in spellers}
    for rows in chosen.values():
        for _, typo, word, kind in rows:
            if typo in REAL_TYPOS:
                continue
            homes = [(FREQ[lang].get(typo, 0), lang) for lang in spellers]
            homes = [(freq, lang) for freq, lang in homes if freq >= REAL_FLOOR and spellers[lang](typo)]
            if homes:
                freq, lang = max(homes)
                offered[lang][typo] = (freq, word, kind)
    for lang, words in offered.items():
        with open(f'out/real_{lang}_new.txt', 'w', encoding='utf-8') as out:
            for typo, (freq, word, kind) in sorted(words.items(), key=lambda x: (-x[1][0], x[0])):
                out.write(f'{typo}\t{freq}\t# -> {word} ({kind})\n')
    return {lang: len(words) for lang, words in offered.items()}


def size(lang, scale):
    return None if scale is None or TYPO_COUNT[lang] is None else int(TYPO_COUNT[lang] * scale)


def main():
    spellers = {'pl': polish_speller(), 'en': english_speller()}    # first: a missing package fails at once
    words = {lang: words_file(lang) for lang in ('pl', 'en')}
    every = {lang: typos_all(lang, words[lang]) for lang in ('pl', 'en')}
    # The same typo from both languages (e.g. "prbolem"): kept once if it means the same word, dropped otherwise.
    targets = collections.defaultdict(set)
    for rows in every.values():
        for _, t, w, _ in rows:
            targets[t].add(w)
    every = {lang: [r for r in rows if len(targets[r[1]]) == 1] for lang, rows in every.items()}
    chosen = {lang: every[lang][:size(lang, 1)] for lang in every}

    os.makedirs('out', exist_ok=True)
    for lang in ('pl', 'en'):
        with open(f'out/typos_{lang}.tsv', 'w', encoding='utf-8') as out:
            for _, t, w, kind in chosen[lang]:
                out.write(f'{t}\t{w}\t{kind}\n')

    offered = offer_real(spellers, chosen)
    report = [f'typos that are words: {len(REAL)} listed in real_*.txt as words, {len(REAL_TYPOS)} as typos, '
              + ', '.join(f'{n} new in out/real_{lang}_new.txt' for lang, n in offered.items())]
    for lang in ('pl', 'en'):
        rows = chosen[lang]
        kinds = collections.Counter(r[3] for r in rows)
        report.append(f'{lang}: {len(words[lang])} words ({len({r[2] for r in rows})} with a typo in the output), '
                      f'{len(rows)} typos of {len(every[lang])}, {dict(kinds.most_common())}')
        rank = {t: (i, w) for i, (_, t, w, _) in enumerate(every[lang])}
        sizes = [size(lang, s) for s in REPORT_SCALE]
        names = seed_files(lang)
        width = max(map(len, names), default=0) + 4
        report.append('  seeds found among the first N typos of the list:')
        report.append(' ' * (2 + width) + ''.join(f'{s or "all":>7}' for s in sizes) + f'{"seeds":>8}')
        for path in names:
            pairs = seeds(path)
            counts = [sum(1 for t, c in pairs if t in rank and rank[t][1] == c and (s is None or rank[t][0] < s))
                      for s in sizes]
            report.append(f'  {path:<{width}}' + ''.join(f'{n:>7}' for n in counts) + f'{len(pairs):>8}')
        for path in seed_files(lang):
            missing = []
            for t, c in seeds(path):
                if t in rank and rank[t][1] == c and rank[t][0] < (size(lang, 1) or len(rank)):
                    continue
                v = variants(c, LETTERS[lang])
                if c not in words[lang]:
                    why = 'word not in words file'
                elif not usable(c, lang):
                    why = 'length'
                elif t not in v:
                    why = 'kind of mistake not modelled'
                elif is_real_word(t, lang, FREQ[lang].get(c, 1), v[t]):
                    why = f'typo is a real word ({v[t]})'
                elif t in rank and rank[t][1] == c:
                    why = f'below the typo_count cut (rank {rank[t][0]}, {v[t]})'
                elif t in rank:
                    why = f'goes to {rank[t][1]} instead ({v[t]})'
                else:
                    why = f'ambiguous ({v[t]})'
                missing.append(f'    {t} -> {c}: {why}')
            report.append(f'  {path} missing at size {size(lang, 1)}:')
            report.extend(missing)
    open('out/report.txt', 'w', encoding='utf-8').write('\n'.join(report) + '\n')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
