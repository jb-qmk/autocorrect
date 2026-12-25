#!/usr/bin/env python3
"""My own vocabulary, from what I typed in chats (user messages only).

Run from the working folder:  python3 /path/to/tools/own_words.py [--source claude] [--path DIR] --name NAME

One source, one file. Sources:
  claude   Claude Code logs, ~/.claude/projects/*/*.jsonl, or DIR/*/*.jsonl with --path.
  chatgpt  unpacked ChatGPT export, DIR/conversations.json; --path required. Skips voice messages, long ones
           (mostly pasted) and word lists.
NAME identifies the source, e.g. the machine.

1. own_<NAME>.txt: word counts of this source. A rerun keeps the larger count of each word, so logs that rotated away
   are not lost. gen.py adds up every own_<NAME>.txt (independent sources), and boosts the frequency of the words
   in them.
2. stems_en.txt: English words I inflect the Polish way ("tasków" -> task). Only appended to, so it can be
   edited by hand: '#' in front of a wrong word keeps it out, a missing word is a new line.
3. out/own_candidates.tsv: unknown words one edit away from a known one: probably my typos, to pick seeds from.
   count, typo, guessed word, kind of edit, language, log10 frequency of the guess
   Counted from this run only. Overwritten on every run: notes written into it are lost.
"""

import argparse
import collections
import glob
import html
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
# English words I inflect the Polish way (task -> tasków, taskiem). gen.py never makes a typo out of such a form,
# own_words.py never lists it as a candidate.
# Syntax: one word per line. From a '#' after the word on, the line is only a comment:
# own_words.py writes there the form it found.
# The forms are made from POLISH_ENDINGS in gen.py, so list the word once, not its forms.
# To turn a word off, comment it out with '#' in front. own_words.py then does not add it again.
"""


def text_only(m):
    for pattern, repl in TEXT_ONLY:
        m = pattern.sub(repl, m)
    return m


def claude_messages(path):
    for log in glob.glob(os.path.join(os.path.expanduser(path), '*/*.jsonl')):
        for line in open(log, encoding='utf-8', errors='replace'):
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
                yield text_only(m)


# A ChatGPT export has no marker for pasted text. A long message is mostly a paste; a word list (AutoHotkey
# hotstrings, tab-separated pairs) is generated, its typos are not mine.
GPT_LONG = 2000
GPT_LIST = re.compile(r'::\w+::\w+|^\s*\w+\t\w+', re.M)


def chatgpt_messages(path):
    """Unpacked ChatGPT export: PATH/conversations.json. Other files of the export are not read."""
    for c in json.load(open(os.path.join(os.path.expanduser(path), 'conversations.json'), encoding='utf-8')):
        for node in c.get('mapping', {}).values():
            o = node.get('message')
            if not o or o['author']['role'] != 'user' or (o.get('metadata') or {}).get('bidi_voice_mode_message'):
                continue    # voice: transcribed, not typed
            parts = o['content'].get('parts') or []
            if any(isinstance(p, dict) and p.get('content_type') == 'audio_transcription' for p in parts):
                continue
            m = '\n'.join(p for p in parts if isinstance(p, str))
            if len(m) <= GPT_LONG and not GPT_LIST.search(m):
                yield text_only(html.unescape(m))


SOURCES = {'claude': (claude_messages, '~/.claude/projects'), 'chatgpt': (chatgpt_messages, None)}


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
    pos = [i for i, c in enumerate(t) if c in gen.RALT_LETTER_TO_KEY or c in gen.KEY_TO_RALT_LETTER]
    for i in pos:
        for j in [None] + pos:
            s = list(t)
            for k in {i, j} - {None}:
                s[k] = gen.RALT_LETTER_TO_KEY.get(s[k]) or gen.KEY_TO_RALT_LETTER[s[k]]
            out.setdefault(''.join(s), 'alt')
    out.pop(t, None)
    return out


def known(t):
    return gen.FREQUENCY['pl'].get(t, 0) >= 10 or gen.FREQUENCY['en'].get(t, 0) >= 30 or t in gen.INFLECTED_FORMS


def add_stems(counts):
    """Appends to stems_en.txt the English words that my unknown words are Polish forms of."""
    skip = {s for stems in gen.read_stems() for s in stems}
    stem_of = {}
    for s, f in gen.FREQUENCY['en'].items():
        if f >= STEM_MIN and len(s) >= 3 and s not in skip and f > gen.FREQUENCY['pl'].get(s, 0):
            # No bare -e: "moste", "chenge" are typos far more often than plurals.
            for form in gen.make_polish_forms(s) - {s + 'e'}:
                if f > gen.FREQUENCY['en'].get(stem_of.get(form), 0):
                    stem_of[form] = s
    new = {}
    for t, n in counts.most_common():
        if not known(t) and t in stem_of:
            new.setdefault(stem_of[t], t)
    if new:
        header = '' if os.path.exists(gen.STEMS_FILE) else STEMS_HEADER
        with open(gen.STEMS_FILE, 'a', encoding='utf-8') as out:
            out.write(header + ''.join(f'{s}\t# {t}\n' for s, t in new.items()))
        gen.INFLECTED_FORMS.update(form for s in new for form in gen.make_polish_forms(s))
    return new


def save_counts(path, counts):
    for w, n in gen.read_counts(path).items() if os.path.exists(path) else ():
        counts[w] = max(counts[w], n)
    with open(path, 'w', encoding='utf-8') as out:
        for w, n in counts.most_common():
            out.write(f'{w} {n}\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', choices=SOURCES, default='claude')
    parser.add_argument('--path', help='Folder with the source data; default depends on the source')
    parser.add_argument('--name', required=True, help='Identifies the source; its counts are written to own_<name>.txt')
    args = parser.parse_args()
    read, default_path = SOURCES[args.source]
    if not (args.path or default_path):
        parser.error(f'--source {args.source} needs --path')
    counts = collections.Counter(w for m in read(args.path or default_path) for w in WORD.findall(m) if w.islower())
    os.makedirs('out', exist_ok=True)
    save_counts(f'own_{args.name}.txt', collections.Counter(counts))
    stems = add_stems(counts)

    found = []
    for t, n in counts.items():
        if len(t) < 3 or known(t):
            continue
        guesses = [(gen.FREQUENCY[lang].get(c, 0), c, kind, lang) for c, kind in edits(t).items() for lang in ('pl', 'en')]
        f, c, kind, lang = max(guesses)
        if f >= 300:
            found.append((n, t, c, kind, lang, round(math.log10(f), 1)))
    found.sort(key=lambda r: (-r[0], r[1]))
    with open('out/own_candidates.tsv', 'w', encoding='utf-8') as out:
        for r in found:
            out.write('\t'.join(map(str, r)) + '\n')
    print(f'{sum(counts.values())} words typed, {len(counts)} different, {len(found)} typo candidates')
    if stems:
        print(f'{len(stems)} new in {gen.STEMS_FILE}, check them: ' + ', '.join(f'{s} ({t})' for s, t in stems.items()))


if __name__ == '__main__':
    main()
