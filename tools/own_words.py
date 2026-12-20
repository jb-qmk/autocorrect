#!/usr/bin/env python3
"""My own vocabulary, from what I typed to Claude Code (~/.claude/projects/*/*.jsonl, user messages only).

Run from the working folder, as gen.py:  python3 /path/to/tools/own_words.py

1. out/own.txt: word counts on this host. gen.py boosts the frequency of the words in own.txt, which is kept by hand:
   this script never writes to it.
2. stems_en.txt: English words I inflect the Polish way ("tasków" -> task). Only appended to, so it can be
   edited by hand: '#' in front of a wrong word keeps it out, a missing word is a new line.
3. out/own_candidates.tsv: unknown words one edit away from a known one: probably my typos, to pick seeds from.
   count, typo, guessed word, kind of edit, language, log10 frequency of the guess
   Overwritten on every run: notes written into it are lost.
"""

import collections
import glob
import json
import math
import os
import re

import gen

TEXT_ONLY = [
    (re.compile(r'<pasted_content.*?</pasted_content[^>]*>', re.S), ' '),
    (re.compile(r'```.*?```', re.S), ' '),
    (re.compile(r'`[^`]*`'), ' '),
    (re.compile(r'\S*[/\\_=.]\S*'), ' '),    # paths, identifiers, urls
]
WORD = re.compile(r'(?<![\w-])[^\W\d_]+(?![\w-])')
LETTERS = 'aąbcćdeęfghijklłmnńoóprsśtuwyzźżqvx'
# How frequent (per billion words) an English word must be to count as the stem of a Polish form.
STEM_MIN = 1000
STEMS_HEADER = """\
# English words I inflect the Polish way: task -> tasków, taskiem. gen.py never makes a typo out of such a form,
# own_words.py never lists it as a candidate. own_words.py appends the words found in my messages (with the form).
# A wrong one: put '#' in front of it and it stays out. A missing one: add a line.
"""


def messages():
    for path in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
        for line in open(path, encoding='utf-8', errors='replace'):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get('type') != 'user' or o.get('isMeta'):
                continue
            c = o.get('message', {}).get('content')
            parts = [c] if isinstance(c, str) else [p.get('text', '') for p in c or []
                                                    if isinstance(p, dict) and p.get('type') == 'text']
            for m in parts:
                if m.lstrip().startswith('<') or 'This session is being continued' in m:
                    continue    # tool output, reminders, summaries: not typed by me
                for pattern, repl in TEXT_ONLY:
                    m = pattern.sub(repl, m)
                yield m


def edits(t):
    out = {}
    n = len(t)
    for i in range(n):
        out.setdefault(t[:i] + t[i + 1:], 'insert')
        if i < n - 1:
            out.setdefault(t[:i] + t[i + 1] + t[i] + t[i + 2:], 'swap')
        for c in LETTERS:
            out.setdefault(t[:i] + c + t[i:], 'miss')
            out.setdefault(t[:i] + c + t[i + 1:], 'subst')
    pos = [i for i, c in enumerate(t) if c in gen.ALT or c in gen.BACK]
    for i in pos:
        for j in [None] + pos:
            s = list(t)
            for k in {i, j} - {None}:
                s[k] = gen.ALT.get(s[k]) or gen.BACK[s[k]]
            out.setdefault(''.join(s), 'alt')
    out.pop(t, None)
    return out


def known(t):
    return gen.FREQ['pl'].get(t, 0) >= 10 or gen.FREQ['en'].get(t, 0) >= 30 or t in gen.INFLECTED


def add_stems(counts):
    """Appends to stems_en.txt the English words that my unknown words are Polish forms of."""
    skip = {s for stems in gen.load_stems() for s in stems}
    stem_of = {}
    for s, f in gen.FREQ['en'].items():
        if f >= STEM_MIN and len(s) >= 3 and s not in skip and f > gen.FREQ['pl'].get(s, 0):
            # No bare -e: "moste", "chenge" are typos far more often than plurals.
            for form in gen.inflections(s) - {s + 'e'}:
                if f > gen.FREQ['en'].get(stem_of.get(form), 0):
                    stem_of[form] = s
    new = {}
    for t, n in counts.most_common():
        if not known(t) and t in stem_of:
            new.setdefault(stem_of[t], t)
    if new:
        header = '' if os.path.exists(gen.STEMS) else STEMS_HEADER
        with open(gen.STEMS, 'a', encoding='utf-8') as out:
            out.write(header + ''.join(f'{s}\t# {t}\n' for s, t in new.items()))
        gen.INFLECTED.update(form for s in new for form in gen.inflections(s))
    return new


def main():
    counts = collections.Counter(w for m in messages() for w in WORD.findall(m) if w.islower())
    os.makedirs('out', exist_ok=True)
    with open('out/own.txt', 'w', encoding='utf-8') as out:
        for w, n in counts.most_common():
            out.write(f'{w} {n}\n')
    stems = add_stems(counts)

    found = []
    for t, n in counts.items():
        if len(t) < 3 or known(t):
            continue
        guesses = [(gen.FREQ[lang].get(c, 0), c, kind, lang) for c, kind in edits(t).items() for lang in ('pl', 'en')]
        f, c, kind, lang = max(guesses)
        if f >= 300:
            found.append((n, t, c, kind, lang, round(math.log10(f), 1)))
    found.sort(key=lambda r: (-r[0], r[1]))
    with open('out/own_candidates.tsv', 'w', encoding='utf-8') as out:
        for r in found:
            out.write('\t'.join(map(str, r)) + '\n')
    print(f'{sum(counts.values())} words typed, {len(counts)} different, {len(found)} typo candidates')
    if stems:
        print(f'{len(stems)} new in {gen.STEMS}, check them: ' + ', '.join(f'{s} ({t})' for s, t in stems.items()))


if __name__ == '__main__':
    main()
