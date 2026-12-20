#!/usr/bin/env python3
"""Exports wordfreq lists (Wikipedia, subtitles, news, books, web, Reddit, Twitter) to dict/<lang>_wordfreq.txt.

Needs the venv:  python3 -m venv .venv && .venv/bin/pip install wordfreq
  and run it from the working folder:  .venv/bin/python /path/to/tools/fetch_dict.py
Frequency is per billion words.
"""
import os

from wordfreq import get_frequency_dict

os.makedirs('dict', exist_ok=True)
for lang in ('pl', 'en'):
    with open(f'dict/{lang}_wordfreq.txt', 'w', encoding='utf-8') as out:
        for w, f in sorted(get_frequency_dict(lang, 'large').items(), key=lambda x: -x[1]):
            n = round(f * 1e9)
            if n >= 1 and w.isalpha():
                out.write(f'{w} {n}\n')
