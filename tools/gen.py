#!/usr/bin/env python3
"""Makes lists of probable typos, one list per language.

The languages are set in gen.toml. A language fits when its letters are typed with the letter keys, alone or
together with RightAlt. Without gen.toml: Polish (Programmer's layout) and English.

Run it from the working folder: every file below is read from and written to the current directory.

Reads:
    gen.toml                  settings, see the "Settings" section below
    dict/<lang>_wordfreq.txt  how often each word is used (exported from the wordfreq package when missing)
    own_<name>.txt            how many times each word was typed in chats (made by own_words.py)
    words_<lang>.txt          the words for which typos are generated
    stems_en.txt              English words used with Polish endings: their Polish forms are never typos
    real_<lang>.txt           words that look like typos of other words: they are never typos
    seed*_<lang>.tsv          typos made in real life, used only to check the result (out/report.txt)

Writes:
    out/typos_<lang>.tsv      typo, word, kind of mistake; the most probable typo first
    out/real_<lang>_new.txt   typos of the output that are words; to be moved by hand to real_<lang>.txt
    out/report.txt            how many of the seed typos the output holds, and why the others are missing
    words_<lang>.txt          created when missing, appended to when the setting word_count grows
    real_<lang>.txt           created when missing, with a header only

How it works, for each language:
    1. Every word gets every typo this script can make (MISTAKES).
    2. A typo that is a word itself is dropped (is_real_word).
    3. A typo gets a score: frequency of its word * weight of the kind of mistake.
    4. A typo that can be made from two words with similar scores is dropped: correcting it would be a guess.
    5. The typos with the highest scores are written out.

Word lists (words_<lang>.txt, real_<lang>.txt, stems_en.txt) share one format, see read_word_list.
"""

import collections
import glob
import json
import os
import re
import tomllib
from typing import NamedTuple

STEMS_FILE = 'stems_en.txt'
OUTPUT_FOLDER = 'out'
FREQUENCY_FOLDER = 'dict'


# ---- Settings ----------------------------------------------------------------------------------
# Every setting has a default here and can be changed in gen.toml, under the name given to read_setting.
# "Frequency" always means: how many times a word occurs in a billion words of text, according to wordfreq.

SETTINGS_FILE = 'gen.toml'
SETTINGS = tomllib.load(open(SETTINGS_FILE, 'rb')) if os.path.exists(SETTINGS_FILE) else {}
KNOWN_SETTINGS = set()


def read_setting(name, default):
    """The value of the setting in gen.toml, or the default when gen.toml does not have it.

    When the default is a table (word_count, weight), gen.toml may give only some of its keys.
    """
    KNOWN_SETTINGS.add(name)
    value = SETTINGS.get(name, default)
    if not isinstance(default, dict):
        return value
    unknown_keys = set(value) - set(default)
    if unknown_keys:
        raise SystemExit(f'{SETTINGS_FILE}: unknown key(s) in [{name}]: {", ".join(sorted(unknown_keys))}')
    return {**default, **value}


# The languages, as the codes of the wordfreq package ("de", "es", "sv"...). One list of typos is made per language.
# wordfreq is not needed for a language that has its own dict/<lang>_wordfreq.txt: lines of "word number".
LANGUAGES = tuple(read_setting('languages', ['pl', 'en']))
ARE_LANGUAGE_CODES = all(isinstance(lang, str) and re.fullmatch('[a-z]+', lang) for lang in LANGUAGES)
if not LANGUAGES or len(set(LANGUAGES)) != len(LANGUAGES) or not ARE_LANGUAGE_CODES:
    raise SystemExit(f'{SETTINGS_FILE}: languages must be a list of different codes made of the letters a-z, '
                     f'not {list(LANGUAGES)}')


def read_language_setting(name, default):
    """A setting with one value per language, a table in gen.toml -> {lang: value}

    A language that the table does not have gets the default.
    """
    KNOWN_SETTINGS.add(name)
    values = SETTINGS.get(name, {})
    unknown_languages = set(values) - set(LANGUAGES)
    if unknown_languages:
        raise SystemExit(f'{SETTINGS_FILE}: [{name}] has language(s) that "languages" does not list: '
                         f'{", ".join(sorted(unknown_languages))}')
    return {lang: values.get(lang, default) for lang in LANGUAGES}


# For how many of the most frequent words of a language typos are generated.
WORD_COUNT = read_language_setting('word_count', 20000)

# How many typos out/typos_<lang>.tsv holds.
TYPO_COUNT = read_language_setting('typo_count', 8000)

# The letters typed with RightAlt and the keys that type them, as a JSON file: {"ą": "a", "ź": "x"}. It is the file
# that compile_dictionary.py gets as --layout. A file name is looked for in the working folder, then next to gen.py.
LAYOUT_FILE = read_setting('layout', 'polish.json')

# The rows of the letter keys, as the keymap of the keyboard places them. They tell which keys are neighbours: the
# mistakes "insert" (a neighbouring key pressed together with the right one) and "subst" (a neighbouring key pressed
# instead of the right one) are made from them. Each row is shifted half a key to the right of the row above.
# Each of the keys a-z is here once.
KEY_ROWS = read_setting('key_rows', ['qwertyuiop', 'asdfghjkl', 'zxcvbnm'])
if sorted(''.join(KEY_ROWS)) != sorted('abcdefghijklmnopqrstuvwxyz'):
    raise SystemExit(f'{SETTINGS_FILE}: key_rows must hold each of the letters a-z once, not {KEY_ROWS}')

# The letters of each language, as one text: "aąbcć...". A word with another letter gets no typos, and a letter
# that is not listed is never the wrong key of a typo. A language without an entry gets every letter of the keyboard.
ALPHABET_SETTING = read_language_setting('alphabet', None)

# The spelling dictionary of each language. It only shortens out/real_<lang>_new.txt: without one, every frequent
# enough typo of the output is listed there, with one only those the dictionary knows. Both kinds work offline.
#   "morfeusz"        Polish, the morfeusz2 package
#   "hunspell:NAME"   the files NAME.aff and NAME.dic, read by the spylls package. NAME may be a path.
#                     spylls has en_US, ru and sv_SE built in.
SPELLER = read_language_setting('speller', None)

# How probable one typo of each kind is, compared with swapping two neighbouring letters (swap = 1).
# The numbers come from calibrate.py, which counts them from the seed*.tsv files.
WEIGHT = read_setting('weight', {'swap': 1.0, 'miss': 1.0, 'extend': 3.9, 'drop': 3.4, 'strip': 1.2, 'shift': 0.75,
                                 'double': 0.1, 'insert': 0.03, 'subst': 0.03, 'vowel': 0.6})

# Typos are generated only for words of this length.
MIN_WORD_LENGTH = read_setting('min_word_length', 2)
MAX_WORD_LENGTH = read_setting('max_word_length', 16)

# In a shorter word only RightAlt mistakes are made ("sie", "żę"): a letter mistake in a short word makes another word.
LETTER_MISTAKE_MIN_LENGTH = read_setting('letter_mistake_min_length', 4)

# In a shorter word no letter is left out.
MISSING_LETTER_MIN_LENGTH = read_setting('missing_letter_min_length', 5)

# A letter mistake is never made in this many letters at the start of a word: the start is typed with attention.
# RightAlt mistakes happen anywhere.
PROTECTED_FIRST_LETTERS = read_setting('protected_first_letters', 1)

# A typo is a real word, and is not corrected, when its frequency is more than this part of the frequency of the word
# it would be corrected to. 0.02: "form" is not corrected, because it is used more than 2% as often as "from".
REAL_WORD_RATIO = read_setting('real_word_ratio', 0.02)

# The same for RightAlt mistakes. Polish text on the web is full of words typed without RightAlt, so those forms
# are allowed a higher ratio: "moze" is used 4% as often as "może" and is still a typo.
REAL_WORD_RATIO_RALT = read_setting('real_word_ratio_ralt', 0.15)

# A typo is a word of another language, and is not corrected, when that language uses it at least this often
# and more often than its own language does. "jets", a typo of the Polish "jest", is an English word.
REAL_WORD_OTHER_LANGUAGE = read_setting('real_word_other_language', 300)

# A typo of the output that a spelling dictionary knows is written to out/real_<lang>_new.txt when its frequency is at
# least this. Rarer ones stay typos and are not listed.
REVIEW_MIN_FREQUENCY = read_setting('review_min_frequency', 300)

# A typo that can be made from two words is kept only when the better score is this many times the other one.
AMBIGUITY_MARGIN = read_setting('ambiguity_margin', 10)

# Every use of a word in own_<name>.txt adds this much to its frequency...
OWN_WORD_BONUS = read_setting('own_word_bonus', 10000)
# ...but only when the word already has at least this frequency: own_<name>.txt holds typos too.
OWN_WORD_MIN_FREQUENCY = read_setting('own_word_min_frequency', 100)

# The report counts the seed typos found in a list of typo_count * each of these sizes, and in the whole list.
REPORT_SCALES = read_setting('report_scales', [0.125, 0.25, 0.5, 1, 2])

UNKNOWN_SETTINGS = set(SETTINGS) - KNOWN_SETTINGS
if UNKNOWN_SETTINGS:
    raise SystemExit(f'{SETTINGS_FILE}: unknown setting(s): {", ".join(sorted(UNKNOWN_SETTINGS))}')


# ---- Keyboard ----------------------------------------------------------------------------------

LETTER_KEYS = set(''.join(KEY_ROWS))


def find_layout_file():
    for folder in ('.', os.path.dirname(os.path.abspath(__file__))):
        path = os.path.join(folder, LAYOUT_FILE)
        if os.path.exists(path):
            return path
    raise SystemExit(f'{SETTINGS_FILE}: the layout file {LAYOUT_FILE!r} is neither in the working folder '
                     f'nor next to gen.py')


def read_layout(path):
    """The layout file -> {letter typed with RightAlt: the key that types it}"""
    layout = json.load(open(path, encoding='utf-8'))
    for letter, key in layout.items():
        is_lower_case_letter = len(letter) == 1 and letter.isalpha() and letter == letter.lower()
        if not is_lower_case_letter or letter in LETTER_KEYS or key not in LETTER_KEYS:
            raise SystemExit(f'{path}: {letter!r}: {key!r} must be a lower case letter that has no key of its own, '
                             f'and the letter key that types it with RightAlt')
    if len(set(layout.values())) != len(layout):
        raise SystemExit(f'{path}: two letters are typed with the same key')
    return layout


RALT_LETTER_TO_KEY = read_layout(find_layout_file())
KEY_TO_RALT_LETTER = {key: letter for letter, key in RALT_LETTER_TO_KEY.items()}
KEYBOARD_LETTERS = LETTER_KEYS | set(RALT_LETTER_TO_KEY)


def read_alphabets():
    """-> {lang: the letters a word of the language may have}"""
    alphabets = {}
    for lang in LANGUAGES:
        letters = set(ALPHABET_SETTING[lang] or KEYBOARD_LETTERS)
        letters_without_key = letters - KEYBOARD_LETTERS
        if letters_without_key:
            raise SystemExit(f'{SETTINGS_FILE}: [alphabet] {lang}: the keyboard does not type '
                             f'{"".join(sorted(letters_without_key))}; the layout file is {LAYOUT_FILE}')
        alphabets[lang] = letters
    return alphabets


ALPHABET = read_alphabets()


def find_neighbour_keys():
    """{key: the keys that touch it}. Each row is shifted half a key to the right of the row above."""
    neighbours = {}
    for row_index, row in enumerate(KEY_ROWS):
        for column, key in enumerate(row):
            touching = [(row_index, column - 1), (row_index, column + 1),
                        (row_index - 1, column), (row_index - 1, column + 1),
                        (row_index + 1, column - 1), (row_index + 1, column)]
            neighbours[key] = {KEY_ROWS[r][c] for r, c in touching
                               if 0 <= r < len(KEY_ROWS) and 0 <= c < len(KEY_ROWS[r])}
    return neighbours


NEIGHBOUR_KEYS = find_neighbour_keys()


class Key(NamedTuple):
    """One key press. 'ą' is Key('a', True)."""
    letter: str
    ralt: bool


def split_into_keys(word):
    return [Key(RALT_LETTER_TO_KEY[letter], True) if letter in RALT_LETTER_TO_KEY else Key(letter, False)
            for letter in word]


def join_keys(keys):
    return ''.join(KEY_TO_RALT_LETTER[key.letter] if key.ralt and key.letter in KEY_TO_RALT_LETTER else key.letter
                   for key in keys)


# ---- Reading files -----------------------------------------------------------------------------

WORD_LINE = re.compile(r"""
    (?P<switched_off> \# )? \s*     # '#' in front switches the word off; spaces after it are allowed
    (?P<word> [^\W\d_]+ )           # the word: letters only
    (?: \s+ \d+ )?                  # optional number: the frequency of the word. Read by people only
    \s* (?: \# .* )?                # optional comment
""", re.VERBOSE)


def read_word_list(path):
    """A file with one word per line -> (words, words switched off). Lower case, in the order of the file.

    Format of a line, columns separated by any spaces or tabs:

        word                        the word
        word 1234                   a number may follow the word
        word 1234  # comment        a comment may end the line
        #word 1234 # comment        '#' in front switches the word off
        # word                      the same
        # Any other text            a comment; so is an empty line

    What "switched off" means depends on the file, see where it is read.
    A line that is neither a word nor a comment is an error.
    """
    words, switched_off = [], []
    for line_number, line in enumerate(open(path, encoding='utf-8'), 1):
        line = line.strip()
        match = WORD_LINE.fullmatch(line)
        if match:
            (switched_off if match['switched_off'] else words).append(match['word'].lower())
        elif line and not line.startswith('#'):
            raise SystemExit(f'{path}:{line_number}: expected a word, then optionally a number and a # comment: '
                             f'{line!r}')
    return words, switched_off


def read_counts(path):
    """A file of "word number" lines -> {word: number}. Other lines are skipped."""
    counts = {}
    for line in open(path, encoding='utf-8'):
        columns = line.split()
        if len(columns) == 2:
            counts[columns[0]] = int(columns[1])
    return counts


def find_seed_files(lang):
    return sorted(name for name in os.listdir('.') if name.startswith('seed') and name.endswith(f'_{lang}.tsv'))


def read_seeds(path):
    """A seed file -> [(typo, word)]. The columns after the first two are not used here."""
    seeds = []
    for line in open(path, encoding='utf-8'):
        columns = line.split('#', 1)[0].split()
        if len(columns) >= 2:
            seeds.append((columns[0], columns[1]))
    return seeds


# ---- Word frequencies --------------------------------------------------------------------------

def export_wordfreq(lang):
    """Makes dict/<lang>_wordfreq.txt from the wordfreq package when the file is missing -> its path."""
    path = f'{FREQUENCY_FOLDER}/{lang}_wordfreq.txt'
    if not os.path.exists(path):
        from wordfreq import available_languages, get_frequency_dict
        # Asked for a language it does not have, wordfreq answers with the list of a similar one.
        if lang not in available_languages():
            raise SystemExit(f'The wordfreq package has no word list for the language {lang!r}, only for: '
                             f'{" ".join(sorted(available_languages()))}.\n'
                             f'Write your own list to {path}: lines of "word number"')
        os.makedirs(FREQUENCY_FOLDER, exist_ok=True)
        most_frequent_first = sorted(get_frequency_dict(lang).items(), key=lambda item: -item[1])
        with open(path, 'w', encoding='utf-8') as out:
            for word, share_of_text in most_frequent_first:
                per_billion = round(share_of_text * 1e9)
                if per_billion >= 1 and word.isalpha():
                    out.write(f'{word} {per_billion}\n')
    return path


def add_own_words(frequency):
    """Raises the frequency of the words listed in own_*.txt.

    A word is treated as a word of the language that uses it more.
    """
    uses = collections.Counter()
    for path in sorted(glob.glob('own_*.txt')):    # separate sources of text, so their counts add up
        uses.update(read_counts(path))
    for word, count in uses.items():
        lang = max(frequency, key=lambda lang: frequency[lang].get(word, 0))
        if frequency[lang].get(word, 0) >= OWN_WORD_MIN_FREQUENCY:
            frequency[lang][word] += OWN_WORD_BONUS * count
    if uses:
        for lang in frequency:    # the rest of the script expects the most frequent word first
            frequency[lang] = dict(sorted(frequency[lang].items(), key=lambda item: -item[1]))


# {lang: {word: frequency}}, the most frequent word first.
FREQUENCY = {lang: read_counts(export_wordfreq(lang)) for lang in LANGUAGES}
add_own_words(FREQUENCY)


# ---- Words that are never typos ----------------------------------------------------------------

# stems_en.txt: English words used with Polish endings ("tasków", "commitem", "jirą"). Polish only: without the
# file nothing happens here.
# A switched off word is one that own_words.py proposed and that was rejected by hand.
POLISH_ENDINGS = ('a', 'u', 'owi', 'em', 'iem', 'ie', 'y', 'i', 'e', 'ów', 'om', 'ami', 'ach',    # task: tasków
                  'ek', 'ka', 'ki', 'kę', 'ką',                                                    # label: labelek
                  'ować', 'uje', 'uję', 'ują', 'ował', 'owany', 'owanie', 'owy', 'owa', 'owe')     # commit: commitować
ENDINGS_OF_WORDS_ON_A = ('y', 'i', 'ę', 'ą', 'om', 'ami', 'ach')                                   # jira: jiry, jirą
SOFTENED_LAST_LETTER = {'r': 'rze', 'd': 'dzie', 't': 'cie'}    # docker: dockerze, build: buildzie, commit: commicie


def make_polish_forms(stem):
    """The Polish forms of an English word -> set of words."""
    without_last_letter, last_letter = stem[:-1], stem[-1]
    if last_letter == 'a':
        forms = {without_last_letter + ending for ending in ENDINGS_OF_WORDS_ON_A}
    else:
        forms = {stem + ending for ending in POLISH_ENDINGS}
    if last_letter == 'e':
        forms |= {without_last_letter + ending for ending in POLISH_ENDINGS}    # release: releasu, merge: mergować
    if last_letter in SOFTENED_LAST_LETTER:
        forms.add(without_last_letter + SOFTENED_LAST_LETTER[last_letter])
    return forms


def read_stems():
    """stems_en.txt -> (stems in use, stems switched off)"""
    return read_word_list(STEMS_FILE) if os.path.exists(STEMS_FILE) else ([], [])


INFLECTED_FORMS = {form for stem in read_stems()[0] for form in make_polish_forms(stem)}

# real_<lang>.txt: words that look like typos of other words. gen.py only reads them.
#   a listed word       is never a typo, of any word, in any language
#   a switched off word stays a typo, and gen.py does not ask about it again in out/real_<lang>_new.txt
REAL_FILE_HEADER = """\
# Words that look like typos of other words, but are words: gen.py never makes a typo out of a word listed here.
# One word per line. A number after it (uses per billion words) and a comment after a '#' are optional.
# With '#' in front, the word stays a typo and gen.py does not list it again.
# gen.py lists the words it finds in out/real_{lang}_new.txt: move their lines here, with or without '#' in front.
"""


def read_real_words():
    """real_<lang>.txt of every language together -> (words that are never typos, words that stay typos)

    Together, because the files only split the work of reviewing: a word is judged once for all languages.
    """
    real_words, real_typos = set(), set()
    for lang in LANGUAGES:
        path = f'real_{lang}.txt'
        if os.path.exists(path):
            words, switched_off = read_word_list(path)
            real_words.update(words)
            real_typos.update(switched_off)
    return real_words, real_typos


def create_real_files():
    for lang in LANGUAGES:
        path = f'real_{lang}.txt'
        if not os.path.exists(path):
            open(path, 'w', encoding='utf-8').write(REAL_FILE_HEADER.format(lang=lang))


REAL_WORDS, REAL_TYPOS = read_real_words()


def is_real_word(typo, lang, word_frequency, kind):
    """True when the typo must not be corrected, because people write it on purpose.

    word_frequency: frequency of the word the typo would be corrected to.
    """
    if typo in REAL_WORDS or typo in INFLECTED_FORMS:
        return True
    frequency = FREQUENCY[lang].get(typo, 0)
    ratio = REAL_WORD_RATIO_RALT if kind in RALT_MISTAKES else REAL_WORD_RATIO
    if frequency > ratio * word_frequency:
        return True
    frequency_in_other_language = max((FREQUENCY[other].get(typo, 0) for other in LANGUAGES if other != lang),
                                      default=0)
    return frequency_in_other_language >= REAL_WORD_OTHER_LANGUAGE and frequency_in_other_language > frequency


# ---- Making the typos of one word --------------------------------------------------------------
# One function per kind of mistake. It takes the keys of the word and the alphabet of the language, and yields
# every way to make the mistake as: (position of the first key that changed, the keys of the typo).

def replace_key(keys, position, key):
    return keys[:position] + [key] + keys[position + 1:]


def strip_every_ralt(keys, alphabet):
    """Every RightAlt letter typed without RightAlt: "się" -> "sie"."""
    ralt_positions = [position for position, key in enumerate(keys) if key.ralt]
    if ralt_positions:
        yield ralt_positions[0], [Key(key.letter, False) for key in keys]


def drop_one_ralt(keys, alphabet):
    """One RightAlt letter typed without RightAlt: "również" -> "równiez"."""
    for position, key in enumerate(keys):
        if key.ralt:
            yield position, replace_key(keys, position, Key(key.letter, False))


def find_ralt_neighbours(keys):
    """(position of a RightAlt letter, position of a key next to it that types a letter with RightAlt too)"""
    for position, key in enumerate(keys):
        if key.ralt:
            for neighbour in (position - 1, position + 1):
                if not 0 <= neighbour < len(keys):
                    continue
                if keys[neighbour].letter in KEY_TO_RALT_LETTER and not keys[neighbour].ralt:
                    yield position, neighbour


def shift_ralt(keys, alphabet):
    """RightAlt held for the neighbouring key instead: "może" -> "mozę"."""
    for position, neighbour in find_ralt_neighbours(keys):
        changed = replace_key(keys, position, Key(keys[position].letter, False))
        changed = replace_key(changed, neighbour, Key(keys[neighbour].letter, True))
        yield min(position, neighbour), changed


def extend_ralt(keys, alphabet):
    """RightAlt held for the neighbouring key too: "właśnie" -> "włąśnie"."""
    for _, neighbour in find_ralt_neighbours(keys):
        yield neighbour, replace_key(keys, neighbour, Key(keys[neighbour].letter, True))


def swap_neighbours(keys, alphabet):
    """Two keys next to each other pressed in the wrong order: "jest" -> "jset"."""
    for position in range(len(keys) - 1):
        if keys[position] != keys[position + 1]:
            yield position, keys[:position] + [keys[position + 1], keys[position]] + keys[position + 2:]


def miss_key(keys, alphabet):
    """A key not pressed: "konkretny" -> "kokretny"."""
    if len(keys) >= MISSING_LETTER_MIN_LENGTH:
        for position in range(len(keys)):
            yield position, keys[:position] + keys[position + 1:]


def double_key(keys, alphabet):
    """A key pressed twice: "wersji" -> "weersji". Not for a letter that is already doubled."""
    for position, key in enumerate(keys):
        same_as_previous = position > 0 and keys[position - 1] == key
        same_as_next = position + 1 < len(keys) and keys[position + 1] == key
        if not same_as_previous and not same_as_next:
            yield position, keys[:position] + [key] + keys[position:]


def find_neighbour_letters(key, alphabet):
    return [Key(letter, False) for letter in NEIGHBOUR_KEYS.get(key.letter, ()) if letter in alphabet]


def insert_neighbour_key(keys, alphabet):
    """A neighbouring key pressed together with the right one, before or after it: "from" -> "froim"."""
    for position, key in enumerate(keys):
        for extra in find_neighbour_letters(key, alphabet):
            yield position, keys[:position] + [extra] + keys[position:]
            yield position + 1, keys[:position + 1] + [extra] + keys[position + 1:]


def hit_neighbour_key(keys, alphabet):
    """A neighbouring key pressed instead of the right one: "znowu" -> "znowi"."""
    for position, key in enumerate(keys):
        for wrong in find_neighbour_letters(key, alphabet):
            yield position, replace_key(keys, position, wrong)


def mix_up_a_and_e(keys, alphabet):
    """a typed for e or e for a: "template" -> "tamplate". Not neighbouring keys, but seed*.tsv has such typos."""
    for position, key in enumerate(keys):
        if key.letter in ('a', 'e'):
            other_vowel = 'e' if key.letter == 'a' else 'a'
            yield position, replace_key(keys, position, Key(other_vowel, key.ralt))


# Kind of mistake (the name used in the files) and the function that makes it.
# The order matters: a typo that two kinds of mistake produce is given the first of the two kinds.
MISTAKES = {
    'strip': strip_every_ralt,
    'drop': drop_one_ralt,
    'shift': shift_ralt,
    'extend': extend_ralt,
    'swap': swap_neighbours,
    'miss': miss_key,
    'double': double_key,
    'insert': insert_neighbour_key,
    'subst': hit_neighbour_key,
    'vowel': mix_up_a_and_e,
}
RALT_MISTAKES = {'strip', 'drop', 'shift', 'extend'}


def make_typos(word, alphabet):
    """Every typo of the word -> {typo: kind of mistake}. Real words are still among them."""
    keys = split_into_keys(word)
    typos = {}
    for kind, make_mistake in MISTAKES.items():
        is_letter_mistake = kind not in RALT_MISTAKES
        if is_letter_mistake and len(word) < LETTER_MISTAKE_MIN_LENGTH:
            continue
        for first_changed_position, typo_keys in make_mistake(keys, alphabet):
            if is_letter_mistake and first_changed_position < PROTECTED_FIRST_LETTERS:
                continue
            typo = join_keys(typo_keys)
            if typo != word and typo not in typos:
                typos[typo] = kind
    return typos


def make_correctable_typos(word, lang):
    """The typos of the word that are not real words -> {typo: kind of mistake}"""
    word_frequency = FREQUENCY[lang].get(word, 1)
    return {typo: kind for typo, kind in make_typos(word, ALPHABET[lang]).items()
            if not is_real_word(typo, lang, word_frequency, kind)}


def can_get_typos(word, lang):
    return MIN_WORD_LENGTH <= len(word) <= MAX_WORD_LENGTH and set(word) <= ALPHABET[lang]


# ---- The words for which typos are generated: words_<lang>.txt -------------------------------------------------
# gen.py only appends to the file, so it can be edited by hand: delete a line (or switch it off with '#') to
# remove a word, add a line to add one.

GENERATED_UP_TO = re.compile(r'# generated up to (\d+)')


def pick_most_frequent_words(lang):
    """The WORD_COUNT most frequent words that have at least one correctable typo."""
    picked = []
    for word in FREQUENCY[lang]:
        if can_get_typos(word, lang) and make_correctable_typos(word, lang):
            picked.append(word)
            if len(picked) == WORD_COUNT[lang]:
                break
    return picked


def count_generated_words(path):
    """The largest N of the "# generated up to N" lines that gen.py wrote to the file. 0 without the file."""
    if not os.path.exists(path):
        return 0
    marks = [GENERATED_UP_TO.fullmatch(line.strip()) for line in open(path, encoding='utf-8')]
    return max((int(mark[1]) for mark in marks if mark), default=0)


def append_words(path, lang, already_generated):
    is_new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, 'a', encoding='utf-8') as out:
        if is_new:
            out.write(f'# Most frequent words, {MIN_WORD_LENGTH}-{MAX_WORD_LENGTH} letters, frequency per billion '
                      f'words from {FREQUENCY_FOLDER}/{lang}_wordfreq.txt.\n# Delete what you never type, add what '
                      f'is missing. gen.py only appends here, when WORD_COUNT grows.\n')
        out.write(f'# generated up to {WORD_COUNT[lang]}\n')
        for word in pick_most_frequent_words(lang)[already_generated:]:
            out.write(f'{word}\t{FREQUENCY[lang][word]}\n')


def load_words(lang):
    """words_<lang>.txt, first created or extended when the setting word_count asks for more words."""
    path = f'words_{lang}.txt'
    already_generated = count_generated_words(path)
    if already_generated < WORD_COUNT[lang]:
        append_words(path, lang, already_generated)
    words, _ = read_word_list(path)
    return words


# ---- Choosing the typos ------------------------------------------------------------------------

class Correction(NamedTuple):
    """A word that a typo could be corrected to. score = frequency of the word * weight of the kind of mistake."""
    score: float
    word: str
    kind: str


class Rule(NamedTuple):
    """One line of the output: typo -> word."""
    score: float
    typo: str
    word: str
    kind: str


def rank_typos(lang, words):
    """Every typo that can be corrected to exactly one of the words -> [Rule], the highest score first."""
    words = set(words)
    frequency = FREQUENCY[lang]

    # A typo of a listed word may also be a typo of a word that is not listed. To find such typos, typos are
    # made of every word whose score can be at least 1/AMBIGUITY_MARGIN of the lowest score of a listed word.
    lowest_score = min(frequency.get(word, 1) for word in words) * min(WEIGHT.values())
    min_rival_frequency = lowest_score / AMBIGUITY_MARGIN
    rivals = [word for word, word_frequency in frequency.items()
              if word_frequency >= min_rival_frequency and can_get_typos(word, lang)]
    words_without_frequency = [word for word in words if word not in frequency]

    best, second_best = {}, {}    # typo -> Correction
    for word in rivals + words_without_frequency:
        word_frequency = frequency.get(word, 1)
        for typo, kind in make_correctable_typos(word, lang).items():
            correction = Correction(word_frequency * WEIGHT[kind], word, kind)
            if typo not in best:
                best[typo] = correction
            elif correction > best[typo]:
                second_best[typo] = best[typo]
                best[typo] = correction
            elif typo not in second_best or correction > second_best[typo]:
                second_best[typo] = correction

    rules = []
    for typo, correction in best.items():
        if correction.word not in words:
            continue
        rival = second_best.get(typo)
        if rival and rival.score * AMBIGUITY_MARGIN > correction.score:
            continue    # two probable words: a correction would be a guess
        rules.append(Rule(correction.score, typo, correction.word, correction.kind))
    rules.sort(reverse=True)
    return rules


def drop_typos_of_two_words(ranked):
    """Drops a typo that one language corrects to one word and another language to another word.

    {lang: [Rule]} -> {lang: [Rule]}. The same typo of the same word in two languages ("prbolem") stays in both lists.
    """
    words_of_typo = collections.defaultdict(set)
    for rules in ranked.values():
        for rule in rules:
            words_of_typo[rule.typo].add(rule.word)
    return {lang: [rule for rule in rules if len(words_of_typo[rule.typo]) == 1] for lang, rules in ranked.items()}


def write_typos(lang, rules):
    with open(f'{OUTPUT_FOLDER}/typos_{lang}.tsv', 'w', encoding='utf-8') as out:
        for rule in rules:
            out.write(f'{rule.typo}\t{rule.word}\t{rule.kind}\n')


# ---- Typos of the output that are words: out/real_<lang>_new.txt --------------------------------

HUNSPELL_PREFIX = 'hunspell:'

# Morfeusz also knows archaic, dialect and rare forms. Such a form is more probably a typo than a word.
MORFEUSZ_RARE_FORMS = ('daw.', 'przest.', 'gwar.', 'hist.', 'rzad.')


def load_morfeusz():
    """-> function(word) that tells whether Morfeusz knows the Polish word"""
    import morfeusz2
    morfeusz = morfeusz2.Morfeusz()

    def is_word(interpretation):
        _, lemma, tag, _, qualifiers = interpretation
        lemma = lemma.split(':')[0]
        is_unknown = tag == 'ign'
        is_abbreviation = tag.startswith('brev')
        is_name = lemma != lemma.lower()
        is_rare = any(rare in qualifier for qualifier in qualifiers for rare in MORFEUSZ_RARE_FORMS)
        return not (is_unknown or is_abbreviation or is_name or is_rare)

    def is_polish_word(word):
        # Morfeusz may cut a word into pieces ("byłem": "był" + "em") and describes each piece between two
        # numbered points. The word is known when known pieces lead from point 0 to the last point.
        pieces = morfeusz.analyse(word)
        last_point = max(end for _, end, _ in pieces)
        reached_points = {0}
        for start, end, interpretation in pieces:
            if start in reached_points and is_word(interpretation):
                reached_points.add(end)
        return last_point in reached_points

    return is_polish_word


def load_hunspell(name):
    """-> function(word) that tells whether the Hunspell dictionary name.aff + name.dic knows the word"""
    from spylls.hunspell import Dictionary
    try:
        return Dictionary.from_files(name).lookup
    except FileNotFoundError as error:
        raise SystemExit(f'{SETTINGS_FILE}: [speller] "{HUNSPELL_PREFIX}{name}": {error}')


def load_speller(lang):
    """-> function(word) that tells whether the spelling dictionary of the language knows the word.

    Without a dictionary, see the setting "speller", the function says yes to every word.
    """
    name = SPELLER[lang]
    if name is None:
        return lambda word: True
    if name == 'morfeusz':
        return load_morfeusz()
    if name.startswith(HUNSPELL_PREFIX):
        return load_hunspell(name.removeprefix(HUNSPELL_PREFIX))
    raise SystemExit(f'{SETTINGS_FILE}: [speller] {lang}: expected "morfeusz" or "{HUNSPELL_PREFIX}NAME", not {name!r}')


def find_language_of_word(word, spellers):
    """The language in which the word is a word frequent enough to be reviewed, or None.

    A word of several languages is assigned to the one that uses it most.
    """
    languages = [(FREQUENCY[lang].get(word, 0), lang) for lang in LANGUAGES]
    languages = [(frequency, lang) for frequency, lang in languages
                 if frequency >= REVIEW_MIN_FREQUENCY and spellers[lang](word)]
    return max(languages)[1] if languages else None


def write_review_files(spellers, chosen):
    """Writes out/real_<lang>_new.txt -> {lang: number of words in it}

    The typos of every language are checked in every dictionary: "cos", a typo of the Polish "coś", is an
    English word and is written to out/real_en_new.txt. The lines are ready to be moved to real_<lang>.txt.
    """
    to_review = {lang: {} for lang in LANGUAGES}    # lang -> {typo: Rule}; a typo may be in two lists of typos
    for rules in chosen.values():
        for rule in rules:
            if rule.typo in REAL_TYPOS:
                continue    # already judged: it stays a typo
            lang = find_language_of_word(rule.typo, spellers)
            if lang:
                to_review[lang][rule.typo] = rule
    for lang, rules in to_review.items():
        frequency = FREQUENCY[lang]
        most_frequent_first = sorted(rules.values(), key=lambda rule: (-frequency[rule.typo], rule.typo))
        with open(f'{OUTPUT_FOLDER}/real_{lang}_new.txt', 'w', encoding='utf-8') as out:
            for rule in most_frequent_first:
                out.write(f'{rule.typo}\t{frequency[rule.typo]}\t# -> {rule.word} ({rule.kind})\n')
    return {lang: len(rules) for lang, rules in to_review.items()}


# ---- Report: out/report.txt --------------------------------------------------------------------

def explain_missing_seed(typo, word, lang, words, position_of_typo):
    """Why the output does not have the seed typo -> text"""
    kind = make_typos(word, ALPHABET[lang]).get(typo)
    if word not in words:
        return 'word not in words file'
    if not can_get_typos(word, lang):
        return 'length'
    if kind is None:
        return 'kind of mistake not modelled'
    if is_real_word(typo, lang, FREQUENCY[lang].get(word, 1), kind):
        return f'typo is a real word ({kind})'
    if typo not in position_of_typo:
        return f'ambiguous ({kind})'
    position, corrected_to = position_of_typo[typo]
    if corrected_to == word:
        return f'below the typo_count cut (rank {position}, {kind})'
    return f'is corrected to {corrected_to} instead ({kind})'


def report_language(lang, words, ranked, chosen):
    """words: the words for which typos are generated. ranked: every typo, best first. chosen: the part written out."""
    words = set(words)
    kind_counts = collections.Counter(rule.kind for rule in chosen)
    words_with_typo = {rule.word for rule in chosen}
    lines = [f'{lang}: {len(words)} words ({len(words_with_typo)} with a typo in the output), '
             f'{len(chosen)} typos of {len(ranked)}, {dict(kind_counts.most_common())}']

    position_of_typo = {rule.typo: (position, rule.word) for position, rule in enumerate(ranked)}

    def is_found(typo, word, list_size):
        if typo not in position_of_typo:
            return False
        position, corrected_to = position_of_typo[typo]
        return corrected_to == word and position < list_size

    list_sizes = [int(TYPO_COUNT[lang] * scale) for scale in REPORT_SCALES]
    column_titles = [str(list_size) for list_size in list_sizes] + ['all']
    list_sizes.append(len(ranked))

    seed_files = find_seed_files(lang)
    if not seed_files:
        return lines
    name_width = max(map(len, seed_files)) + 4
    lines.append('  seeds found among the first N typos of the list:')
    lines.append(' ' * (2 + name_width) + ''.join(f'{title:>7}' for title in column_titles) + f'{"seeds":>8}')
    for path in seed_files:
        seeds = read_seeds(path)
        found_counts = [sum(is_found(typo, word, list_size) for typo, word in seeds) for list_size in list_sizes]
        lines.append(f'  {path:<{name_width}}' + ''.join(f'{count:>7}' for count in found_counts)
                     + f'{len(seeds):>8}')

    for path in seed_files:
        lines.append(f'  {path} missing at size {TYPO_COUNT[lang]}:')
        for typo, word in read_seeds(path):
            if not is_found(typo, word, len(chosen)):
                reason = explain_missing_seed(typo, word, lang, words, position_of_typo)
                lines.append(f'    {typo} -> {word}: {reason}')
    return lines


# ---- Main --------------------------------------------------------------------------------------

def main():
    # First, so that a missing package stops the script now and not after minutes of work.
    spellers = {lang: load_speller(lang) for lang in LANGUAGES}
    create_real_files()

    words = {lang: load_words(lang) for lang in LANGUAGES}
    ranked = drop_typos_of_two_words({lang: rank_typos(lang, words[lang]) for lang in LANGUAGES})
    chosen = {lang: ranked[lang][:TYPO_COUNT[lang]] for lang in LANGUAGES}

    os.makedirs(OUTPUT_FOLDER, exist_ok=True)
    for lang in LANGUAGES:
        write_typos(lang, chosen[lang])
    review_counts = write_review_files(spellers, chosen)

    report = [f'typos that are words: {len(REAL_WORDS)} listed in real_*.txt as words, {len(REAL_TYPOS)} as typos, '
              + ', '.join(f'{count} new in out/real_{lang}_new.txt' for lang, count in review_counts.items())]
    for lang in LANGUAGES:
        report.extend(report_language(lang, words[lang], ranked[lang], chosen[lang]))
    open(f'{OUTPUT_FOLDER}/report.txt', 'w', encoding='utf-8').write('\n'.join(report) + '\n')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
