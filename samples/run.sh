#!/bin/bash
# The steps that make the dictionary, in the order they are run. Optional steps are commented out: uncomment what
# you need. Copy this folder next to your own data first (see tools/README.md) and set TOOLS and OUTPUT.
cd "$(dirname "$0")" || exit 1

# Folder with the scripts.
TOOLS=../tools
# The header the firmware is built with: users/<name>/private/autocorrect_dictionary.h in your userspace.
# autocorrect_replacements.h and autocorrect_metadata.h are written next to it.
OUTPUT=out/autocorrect_dictionary.h

# Own vocabulary and typo candidates from chat history: own_<name>.txt, stems_en.txt, out/own_candidates.tsv
#python3 $TOOLS/own_words.py --source claude --name NAME
#python3 $TOOLS/own_words.py --source chatgpt --path /path/to/unpacked/export --name NAME

# Weights of the kinds of mistake, counted from seed*.tsv. Copy them by hand into [weight] in gen.toml.
#python3 $TOOLS/calibrate.py

# Generated typos: out/typos_{pl,en}.tsv, out/report.txt, out/real_{pl,en}_new.txt. Takes several minutes.
python3 $TOOLS/gen.py || exit 1

python3 $TOOLS/compile_dictionary.py \
    --layout $TOOLS/polish.json \
    --seed seed_pl.tsv \
    --seed seed_en.tsv \
    --ranked out/typos_pl.tsv:3 \
    --ranked out/typos_en.tsv:1 \
    --budget 163840 \
    --max-length 20 \
    --description "PL/EN 3:1" \
    --output "$OUTPUT" \
    --list out/dictionary.tsv \
    --rest-dir out \
    --archive-dir out/archive
