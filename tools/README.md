# Dictionary tools

Scripts that prepare the dictionary compiled into the firmware. Python 3. `gen.py` needs the packages in
`requirements.txt`: `wordfreq` (first run only) and two offline spelling dictionaries, `morfeusz2` (Polish) and
`spylls` (Hunspell), needed only when `[speller]` in `gen.toml` names them. `ahk2espanso.py` needs `pyyaml`, `correction_statistics.py` needs `hidapi`. The rest uses the standard library.

`compile_dictionary.py` needs only rule files you provide (see the [module README](../README.md)). The other scripts
are an optional pipeline that produces such files. The examples are Polish and English; for another language see [Other languages](#other-languages).

| Script                     | Purpose                                                                  |
|----------------------------|--------------------------------------------------------------------------|
| `own_words.py`             | Collects your own vocabulary and probable typos from your chat history   |
| `calibrate.py`             | Measures how often each kind of mistake occurs in real typos             |
| `gen.py`                   | Generates ranked typo lists from word frequencies, one per language      |
| `compile_dictionary.py`    | Packs rule files into the dictionary headers                             |
| `correction_statistics.py` | Reads from the keyboard how often the rules are used, and puts it back   |
| `polish.json`              | Alphabet mapping for the extra Polish letters                            |

## Working folder

The scripts do not use paths relative to themselves. They read their inputs from the **current directory** and write
their output there. Run them from a folder of your own, outside this repository, and call them by path. It keeps your
personal data, for example `users/<name>/private/autocorrect/`.

```sh
TOOLS=/path/to/modules/jbanaszczyk/autocorrect/tools
cd /path/to/working/folder
```

If you run them from `tools/` itself, everything lands in `tools/`; the module's `.gitignore` keeps the generated
folders out of Git.

## Order

### 1. `own_words.py`: your own vocabulary

```sh
python3 $TOOLS/own_words.py --name NAME [--source claude] [--path DIR]
```

Reads what you typed in chats. `--name` is required and identifies the source, for example a machine. Sources:
`claude` (Claude Code logs, `~/.claude/projects/*/*.jsonl`, or `DIR/*/*.jsonl`).

Creates:

- `own_<name>.txt`: how many times you used each word. One source, one file. A rerun keeps the larger of the old and the
  new count of each word, so deleted logs do not shrink it and nothing is counted twice.
- `stems_en.txt`: English words you inflect the Polish way (`task` protects `tasków`, `taskiem`). Only appended to.
- `out/own_candidates.tsv`: unknown words one mistake away from a known word, probably your typos. Built from the
  current run only, overwritten every time. Nothing reads it.

By hand:

- Go through `out/own_candidates.tsv`. Copy the real typos into a `seed*.tsv` file (`typo`, `word`, kind of mistake)
  and ignore the rest.
- Go through what was appended to `stems_en.txt`. Put `#` in front of a wrong word to keep it out, add a missing one as
  a new line.

`gen.py` adds up every `own_<name>.txt`: different sources are different conversations. Words already in the `wordfreq`
lists rank higher by `own_word_bonus` times their count.

### 2. `calibrate.py`: weights of the mistake kinds

```sh
python3 $TOOLS/calibrate.py
```

Prints how often each kind of mistake occurs in real typos, relative to a transposition. Copy the numbers by hand into
`[weight]` in `gen.toml`. It is needed rarely, for example after adding many new `seed*.tsv` typos.

The weights are counted from your own typos in `seed*.tsv`, separately for each language: for every typo the script
finds
the kind of mistake (`MISTAKES` in `gen.py`). The numbers are only as good as the number of typos of a given kind, so
the rare kinds vary the most.

### 3. `gen.py`: generating the typos

```sh
python3 $TOOLS/gen.py          # about 6 minutes
```

Reads `own_*.txt`, `stems_en.txt`, `words_*.txt`, `real_*.txt` and `seed*.tsv`, plus word frequencies from the
`wordfreq` package (`pip install -r $TOOLS/requirements.txt`).

Creates:

- `out/typos_pl.tsv`, `out/typos_en.tsv`: typo, word, kind of mistake, best ranked first.
- `out/report.txt`: how much of your `seed*.tsv` the output covers at several sizes, and why the rest is missing.
- `words_pl.txt`, `words_en.txt`: the words to protect. Created only when missing; later `gen.py` only appends to them
  (when `word_count` grows). Edit them by hand: delete a line to drop a word, add a line to add one.
- `out/real_pl_new.txt`, `out/real_en_new.txt`: typos of the output that are words (see below).

By hand: read `out/report.txt`, go through `out/real_*_new.txt`.

#### Typos that are words

A typo of one word can be another word: `naprawę` is `naprawdę` with a letter missing, `vary` is `very` with the wrong
vowel. Frequency alone does not tell them from typos, so you decide, in `real_pl.txt` and `real_en.txt`:

```text
naprawę	4365	# -> naprawdę (miss)
#cos	11220	# -> coś (strip)
```

- A listed word is never a typo: `gen.py` makes no rule out of it, for any word of any language.
- With `#` in front, the word stays a typo and is not listed again.
- The number (uses per billion words) and the comment are optional.

`gen.py` only reads these files (it creates them empty). After each run `out/real_pl_new.txt` and
`out/real_en_new.txt` list, most frequent first, the typos of `out/typos_*.tsv` that an offline spelling dictionary
knows (Morfeusz for Polish, Hunspell `en_US` for English: `[speller]` in `gen.toml`), that are used at least `review_min_frequency` times per
billion words and that neither file lists yet. Until you move a line, the word stays a typo. Both dictionaries check the
typos of
both languages: `cos`, a typo of the Polish `coś`, is written to `out/real_en_new.txt`. A word of both languages is
written once, to the file of the language that uses it more.

Settings are optional, in `gen.toml` in the working folder; what is missing keeps the default from `gen.py`. Each one
is described in the "Settings" section at the top of `gen.py`. A misspelled name is an error.

| Setting                                                                             | Meaning                                                        |
|-------------------------------------------------------------------------------------|----------------------------------------------------------------|
| `languages`, `layout`, `key_rows`, `[alphabet]`, `[speller]`                        | see [Other languages](#other-languages)                        |
| `[word_count]`                                                                      | how many of the most frequent words get typos                  |
| `[typo_count]`                                                                      | size of the output                                             |
| `[weight]`                                                                          | how probable each kind of mistake is                           |
| `min_word_length`, `max_word_length`                                                | which words get typos                                          |
| `letter_mistake_min_length`, `missing_letter_min_length`, `protected_first_letters` | where letter mistakes are made                                 |
| `real_word_ratio`, `real_word_ratio_ralt`, `real_word_other_language`               | when a typo counts as a real word                              |
| `review_min_frequency`                                                              | how frequent a word has to be to get into `out/real_*_new.txt` |
| `ambiguity_margin`                                                                  | when a typo that fits two words is still corrected             |
| `own_word_bonus`, `own_word_min_frequency`                                          | your vocabulary                                                |
| `report_scales`                                                                     | list sizes compared in `out/report.txt`                        |

The Polish inflection of English words (`POLISH_ENDINGS`) is in `gen.py`.

#### Format of the word lists

`words_*.txt`, `real_*.txt` and `stems_en.txt` share one format (`read_word_list()` in `gen.py`). One word per line;
columns are separated by any spaces or tabs:

```text
word
word 1234
word 1234  # comment
#word 1234 # comment
# word
# Any other text
```

A number may follow the word and a `#` comment may end the line; the scripts ignore both. `#` in front of the word,
with or without spaces after it, switches the word off. What that means depends on the file: a word taken out
(`words_*.txt`), a word that stays a typo (`real_*.txt`), a stem not to be proposed again (`stems_en.txt`). Any other
line starting with `#` is a comment. A line that is neither is an error.

### 4. `compile_dictionary.py`: the dictionary

```sh
python3 $TOOLS/compile_dictionary.py \
    --layout $TOOLS/polish.json \
    --seed seed_pl.tsv --seed seed_en.tsv \
    --ranked out/typos_pl.tsv:4 --ranked out/typos_en.tsv:1 \
    --max-length 20 \
    --output /path/to/userspace/users/<name>/private/autocorrect_dictionary.h \
    --list out/dictionary.tsv \
    --rest-dir out
```

All `seed*.tsv` rules are compiled into the dictionary, followed by as many rules of `out/typos_*.tsv` as fit the
budget, four Polish rules to one English. `out/dictionary.tsv` lists the rules of the dictionary, in the order they
were added. What did not fit is written to
`out/typos_pl_rest.tsv` and `out/typos_en_rest.tsv`. See the
[module README](../README.md#compiler-options) for all options.

## Files in the working folder

| File                                      | Made by                 | Read by                                           |
|-------------------------------------------|-------------------------|---------------------------------------------------|
| `own_<name>.txt`                          | `own_words.py`          | `gen.py`                                          |
| `stems_en.txt`                            | `own_words.py`, you     | `gen.py`, `own_words.py`                          |
| `gen.toml`                                | you                     | `gen.py`                                          |
| `seed*.tsv`                               | you                     | `compile_dictionary.py`, `gen.py`, `calibrate.py` |
| `words_pl.txt`, `words_en.txt`            | `gen.py`, you           | `gen.py`                                          |
| `real_pl.txt`, `real_en.txt`              | you                     | `gen.py`                                          |
| `out/real_{pl,en}_new.txt`                | `gen.py`                | you                                               |
| `out/typos_{pl,en}.tsv`, `out/report.txt` | `gen.py`                | `compile_dictionary.py` (typos)                   |
| `out/own_candidates.tsv`                  | `own_words.py`          | manual, copy the real typos into a `seed*.tsv`    |
| `out/typos_{pl,en}_rest.tsv`              | `compile_dictionary.py` | optional, `ahk2espanso.py`                        |

## Format of the rule files

`seed*.tsv` and `out/typos_*.tsv` have three tab-separated columns:

```text
mozę	może	shift
```

The third column is the kind of mistake: `swap`, `miss`, `extend`, `drop`, `strip`, `shift`, `double`, `insert`,
`subst`, `vowel` (see `MISTAKES` in `gen.py`). Two mistakes in one word: `swap,double`. Unknown: `manual`.

## Other languages

`gen.py` makes a list of typos for every language listed in `gen.toml`. A language fits when each of its letters is
typed with one of the keys `a`-`z`, alone or together with RightAlt. Swedish with `å`, `ä`, `ö` typed as
RightAlt+`w`, `a`, `o`, and English:

```toml
languages = ["sv", "en"]
layout = "swedish.json"    # {"å": "w", "ä": "a", "ö": "o"}

[alphabet]
sv = "abcdefghijklmnopqrstuvwxyzåäö"
en = "abcdefghijklmnopqrstuvwxyz"

[speller]
sv = "hunspell:sv_SE"
en = "hunspell:en_US"
```

- `languages`: the language codes of the `wordfreq` package. For a language that `wordfreq` does not have, write the
  frequencies to `dict/<lang>_wordfreq.txt`: lines of `word number`.
- `layout`: a JSON file with the letters typed with RightAlt and their keys. `compile_dictionary.py` gets the same
  file as `--layout`. When there are no such letters: `{}`.
- `[alphabet]`: the letters of each language. A language without an entry gets every letter of the keyboard.
- `[speller]`: the spelling dictionary that shortens `out/real_<lang>_new.txt`: `"morfeusz"` (Polish) or
  `"hunspell:NAME"` (the files `NAME.aff` and `NAME.dic`; `spylls` has `en_US`, `ru` and `sv_SE` built in). Without
  an entry every generated typo used at least `review_min_frequency` times per billion words is listed there.
- `[word_count]`, `[typo_count]`: one entry per language. Without an entry: 20000 words and 8000 typos.
- `key_rows`: the rows of the letter keys, when the keymap is not QWERTY.

Every file with `pl` or `en` in its name has a counterpart: `words_sv.txt`, `real_sv.txt`, `seed_sv.tsv`,
`out/typos_sv.tsv`. In `run.sh` the names in the `--seed` and `--ranked` lines have to change. `stems_en.txt` works
only for Polish together with English. The weights in `[weight]` are counted from Polish and English typos: count
them again with `calibrate.py` once `seed_<lang>.tsv` holds typos of the new language.

Not supported:

- letters with keys of their own, as `ä`, `ö`, `ü`, `ß` of the German layout and the national letters of most ISO
  layouts,
- a layout set in the operating system that moves the letters `a`-`z` to other keys (QWERTZ, AZERTY),
- letters typed with dead keys.

German typed on a layout that has these letters on RightAlt (EurKey, for example) fits.

The firmware knows 52 dictionary symbols: the keys A-Z and the same keys with RightAlt. The other layouts are
neither implemented nor tested: the module was made on keyboards with the US layout. The change should be possible
(a symbol has 6 bits, 11 values are free): ask your AI agent to rework the code. The places to change: the
conversion between keys and symbols in `autocorrect.c`, the class `Alphabet` in `compile_dictionary.py` and the
section "Keyboard" of `gen.py`.
