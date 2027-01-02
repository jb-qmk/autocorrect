#!/usr/bin/env python3
"""Collects the vocabulary from text samples (example: chats).

Run it from the working folder:

    python3 /path/to/tools/own_words.py --name NAME --source claude|chatgpt [--path DIR]

NAME identifies the source of the messages, for example the machine or chat name.
  One source, one own_<NAME>.txt.
  Important only if there are several own words sources (different chats, messages store).

Sources:
    claude    Claude Code logs: ~/.claude/projects/*/*.jsonl, or DIR/*/*.jsonl with --path
    chatgpt   an unpacked ChatGPT export: DIR/conversations.json. --path is required

claude, chatgpt: Only the messages with the role "user" are read. Pasted text, code, paths, voice messages are skipped.

Writes:
    own_<NAME>.txt          word, and how many times it was typed. A rerun keeps the larger count of each word, so
                            logs deleted in the meantime do not lower the counts. gen.py adds up all own_*.txt files
                            and raises the frequency of the words in them.
    stems_en.txt            English words found with Polish endings ("tasków" -> task). Only appended to.
                            Format: see read_word_list in gen.py.
    out/own_candidates.tsv  unknown words one mistake away from a known word. They are probably typos: seeds are
                            picked from them by hand. Columns: how many times typed, typo, guessed word, kind of
                            mistake, language of the guess, log10 of the frequency of the guess.
                            Temporary file: made from this run only and overwritten by every run.
"""

import argparse
import collections
import glob
import html
import json
import math
import os
import re
import sys
from typing import NamedTuple

import gen

OUTPUT_FOLDER = 'out'

# ---- Settings ----------------------------------------------------------------------------------
# "Frequency" means the same as in gen.py: how many times a word occurs in a billion words of text.

# A typed word with at least this frequency in a language is a known word, not a typo.
KNOWN_WORD_MIN_FREQUENCY = {'pl': 10}
KNOWN_WORD_MIN_FREQUENCY_OF_OTHER_LANGUAGES = 30

# A shorter unknown word is not checked for being a typo.
TYPO_MIN_LENGTH = 3

# An unknown word is a probable typo when a word one mistake away from it has at least this frequency.
GUESS_MIN_FREQUENCY = 300

# An English word is the stem of a Polish form ("tasków" -> task) only when it is at least this frequent and long.
STEM_MIN_FREQUENCY = 1000
STEM_MIN_LENGTH = 3

# A ChatGPT export does not mark pasted text. A longer message is treated as pasted.
CHATGPT_TYPED_MAX_LENGTH = 2000
# A message with a word list (AutoHotkey hotstrings, pairs separated by a tab) holds typos made on purpose.
CHATGPT_WORD_LIST = re.compile(r'::\w+::\w+|^\s*\w+\t\w+', re.M)

# Parts of a message that were not typed by hand. They are removed before the words are counted.
NOT_TYPED = [
    re.compile(r'<pasted_content.*?</pasted_content[^>]*>', re.S),
    re.compile(r'```.*?```', re.S),     # code block
    re.compile(r'`[^`]*`'),             # inline code
    re.compile(r'\S*[/\\_=.]\S*'),      # path, identifier, url
]

# A word: letters only, with no letter, digit, '_' or '-' next to it.
WORD = re.compile(r'(?<![\w-])[^\W\d_]+(?![\w-])')

# The letters tried when a letter is added to an unknown word or replaced in it.
LETTERS = sorted(gen.KEYBOARD_LETTERS)

STEMS_HEADER = """\
# English words used with Polish endings (task -> tasków, taskiem). gen.py never makes a typo out of such a form,
# own_words.py never lists it as a candidate.
# One word per line. The text after a '#' is a comment: own_words.py writes there the form it found.
# The forms are made from POLISH_ENDINGS in gen.py, so list the word once, not its forms.
# With '#' in front, the word is switched off, and own_words.py does not add it again.
"""


# ---- Reading the messages ----------------------------------------------------------------------

def remove_untyped_text(message):
    for pattern in NOT_TYPED:
        message = pattern.sub(' ', message)
    return message


def read_claude_messages(path):
    """Yields the text of every message the user typed, from Claude Code logs: PATH/*/*.jsonl"""
    for log_path in glob.glob(os.path.join(os.path.expanduser(path), '*/*.jsonl')):
        unreadable_lines = 0
        for line in open(log_path, encoding='utf-8', errors='replace'):
            try:
                entry = json.loads(line)
            except ValueError:
                unreadable_lines += 1
                continue
            if entry.get('type') != 'user' or entry.get('isMeta'):
                continue
            content = entry.get('message', {}).get('content')
            if isinstance(content, str):
                texts = [content]
            else:
                texts = [part.get('text', '') for part in content or []
                         if isinstance(part, dict) and part.get('type') == 'text']
            for text in texts:
                if text.lstrip().startswith('<') or 'This session is being continued' in text:
                    continue    # tool output, reminders, summaries: not typed by the user
                yield remove_untyped_text(text)
        if unreadable_lines:
            print(f'{log_path}: {unreadable_lines} line(s) are not JSON, skipped', file=sys.stderr)


def read_chatgpt_messages(path):
    """Yields the text of every message the user typed, from an unpacked ChatGPT export: PATH/conversations.json

    The other files of the export are not read.
    """
    export_path = os.path.join(os.path.expanduser(path), 'conversations.json')
    for conversation in json.load(open(export_path, encoding='utf-8')):
        for node in conversation.get('mapping', {}).values():
            message = node.get('message')
            if not message or message['author']['role'] != 'user':
                continue
            if (message.get('metadata') or {}).get('bidi_voice_mode_message'):
                continue    # spoken and transcribed, not typed
            parts = message['content'].get('parts') or []
            if any(isinstance(part, dict) and part.get('content_type') == 'audio_transcription' for part in parts):
                continue
            text = '\n'.join(part for part in parts if isinstance(part, str))
            if len(text) <= CHATGPT_TYPED_MAX_LENGTH and not CHATGPT_WORD_LIST.search(text):
                yield remove_untyped_text(html.unescape(text))


# Name of the source -> (function that reads its messages, default folder; None: --path is required)
SOURCES = {
    'claude': (read_claude_messages, '~/.claude/projects'),
    'chatgpt': (read_chatgpt_messages, None),
}


def count_typed_words(messages):
    """-> Counter {word: how many times it was typed}. Only words written in lower case are counted."""
    counts = collections.Counter()
    for message in messages:
        for word in WORD.findall(message):
            if word.islower():
                counts[word] += 1
    return counts


# ---- own_<NAME>.txt ----------------------------------------------------------------------------

def write_counts(path, counts):
    """Writes "word count" lines, the most typed word first. A word keeps the larger of its old and new count."""
    merged = collections.Counter(counts)
    if os.path.exists(path):
        for word, old_count in gen.read_counts(path).items():
            merged[word] = max(merged[word], old_count)
    with open(path, 'w', encoding='utf-8') as out:
        for word, count in merged.most_common():
            out.write(f'{word} {count}\n')


# ---- stems_en.txt ------------------------------------------------------------------------------

def is_known_word(word):
    for lang in gen.LANGUAGES:
        min_frequency = KNOWN_WORD_MIN_FREQUENCY.get(lang, KNOWN_WORD_MIN_FREQUENCY_OF_OTHER_LANGUAGES)
        if gen.FREQUENCY[lang].get(word, 0) >= min_frequency:
            return True
    return word in gen.INFLECTED_FORMS


def find_stems_of_polish_forms():
    """{Polish form: the English word it is a form of}, for the English words that stems_en.txt does not list."""
    stems_in_use, stems_switched_off = gen.read_stems()
    listed_stems = set(stems_in_use) | set(stems_switched_off)
    english, polish = gen.FREQUENCY['en'], gen.FREQUENCY['pl']
    stem_of_form = {}
    for stem, frequency in english.items():
        if frequency < STEM_MIN_FREQUENCY or len(stem) < STEM_MIN_LENGTH or stem in listed_stems:
            continue
        if frequency <= polish.get(stem, 0):
            continue    # used more in Polish than in English: a Polish word
        # Not stem + "e": "moste", "chenge" are typos far more often than Polish forms.
        for form in gen.make_polish_forms(stem) - {stem + 'e'}:
            stem_found_before = stem_of_form.get(form)
            if frequency > english.get(stem_found_before, 0):    # two stems make this form: the more frequent one wins
                stem_of_form[form] = stem
    return stem_of_form


def append_new_stems(counts):
    """Appends to stems_en.txt the English words whose Polish forms are among the unknown typed words.

    -> {stem: the Polish form that was typed}. Nothing is done unless Polish and English are both among the languages.
    """
    if not {'pl', 'en'} <= set(gen.LANGUAGES):
        return {}
    stem_of_form = find_stems_of_polish_forms()
    new_stems = {}
    for word, _ in counts.most_common():
        if not is_known_word(word) and word in stem_of_form:
            new_stems.setdefault(stem_of_form[word], word)
    if new_stems:
        is_new_file = not os.path.exists(gen.STEMS_FILE)
        with open(gen.STEMS_FILE, 'a', encoding='utf-8') as out:
            if is_new_file:
                out.write(STEMS_HEADER)
            for stem, form in new_stems.items():
                out.write(f'{stem}\t# {form}\n')
        for stem in new_stems:    # the forms of the new stems are known words from now on
            gen.INFLECTED_FORMS.update(gen.make_polish_forms(stem))
    return new_stems


# ---- out/own_candidates.tsv --------------------------------------------------------------------

class Guess(NamedTuple):
    """A word that an unknown word may be a typo of."""
    frequency: int
    word: str
    kind: str    # kind of mistake that turns the word into the typo
    lang: str


class Candidate(NamedTuple):
    """An unknown word that is probably a typo, and the best guess of the word that was meant."""
    count: int    # how many times the typo was typed
    typo: str
    guess: Guess


def toggle_ralt(letter):
    """ą -> a, a -> ą"""
    return gen.RALT_LETTER_TO_KEY.get(letter) or gen.KEY_TO_RALT_LETTER[letter]


def find_possible_words(typo):
    """Every text one mistake away from the typo -> {text: kind of mistake that turns the text into the typo}

    The kind is named from the side of the correct word. The typo with one letter removed is filed as 'insert':
    whoever meant that shorter word typed one letter too many.
    A text made in two ways keeps the kind of the first way.
    """
    possible = {}
    for position, letter in enumerate(typo):
        before, after = typo[:position], typo[position + 1:]
        possible.setdefault(before + after, 'insert')
        if after:
            possible.setdefault(before + after[0] + letter + after[1:], 'swap')
        for other_letter in LETTERS:
            possible.setdefault(before + other_letter + letter + after, 'miss')
            possible.setdefault(before + other_letter + after, 'subst')

    # RightAlt wrong on one letter or on two letters.
    ralt_positions = [position for position, letter in enumerate(typo)
                      if letter in gen.RALT_LETTER_TO_KEY or letter in gen.KEY_TO_RALT_LETTER]
    for first in ralt_positions:
        for second in ralt_positions:
            letters = list(typo)
            for position in {first, second}:
                letters[position] = toggle_ralt(letters[position])
            possible.setdefault(''.join(letters), 'alt')

    possible.pop(typo, None)
    return possible


def find_typo_candidates(counts):
    """The unknown typed words that are one mistake away from a frequent word -> [Candidate], most typed first"""
    candidates = []
    for typo, count in counts.items():
        if len(typo) < TYPO_MIN_LENGTH or is_known_word(typo):
            continue
        guesses = [Guess(gen.FREQUENCY[lang].get(word, 0), word, kind, lang)
                   for word, kind in find_possible_words(typo).items() for lang in gen.LANGUAGES]
        best_guess = max(guesses)
        if best_guess.frequency >= GUESS_MIN_FREQUENCY:
            candidates.append(Candidate(count, typo, best_guess))
    candidates.sort(key=lambda candidate: (-candidate.count, candidate.typo))
    return candidates


def write_candidates(path, candidates):
    with open(path, 'w', encoding='utf-8') as out:
        for count, typo, guess in candidates:
            log_frequency = round(math.log10(guess.frequency), 1)
            out.write(f'{count}\t{typo}\t{guess.word}\t{guess.kind}\t{guess.lang}\t{log_frequency}\n')


# ---- Main --------------------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True, choices=SOURCES)
    parser.add_argument('--path', help='Folder with the source data; default depends on the source')
    parser.add_argument('--name', default='vocabulary', required=True, help='Identifies the source; its counts are written to own_<name>.txt')
    args = parser.parse_args()
    read_messages, default_path = SOURCES[args.source]
    if not (args.path or default_path):
        parser.error(f'--source {args.source} needs --path')

    counts = count_typed_words(read_messages(args.path or default_path))
    write_counts(f'own_{args.name}.txt', counts)
    new_stems = append_new_stems(counts)
    candidates = find_typo_candidates(counts)
    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    write_candidates(f'{OUTPUT_FOLDER}/own_candidates.tsv', candidates)

    print(f'{sum(counts.values())} words typed, {len(counts)} different, {len(candidates)} typo candidates')
    if new_stems:
        print(f'{len(new_stems)} new in {gen.STEMS_FILE}, check them: '
              + ', '.join(f'{stem} ({form})' for stem, form in new_stems.items()))


if __name__ == '__main__':
    main()
