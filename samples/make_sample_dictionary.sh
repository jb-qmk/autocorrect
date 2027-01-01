#!/bin/bash
# Makes the small dictionary that is built into the firmware when there is no private one. Needs only plain Python.
# Run it again after a change of the sample lists or of the dictionary format, and commit the result.
cd "$(dirname "$0")" || exit 1

python3 ../tools/compile_dictionary.py \
    --layout ../tools/polish.json \
    --seed seed_pl.tsv \
    --seed seed_en.tsv \
    --ranked typos_pl.tsv:3 \
    --ranked typos_en.tsv:1 \
    --max-length 20 \
    --description "Sample PL/EN" \
    --output autocorrect_dictionary.h
