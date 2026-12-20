# Dictionary tools

Scripts that prepare the dictionary compiled into the firmware. Python 3, standard library only, except where noted.

| Script                   | Purpose                                                                                      |
|--------------------------|----------------------------------------------------------------------------------------------|
| `compile_dictionary.py`  | Packs rule files into the dictionary header (see the [module README](../README.md))         |
| `gen.py`                 | Generates ranked typo lists for Polish and English from word frequencies                     |
| `fetch_dict.py`          | Exports word frequency lists from `wordfreq` (needs `wordfreq`)                              |
| `calibrate.py`           | Measures how often each kind of mistake occurs in real typos (needs `wordfreq`, `pyarrow`)   |
| `own_words.py`           | Collects your own vocabulary and typo candidates from Claude Code messages                   |
| `polish.json`            | Alphabet mapping for the extra Polish letters                                                |
| `requirements.txt`       | Python packages for `fetch_dict.py` and `calibrate.py`                                       |

`compile_dictionary.py` needs only rule files. The other scripts are an optional pipeline that produces such files.
The generator is tuned for Polish and English; the compiler is not.

## Working folder

The scripts do not use paths relative to themselves. They read their inputs from the **current directory** and write
their output there, so run them from a folder of your own, outside this repository, and call them by path. The
folder keeps your personal data, for example `users/<name>/private/autocorrect/`.

```sh
TOOLS=/path/to/modules/jbanaszczyk/autocorrect/tools
mkdir -p ~/my_dict && cd ~/my_dict
```

If you run them from `tools/` itself, everything lands in `tools/`; the module's `.gitignore` keeps the generated
folders out of Git.

## Running `gen.py`

```sh
python3 $TOOLS/gen.py
```

It takes about 6 minutes. It needs `dict/pl_wordfreq.txt` and `dict/en_wordfreq.txt`; create them first with
`fetch_dict.py`:

```sh
python3 -m venv .venv
.venv/bin/pip install -r $TOOLS/requirements.txt
.venv/bin/python $TOOLS/fetch_dict.py
```

Files in the working folder:

| File                                | Role                                                                                       |
|-------------------------------------|--------------------------------------------------------------------------------------------|
| `dict/{pl,en}_wordfreq.txt`         | Input, from `fetch_dict.py`. Frequency per billion words                                   |
| `words_pl.txt`, `words_en.txt`      | Words to protect. Created by `gen.py`, then yours to edit; `gen.py` only appends to them   |
| `own.txt`                           | Optional. Your vocabulary, `word count` per line; frequent words get a boost               |
| `stems_en.txt`                      | Optional. English words inflected the Polish way (`task` protects `tasków`, `taskiem`)     |
| `seed*.tsv`                         | Optional. Typos you really made; used only to measure the output in `out/report.txt`       |
| `out/typos_pl.tsv`, `out/typos_en.tsv` | Output: typo, word, kind of mistake, best ranked first                                  |
| `out/report.txt`                    | How much of your `seed*.tsv` the output covers, at several sizes                           |

Tune it with the constants at the top of `gen.py`: `TYPO_COUNT` (size of the output), `WORD_COUNT` (how many words
are protected), `WEIGHT` (how likely each kind of mistake is), `REAL_RATIO*` and `REAL_OTHER` (what counts as a real
word rather than a typo), `OWN_BOOST` and `OWN_KNOWN` (your vocabulary), `ENDINGS` (Polish inflection of English
words).

## Other scripts

```sh
.venv/bin/python $TOOLS/calibrate.py   # weights of the mistake kinds, from real typos
python3 $TOOLS/own_words.py            # out/own.txt, stems_en.txt, out/own_candidates.tsv
```

- `calibrate.py` reads `dict/gtc/pairs.tsv`. When it is missing, the script builds it from
  `dict/gtc/train.parquet`, the [GitHub Typo Corpus](https://huggingface.co/datasets/chirunder/github_typo_corrections),
  which you download first.
- `own_words.py` reads your Claude Code history in `~/.claude/projects` on the current host. It writes the counts to
  `out/own.txt` but never touches `own.txt`, which you maintain by hand. It appends to `stems_en.txt`; put `#` in
  front of a wrong word to keep it out. `out/own_candidates.tsv`, the unknown words one edit away from a known one, is
  overwritten on every run.

## Format of the rule files

`seed*.tsv` and `out/typos_*.tsv` have three tab-separated columns:

```text
mozę	może	shift
```

The third column is the kind of mistake: `swap`, `miss`, `extend`, `drop`, `strip`, `shift`, `double`, `insert`,
`subst`, `vowel` (see `variants()` in `gen.py`). Two mistakes in one word: `swap,double`. Unknown: `manual`.

The result is deterministic for a given `wordfreq` version (identical to the byte with 3.1.1); another version may give
different dictionaries.

## Building the dictionary

From the working folder:

```sh
python3 $TOOLS/compile_dictionary.py \
    --layout $TOOLS/polish.json \
    --manual seed_pl.tsv --manual seed_en.tsv \
    --ranked out/typos_pl.tsv:4 --ranked out/typos_en.tsv:1 \
    --max-length 20 \
    --output /path/to/userspace/users/<name>/private/autocorrect_dictionary.h \
    --ahk-dir out
```

All `seed*.tsv` rules go in, followed by as many of `out/typos_*.tsv` as fit the budget, four Polish rules to one
English. What did not fit is written to `out/typos_pl.ahk` and `out/typos_en.ahk`. See the
[module README](../README.md#compiler-options) for all options.
