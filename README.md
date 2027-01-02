# Dictionary tools

[Wersja polska](README_PL.md)

The keyboard firmware corrects typos by itself. For that it needs a dictionary: a list of rules "typo → correct
word". This folder holds the scripts that make the dictionary, and this file describes how to prepare one.

The examples are Polish and English typed on a US layout, with the Polish letters on RightAlt. For another language
see [Other languages](#other-languages). For ready lists of typos `compile_dictionary.py` and the
[module README](../README.md) are enough.

The scripts work offline: they read local files only. The data the dictionary is made from is personal (your words,
your typos), so keep it outside this repository, in a working folder of your own. [samples/](../samples/) is a small
example of such a folder.

## Why a personal dictionary

How many rules fit depends on the keyboard. The autocorrect built into QMK limits its dictionary to 64 kB.
A controller with 32 kB of Flash, such as a Pro Micro, has hardly any room for a dictionary at all. The keyboards
this module was written on have 256 kB of Flash: about 160 kB is free for the dictionary, and that holds about
12 thousand rules (see [Dictionary capacity](../README.md#dictionary-capacity)). That is the comfortable case.

Even then the dictionary holds a small part of what can be mistyped:

- one word can be mistyped in more than ten ways,
- a Polish word has between ten and several dozen forms, and each form has its own typos,
- English comes on top of that.

Out of the 80 thousand most frequent Polish and English words `gen.py` makes over 7 million typos. With 12 thousand
rules, one of them in six hundred gets a rule. With less Flash, fewer still.

So the rules have to be the typos that will really happen, and that depends on the person: which words that person
uses and which mistakes that person makes. That is why the dictionary is fitted to one person. The smaller the
budget (`--budget` of `compile_dictionary.py`), the more this choice matters.

## Two kinds of typos

Everything below is built on this distinction:

- a **recorded typo** really happened and was written down,
- a **generated typo** is a prediction of `gen.py`: it has not happened yet, but it is probable for a person who
  makes such mistakes.

The dictionary holds all recorded typos and as many generated ones as fit.

### Recorded typos

They are in `seed_pl.tsv` and `seed_en.tsv`. The ones this module was developed with come from two sources:

- **A list collected by hand for a year** in
  [typing-helpers-dyslexic](https://github.com/jbanaszczyk/typing-helpers-dyslexic): several dozen typos. Not many.
- **Chat logs of Claude Code.** They hold what was really typed on the keyboard, mistakes included. `own_words.py`
  finds in them the words that look like typos. After a review by hand about a hundred per language are left.

Another source can be the history of ChatGPT; its export takes a few days to arrive.

Together that is a few hundred typos. Far from real statistics, but the data is real.

One line is a typo, the correct word and the kind of mistake, separated by tabs:

```text
mozę	może	shift
```

The kinds of mistake:

| Name     | What happened                                 | Example                |
|----------|-----------------------------------------------|------------------------|
| `swap`   | two neighbouring letters in the wrong order   | `jset` → jest          |
| `miss`   | a letter left out                             | `kokretny` → konkretny |
| `extend` | RightAlt held for the next letter too         | `włąśnie` → właśnie    |
| `drop`   | one Polish letter typed without RightAlt      | `równiez` → również    |
| `strip`  | all Polish letters typed without RightAlt     | `sie` → się            |
| `shift`  | RightAlt held for the next letter instead     | `mozę` → może          |
| `vowel`  | a typed for e, or e for a                     | `tamplate` → template  |
| `double` | a letter typed twice                          | `weersji` → wersji     |
| `insert` | a neighbouring key pressed as well            | `froim` → from         |
| `subst`  | a neighbouring key pressed instead            | `znowi` → znowu        |

Two mistakes in one word are written as `swap,double`. When the kind is unknown: `manual`.

Recorded typos are used twice:

1. All of them are compiled into the dictionary, always.
2. `calibrate.py` counts from them how probable each kind of mistake is. The result is the `[weight]` table in
   `gen.toml`. With a few hundred typos the weights of the frequent kinds are reliable; the weights of the rare
   kinds are approximate.

### Generated typos

Recorded typos are too few to fill the dictionary. `gen.py` generates the rest:

1. It takes the most frequent Polish and English words: 60 000 and 20 000 by default.
2. In every word it makes every mistake of the table above, in every possible place. The word "może" gives `mżoe`,
   `moze`, `mozę`, `możę` and more.
3. It drops the typos that must not be corrected (the list is below).
4. It gives each remaining typo a score: frequency of the word × weight of the kind of mistake. `jset` has a high
   score, because "jest" is one of the most frequent words and swapping two letters is a frequent mistake.
5. It sorts the typos, the highest score first, and writes the best ones to `out/typos_pl.tsv` and
   `out/typos_en.tsv`: 32 000 and 8 000 by default.

The first letter of a word is never changed. In a short word only RightAlt mistakes are made.

**Where the words and their frequencies come from:**

- `wordfreq` is a ready list: a word and how often it occurs in Wikipedia, news, books and forums. It is general. It
  knows nothing about the vocabulary of a programmer.
- `own_<name>.txt` holds your own words, counted by `own_words.py` from text you typed. A word found there gets
  a higher frequency. Every source (a machine, another chat) has its own file, and `gen.py` adds them all up.
- `words_pl.txt` and `words_en.txt` list the words for which `gen.py` generates typos. `gen.py` creates them. You can
  delete a word there or add one.

**Which typos are never corrected.** A correction that changes a good word into another word is worse than no
correction. `gen.py` drops a generated typo when it:

- is an ordinary word: `form` is "from" with two letters swapped, but it is a word,
- is a word of the other language: `jets` is the Polish "jest" with two letters swapped, but it is an English word,
- is a Polish form of an English word: "tasków", "commitem". Such words are listed in `stems_en.txt`, once, without
  endings: `task` covers all its forms,
- is listed in `real_pl.txt` or `real_en.txt`. These are correct words that look like a typo of another word:
  `naprawę` is "naprawdę" with one letter missing. You keep these lists by hand, as described below,
- fits several words: `taks` may be a typo of "task", "tasks" or "takes", so a correction would be a guess,
- is corrected to a different word in each language: `tylo` is "tylko" in Polish and "typo" in English.

Polish words without their Polish letters ("moze", "jesli") are judged less strictly. They are frequent on the web,
so they look like ordinary words, and they are the typos that most need correcting. The thresholds are in
`gen.toml`, each with a comment.

These rules are general, and mistakes are personal. If you really type `jets` for "jest" or `tylo` for "tylko",
write that typo into `seed_*.tsv`. A recorded typo is compiled into the dictionary whatever the rules say.

## Diagram

```mermaid
flowchart TD
    LIST["list collected by hand"] --> SEED
    LOGS["chat logs"] -->|candidates, reviewed by hand| SEED
    LOGS --> OWN["own words<br>own_*.txt"]
    SEED["RECORDED TYPOS<br>seed_*.tsv"] --> WEIGHTS["weights of the kinds of mistake<br>gen.toml"]
    WEIGHTS --> GEN
    OWN --> GEN
    WF["word frequencies<br>wordfreq"] --> GEN
    GEN["GENERATED TYPOS<br>out/typos_*.tsv"] -->|as many as fit| FW
    SEED -->|all| FW["dictionary in the firmware<br>autocorrect_dictionary.h"]
    GEN -->|the rest| REST["AutoHotkey, Espanso<br>out/typos_*_rest.tsv"]
```

## What is compiled into the firmware

`compile_dictionary.py` fills the dictionary in this order:

1. all recorded typos (option `--seed`),
2. generated typos (option `--ranked`), the highest score first, until the room runs out. The number after the
   colon sets the proportion: in `samples/run.sh` three Polish typos to one English.

What is left to look at afterwards:

- `out/dictionary.tsv`: what was compiled into the dictionary, in the order it was added,
- `out/typos_*_rest.tsv`: the generated typos that did not fit. `ahk2espanso.py` converts them to AutoHotkey or
  Espanso,
- `out/report.txt`: a check. How many of the recorded typos `gen.py` would have generated by itself, and why it did
  not generate the rest.

## Edits by hand and their effect

| File                           | Line                       | Effect                                                    |
|--------------------------------|----------------------------|-----------------------------------------------------------|
| `seed_pl.tsv`, `seed_en.tsv`   | typo, word, kind           | the firmware always corrects this typo                    |
| `real_pl.txt`, `real_en.txt`   | word                       | `gen.py` never makes a typo out of this word              |
| `real_pl.txt`, `real_en.txt`   | `#word`                    | the word stays a typo, `gen.py` does not ask again        |
| `stems_en.txt`                 | English word               | its Polish forms are never typos                          |
| `stems_en.txt`                 | `#word`                    | switched off, `own_words.py` does not add it again        |
| `words_pl.txt`, `words_en.txt` | word                       | `gen.py` generates the typos of this word                 |
| `words_pl.txt`, `words_en.txt` | deleted line, `#word`      | no generated rule corrects a typo to this word            |
| `own_<NAME>.txt`               | not edited by hand         | how often each of your own words is used                  |

- **`seed_*.tsv` wins over everything.** Its rules are added to the dictionary before the generated ones, also when
  the typo is listed in `real_*.txt`. A wrong line (a typo longer than `--max-length`, a letter outside the
  alphabet, two different corrections of one typo) stops `compile_dictionary.py` with a message.
- **`real_*.txt` works for both languages.** A word listed in either file is a typo of neither a Polish nor an
  English word.
- **`stems_en.txt`**: the forms are made from the endings in `POLISH_ENDINGS` in `gen.py` (`task` → "tasków",
  "taskiem"). `own_words.py` does not list such forms in `out/own_candidates.tsv` either.
- **`own_<NAME>.txt`** is written by `own_words.py`. Every use of a word adds `own_word_bonus` to its frequency, so
  one line edited by hand changes almost nothing. What matters is a new large source of text: the logs of another
  machine, a ChatGPT export.

What to run after a change:

- `seed_*.tsv`: `compile_dictionary.py`. After many new lines `calibrate.py` first, because the weights are counted
  from `seed_*.tsv` only.
- `real_*.txt`, `stems_en.txt`, `words_*.txt`, `own_<NAME>.txt`: `gen.py`, then `compile_dictionary.py`.
- A `#word` line in `real_*.txt`: nothing.

## What to do when...

The steps are in `run.sh`, in the order they are run. Usually they are run one at a time, so the ones not needed are
commented out. The file is also a cheat sheet: it shows what comes after what.

The scripts read and write in the current directory, that is in the working folder. Their arguments are described
in the [Script reference](#script-reference).

### ...the firmware does not correct a typo you make

Add it to `seed_pl.tsv` or `seed_en.tsv` and run `compile_dictionary.py`. `gen.py` does not have to run again:
recorded typos are always compiled into the dictionary.

### ...the firmware corrects a good word

On the spot: Backspace undoes the correction. For good: find the rule in `out/dictionary.tsv` and remove its cause.

- An English word with a Polish ending: add the English word to `stems_en.txt`.
- The rule comes from `seed_*.tsv`: delete that line.
- The corrected word is a good word that only resembles another one: add it to `real_pl.txt` or `real_en.txt`.
- No typo should ever be corrected to that word: delete the word from `words_*.txt`.

Then run `gen.py` and `compile_dictionary.py`.

### ...`gen.py` has finished

Go through `out/real_pl_new.txt` and `out/real_en_new.txt`. They hold the generated typos that a spelling
dictionary (Morfeusz for Polish, Hunspell for English: `[speller]` in `gen.toml`) knows as correct words, the most
frequent first:

```text
naprawę	4365	# -> naprawdę (miss)
```

Columns: the word, how often it is used, what the firmware would correct it to. Move each line to `real_pl.txt` or
`real_en.txt`:

- unchanged, when it is a good word. `gen.py` stops making a typo out of it,
- with `#` in front, when it is a typo after all (`#tez`). It stays a typo, and `gen.py` does not ask about it
  again.

A line left in `out/` changes nothing: the word is still a typo and is listed again by the next run. Words rarer
than `review_min_frequency` of `gen.toml` are not listed. Both spelling dictionaries check the typos of both
languages: `cos` (from the Polish "coś") is written to `out/real_en_new.txt`.

### ...there are new chat logs

Run `own_words.py`. Two of the three things it writes need a review by hand:

- it adds the new words to `own_<NAME>.txt`. Nothing to review,
- it appends to `stems_en.txt` the English words it found with Polish endings. **Check what it appended.** Put `#`
  in front of a wrong word,
- it writes `out/own_candidates.tsv`. **Go through it.** Copy the real typos to `seed_*.tsv`.

Two things that are easy to forget:

- `out/own_candidates.tsv` is overwritten by every run. Notes written into it are lost.
- Claude Code deletes old chat logs after 30 days. `"cleanupPeriodDays": 3650` in `~/.claude/settings.json` keeps
  them longer.

### ...there are many new recorded typos

Run `calibrate.py` and copy the weights it prints into `gen.toml`. Then run `gen.py` and `compile_dictionary.py`.
Not worth it after a few new typos.

### ...you move to another computer

Take `seed_*.tsv`, `own_*.txt`, `stems_en.txt`, `real_*.txt`, `gen.toml`, `run.sh`, and `words_*.txt` if you edited
them by hand. `dict/` and `out/` are made again.

## Pitfalls

- **A common typo looks like a word.** `commited` is so widespread that the `wordfreq` list has it. Used in your own
  texts, it gains frequency like any known word. `gen.py` then takes it for a real word and generates no correction
  to "committed". Write such typos into `seed_*.tsv`.
- **More generated typos help little.** Real typos are typos of rare words, and those words are far down the
  ranking. That is why recorded typos are always compiled into the dictionary and do not compete with the generated
  ones.

## Files in the working folder

| File                              | What it is                                    | Written by                       | Read by                                           |
|-----------------------------------|-----------------------------------------------|----------------------------------|---------------------------------------------------|
| `seed_pl.tsv`, `seed_en.tsv`      | recorded typos                                | you                              | `compile_dictionary.py`, `gen.py`, `calibrate.py` |
| `own_<NAME>.txt`                  | own words with counts                         | `own_words.py`                   | `gen.py`                                          |
| `stems_en.txt`                    | English words used with Polish endings        | `own_words.py` appends, you      | `gen.py`, `own_words.py`                          |
| `real_pl.txt`, `real_en.txt`      | words that are never typos                    | you                              | `gen.py`                                          |
| `gen.toml`                        | settings                                      | you                              | `gen.py`                                          |
| `run.sh`                          | the steps, in the order they are run          | you                              |                                                   |
| `words_pl.txt`, `words_en.txt`    | words for which typos are generated           | `gen.py` appends, you            | `gen.py`                                          |
| `dict/`                           | word frequencies exported from `wordfreq`     | `gen.py`                         | `gen.py`, `own_words.py`                          |
| `out/typos_{pl,en}.tsv`           | generated typos                               | `gen.py`                         | `compile_dictionary.py`                           |
| `out/real_{pl,en}_new.txt`        | generated typos that are words, to be decided | `gen.py`                         | you                                               |
| `out/report.txt`                  | check against the recorded typos              | `gen.py`                         | you                                               |
| `out/own_candidates.tsv`          | probable typos found in the imported text     | `own_words.py`                   | you                                               |
| `out/dictionary.tsv`              | the rules of the dictionary                   | `compile_dictionary.py`          | you                                               |
| `out/typos_{pl,en}_rest.tsv`      | generated typos that did not fit              | `compile_dictionary.py`          | optional, `ahk2espanso.py`                        |
| `archive/<dictionary id>/`        | copies of the files a dictionary was made from | `compile_dictionary.py`         | you, to understand old statistics                 |

`dict/`, `out/` and unedited `words_*.txt` can be deleted at any time: the scripts make them again.

## What is private

Do not publish your working folder without thinking about it:

- `own_*.txt` and `out/own_candidates.tsv` are made from private conversations. A list of words gives away the names
  of projects and people.
- `seed_*.tsv` usually come from the same conversations.
- `autocorrect_dictionary.h` and `autocorrect_replacements.h` contain all recorded typos and their corrections.

Only the small examples in [samples/](samples/) are distributed with the module.

## Without a private dictionary

The firmware uses `autocorrect_dictionary.h`, `autocorrect_replacements.h` and `autocorrect_metadata.h` from the
`private/` folder of your userspace. If there are none, it is built with the same three files from `samples/`, a few dozen rules that only show that the module works, and the compiler prints a
message about it. After changing the sample lists make it again with `samples/make_sample_dictionary.sh`.

`samples/run.sh` generates a full-size dictionary from the same samples, in a few minutes.

## Statistics

The keyboard counts its corrections, to show which part of the dictionary is worth its space and which mistakes are
really made. It does not count single rules. One counter covers:

- one kind of mistake in one seed file, or
- one kind of mistake in one slice of the ranked rules; the slices have equal size, the first one holds the best rules,
- and one more counts the corrections taken back with Backspace. Such a correction is removed from its own counter.

```sh
python3 tools/correction_statistics.py retrieve statistics.json
python3 tools/correction_statistics.py show statistics.json
python3 tools/correction_statistics.py restore statistics.json
```

`retrieve` changes nothing in the keyboard. `restore` replaces its counters, for example after the EEPROM was cleared,
and works only with the dictionary the file comes from. The keyboard must be connected with a cable. If it is not found,
add `--interface` with the number of its Raw HID interface.

Do not read the totals as weights for `gen.toml`. A mistake is counted only if there is a rule for it, so a kind with many
rules always collects more corrections than a kind with few.

Counters survive a power loss only if the firmware is built with `#define AC_STATS_EEPROM_ENABLE`. They take the last
part of the EEPROM, outside the settings of QMK. An EEPROM emulated in the Flash of the MCU works too, with a small
risk: QMK rewrites all of it from time to time, and a power loss at that very moment loses everything stored there.
`ACX_STATS_FLUSH` writes the counters at once, normally it happens after every few corrections. To save the last few as
well, call `ac_statistics_flush()` when the keyboard has been idle for some time.

A new dictionary has a new identifier and starts from zero. To understand old statistics later, keep the files the
dictionary was made from: `compile_dictionary.py --archive-dir FOLDER` copies them to a subfolder named after the
identifier. They are as private as the dictionary.

Raw HID reports must be passed to the module:

```c
#include "statistics_raw_hid.h"

void raw_hid_receive(uint8_t* data, uint8_t length) {
    ac_statistics_raw_hid_receive(data, length); // false: the report is not for this module
}
```

## Script reference

The packages in `requirements.txt` are needed by `gen.py` (`wordfreq` only for the first export of the frequencies;
`morfeusz2` and `spylls` are spelling dictionaries that work offline, needed only when `[speller]` in `gen.toml`
names them), by `ahk2espanso.py` (`pyyaml`) and by
`correction_statistics.py` (`hidapi`).

### `own_words.py`: your vocabulary

```sh
python3 $TOOLS/own_words.py --name NAME --source claude|chatgpt [--path DIR]
```

Imports text you typed yourself. The more text, the better. `--name` identifies the source, for example a machine
or a chat: one source, one `own_<NAME>.txt`.

| `--source` | Reads                                                                              |
|------------|------------------------------------------------------------------------------------|
| `claude`   | Claude Code logs: `~/.claude/projects/*/*.jsonl`, or `DIR/*/*.jsonl` with `--path` |
| `chatgpt`  | an unpacked ChatGPT export: `DIR/conversations.json`. `--path` is required         |

From both sources only the messages of the user are read. Pasted text, code, paths, voice messages and word lists
are skipped.

Writes:

- `own_<NAME>.txt`: each word and how many times it was typed. A rerun keeps the larger of the old and the new
  count of each word.
- `stems_en.txt`: English words found with Polish endings (`task`, found as `tasków`). Only appended to.
- `out/own_candidates.tsv`: unknown words one mistake away from a known word. Columns: how many times typed, typo,
  guessed word, kind of mistake, language of the guess, log10 of the frequency of the guess. No script reads this
  file.

Another source of text (e-mail, notes, another chat) is added in `own_words.py`: it is a function that yields the
text of each message, registered in `SOURCES`. `read_claude_messages()` is the example to copy. The text must be
typed by you: quoted and pasted text adds the words and typos of other people.

### `calibrate.py`: weights of the kinds of mistake

```sh
python3 $TOOLS/calibrate.py
```

Reads `seed*.tsv`. Prints one table per language and one for both languages together:

```text
seed en + pl (the weights are shared by both languages): 334 typos, not modelled 10%
  kind    made share weight
  miss     103  31%   1.07
  swap      84  25%   1.00
  extend    19   6%   4.05
```

- `made`: how many of the recorded typos are mistakes of this kind,
- `weight`: how probable one typo of this kind is, compared with `swap`. It is `made` divided by the number of typos
  of this kind that `gen.py` makes out of the same words, and then divided by the same ratio for `swap`,
- `not modelled`: recorded typos that `gen.py` makes with none of its kinds of mistake.

The last column of the last table is copied by hand into `[weight]` in `gen.toml`.

### `gen.py`: generated typos

```sh
python3 $TOOLS/gen.py          # several minutes
```

Reads `gen.toml`, `own_*.txt`, `stems_en.txt`, `words_*.txt`, `real_*.txt` and `seed*.tsv`. The first run exports
the word frequencies from the `wordfreq` package to `dict/`.

Writes:

- `out/typos_pl.tsv`, `out/typos_en.tsv`: typo, word, kind of mistake, the highest score first.
- `words_pl.txt`, `words_en.txt`: the words for which typos are generated. Created when missing. Later `gen.py` only
  appends to them, when `word_count` grows, so they can be edited by hand.
- `out/real_pl_new.txt`, `out/real_en_new.txt`: generated typos that a spelling dictionary knows as words. A word of
  both languages is written once, to the file of the language that uses it more.
- `out/report.txt`: a check of the result against the recorded typos.

`gen.py` only reads `real_pl.txt` and `real_en.txt`.

Settings are optional, in `gen.toml` in the working folder. A missing setting keeps the default written in `gen.py`.
A misspelled name is an error. [samples/gen.toml](../samples/gen.toml) lists every setting with a comment and an
example.

| Setting                                    | Meaning                                                               |
|--------------------------------------------|-----------------------------------------------------------------------|
| `languages`                                | the languages, see [Other languages](#other-languages)                |
| `layout`, `key_rows`                       | the letters typed with RightAlt, the rows of the letter keys          |
| `[alphabet]`                               | the letters of each language                                          |
| `[speller]`                                | the spelling dictionary of each language                              |
| `[word_count]`                             | for how many of the most frequent words typos are generated           |
| `[typo_count]`                             | how many typos are written to `out/typos_*.tsv`                       |
| `[weight]`                                 | how probable each kind of mistake is                                  |
| `min_word_length`, `max_word_length`       | length of the words for which typos are generated                     |
| `letter_mistake_min_length`                | in a shorter word only RightAlt mistakes are made                     |
| `missing_letter_min_length`                | in a shorter word no letter is left out                               |
| `protected_first_letters`                  | how many letters at the start of a word are never changed             |
| `real_word_ratio`, `real_word_ratio_ralt`  | how frequent a typo has to be to count as a word                      |
| `real_word_other_language`                 | how frequent it has to be to count as a word of another language      |
| `review_min_frequency`                     | how frequent a word has to be to be listed in `out/real_*_new.txt`    |
| `ambiguity_margin`                         | when a typo that fits two words is still corrected                    |
| `own_word_bonus`, `own_word_min_frequency` | how much a word of `own_*.txt` gains                                  |
| `report_scales`                            | list sizes compared in `out/report.txt`                               |

### `compile_dictionary.py`: the dictionary

```sh
python3 $TOOLS/compile_dictionary.py \
    --layout $TOOLS/polish.json \
    --seed seed_pl.tsv --seed seed_en.tsv \
    --ranked out/typos_pl.tsv:3 --ranked out/typos_en.tsv:1 \
    --max-length 20 \
    --output /path/to/userspace/users/<name>/private/autocorrect_dictionary.h \
    --list out/dictionary.tsv \
    --rest-dir out
```

Two more headers, `autocorrect_replacements.h` and `autocorrect_metadata.h`, are written next to the first one. All
three come from one run and work only together: copy them all. `--budget` limits their total size. The format is described at the top of `compile_dictionary.py`.

`autocorrect_metadata.h` tells what is in the dictionary: the number of rules and of seed rules, the size, the text given
with `--description` and an identifier. The identifier is a checksum of the rules; `--dictionary-id` sets another one.
The firmware reads them with the `ac_get_*()` functions of `autocorrect.h`, for example for a status report.

All options are described in the [module README](../README.md#compiler-options).

### `ahk2espanso.py`: typo lists for the computer

```sh
python3 $TOOLS/ahk2espanso.py --input out/typos_pl_rest.tsv --output typos_pl.ahk
python3 $TOOLS/ahk2espanso.py --input my_old_list.ahk --output seed_candidates.tsv
```

Converts between TSV, AutoHotkey hotstrings (`.ahk`) and Espanso matches (`.yml`), in any direction. The format is
taken from the file extension. Only plain "word → word" rules are supported; anything else in the input is an
error.

## File formats

### Typo lists

`seed*.tsv` and `out/typos_*.tsv` have three columns separated by tabs: typo, correct word, kind of mistake.

```text
mozę	może	shift
```

### Word lists

`words_*.txt`, `real_*.txt` and `stems_en.txt` share one format (`read_word_list()` in `gen.py`). One word per line;
columns are separated by any number of spaces or tabs:

```text
word
word 1234
word 1234  # comment
#word 1234 # comment
# word
# Any other text
```

A number may follow the word and a `#` comment may end the line; the scripts ignore both. `#` in front of the word,
with or without spaces after it, switches the word off. What that means depends on the file: no typos are generated
for the word (`words_*.txt`), the word stays a typo (`real_*.txt`), the word is not proposed again (`stems_en.txt`).
Any other line starting with `#` is a comment. A line that is neither is an error.

## Other languages

`compile_dictionary.py` works with any alphabet, see
[Define your language alphabet](../README.md#define-your-language-alphabet).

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
