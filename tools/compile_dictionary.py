#!/usr/bin/env python3
"""Compiles typo lists into the two arrays used by dictionary.c.

ac_dictionary[] is a trie of the typos, read from their last letter to the first. A node starts with a header byte
(terminal flag, run flag, count), followed by a reference if the node ends a typo, and by its children: either a run
of letters with a single way on, or a table of 3-byte entries (6-bit symbol, 18-bit offset of the child).

A reference says how to correct the typo: how many letters to delete, and which replacement to type.

    byte 0      bit 7: long offset, bit 6: the highest bit of the offset, bits 0-5: number of backspaces
    byte 1      low byte of the offset
    byte 2      long offset only: middle byte of the offset
    last byte   the counter that counts the corrections made by this rule, see CounterLayout

ac_replacements[] is the pool of replacements, each one a length byte and its symbols. A replacement is the part of the
corrected word that differs from the typo, so many rules share one. The short, 9-bit offset reaches the beginning of
the pool, where the most used replacements are. Offset 0 is the empty replacement.

ac_dictionary_metadata describes the compiled rules. Its identifier is a checksum of them, so the same rules always get
the same one.
"""

import argparse
import json
import math
import shutil
import zlib
from collections import Counter
from itertools import islice
from pathlib import Path
from typing import NamedTuple

DICTIONARY_FORMAT = 3
REPLACEMENTS_HEADER_NAME = 'autocorrect_replacements.h'
METADATA_HEADER_NAME = 'autocorrect_metadata.h'

MAX_COUNTERS = 128  # COUNTER_STORE_COUNTER_COUNT in the firmware
UNDO_COUNTER = 0    # the same in correction_statistics.c

MAX_OFFSET = 1 << 18
TERMINAL = 0x80
RUN = 0x40
COUNT = 0x3f

LONG_OFFSET = 0x80
HIGH_OFFSET_BIT = 0x40
MAX_BACKSPACES = 0x3f
SHORT_OFFSET_BITS = 9
LONG_OFFSET_BITS = 17
MAX_REPLACEMENT_LENGTH = 0xff


class Node:
    __slots__ = ('children', 'reference')

    def __init__(self):
        self.children = {}
        self.reference = None


class Alphabet:
    def __init__(self, path):
        extra = json.loads(Path(path).read_text(encoding='utf-8'))
        self.symbols = {chr(97 + i): i + 1 for i in range(26)}
        for char, key in extra.items():
            if len(char) != 1 or char.lower() != char or char in self.symbols or len(key) != 1 or not 'a' <= key <= 'z':
                raise ValueError(f'Invalid alphabet mapping: {char!r}: {key!r}')
            self.symbols[char] = 27 + ord(key) - ord('a')
        if len(set(self.symbols.values())) != len(self.symbols):
            raise ValueError('Alphabet mapping must be injective')

    def encode(self, word):
        return bytes(self.symbols[c] for c in word)

    def decode(self, word):
        chars = {symbol: char for char, symbol in self.symbols.items()}
        return ''.join(chars[symbol] for symbol in word)


def read_rules(path):
    """Yields (typo, correction, kind of mistake). A line without a kind gets 'manual'."""
    for number, line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(), 1):
        parts = line.partition('#')[0].split()
        if not parts:
            continue
        if len(parts) == 2:
            parts.append('manual')
        if len(parts) != 3:
            raise ValueError(f'{path}:{number}: expected typo, correction and kind of mistake')
        yield tuple(parts)


def ranked_source(text):
    """FILE or FILE:SHARE -> (path, share)"""
    path, colon, share = text.rpartition(':')
    if colon and share.isdigit() and int(share) > 0:
        return Path(path), int(share)
    return Path(text), 1


def interleave(sources):
    """Takes `share` rows from each (rows, share) source in turn. A source that runs out leaves the rest to the others.
    """
    sources = [(iter(rows), share) for rows, share in sources]
    while sources:
        remaining = []
        for rows, share in sources:
            chunk = list(islice(rows, share))
            yield from chunk
            if len(chunk) == share:
                remaining.append((rows, share))
        sources = remaining


def difference(typo, correction):
    """(how many letters to delete from the end of the typo, what to type instead)"""
    common = 0
    for a, b in zip(typo, correction):
        if a != b:
            break
        common += 1
    return len(typo) - common, correction[common:]


class ReplacementPool:
    """Single symbols first, in the order of their codes, then the longer replacements, the most used first."""

    def __init__(self, rules, symbols):
        uses = Counter(difference(typo, correction)[1] for typo, correction in rules)
        single = [bytes((symbol,)) for symbol in sorted(symbols)]
        longer = sorted((suffix for suffix in uses if len(suffix) > 1), key=lambda suffix: (-uses[suffix], suffix))
        self.data = bytearray(1)
        self.offsets = {b'': 0}
        for suffix in single + longer:
            self.offsets[suffix] = len(self.data)
            self.data.append(len(suffix))
            self.data.extend(suffix)
        if len(self.data) > 1 << LONG_OFFSET_BITS:
            raise OverflowError('Replacement pool is too big for its offsets')

    def reference(self, typo, correction, counter):
        backspaces, suffix = difference(typo, correction)
        offset = self.offsets[suffix]
        if offset < 1 << SHORT_OFFSET_BITS:
            low_bytes, width_flag = 1, 0
        else:
            low_bytes, width_flag = 2, LONG_OFFSET
        high_bit = HIGH_OFFSET_BIT if offset >> 8 * low_bytes else 0
        low_bits = offset & ((1 << 8 * low_bytes) - 1)
        return bytes((width_flag | high_bit | backspaces,)) + low_bits.to_bytes(low_bytes, 'little') + bytes((counter,))


class CompiledDictionary(NamedTuple):
    trie: bytes
    replacements: bytes
    short_references: int
    long_references: int

    @property
    def size(self):
        return len(self.trie) + len(self.replacements)


class CounterLayout(NamedTuple):
    """Which counter of corrections belongs to which rules.

    Counter 0 counts the corrections taken back with Backspace. Then every seed file has one counter for each kind of
    mistake. The rest is for the ranked rules: their list is cut into slices of equal size, and every slice has one
    counter for each kind of mistake.
    """
    seed_files: list
    seed_kinds: list
    ranked_kinds: list
    slice_size: int
    slice_count: int

    @property
    def first_ranked_counter(self):
        return UNDO_COUNTER + 1 + len(self.seed_files) * len(self.seed_kinds)

    @property
    def counter_count(self):
        return self.first_ranked_counter + self.slice_count * len(self.ranked_kinds)

    def seed_counter(self, file_index, kind):
        return UNDO_COUNTER + 1 + file_index * len(self.seed_kinds) + self.seed_kinds.index(kind)

    def slice_counter(self, slice_index, kind):
        return self.first_ranked_counter + slice_index * len(self.ranked_kinds) + self.ranked_kinds.index(kind)

    def ranked_counter(self, position, kind):
        return self.slice_counter(position // self.slice_size, kind)


def plan_counters(seed_files, seed_kinds, ranked_kinds):
    """`seed_kinds`, `ranked_kinds`: the kind of mistake of every seed rule and of every selected ranked rule."""
    layout = CounterLayout(list(seed_files), sorted(set(seed_kinds)), sorted(set(ranked_kinds)), 1, 0)
    if not ranked_kinds:
        return layout
    max_slices = (MAX_COUNTERS - layout.first_ranked_counter) // len(layout.ranked_kinds)
    if max_slices < 1:
        raise ValueError('Too many seed files or kinds of mistakes for the counters')
    slice_size = math.ceil(len(ranked_kinds) / max_slices)
    return layout._replace(slice_size=slice_size, slice_count=math.ceil(len(ranked_kinds) / slice_size))


class Metadata(NamedTuple):
    dictionary_id: int
    rule_count: int
    seed_rule_count: int
    dictionary_size: int
    description: str
    layout: CounterLayout

    def to_json(self):
        fields = self._asdict() | {'dictionary_id': f'0x{self.dictionary_id:08x}', 'layout': self.layout._asdict()}
        return json.dumps(fields, separators=(',', ':'))


def fingerprint(rules, counters, layout):
    """Depends on the rules, on their order and on the meaning of the counters."""
    checksum = zlib.crc32(json.dumps(layout).encode())
    for typo, correction in rules:
        for word in (typo, correction):
            checksum = zlib.crc32(bytes((len(word),)) + word, checksum)
        checksum = zlib.crc32(bytes((counters[typo],)), checksum)
    return checksum


def describe(rules, seed_rule_count, compiled, counters, layout, description='', dictionary_id=None):
    if dictionary_id is None:
        dictionary_id = fingerprint(rules, counters, layout)
    return Metadata(dictionary_id, len(rules), seed_rule_count, compiled.size, description, layout)


def dictionary_id_argument(text):
    """Decimal, or hexadecimal with 0x."""
    dictionary_id = int(text, 0)
    if not 0 <= dictionary_id < 1 << 32:
        raise ValueError
    return dictionary_id


def description_argument(text):
    """The keyboard types the description, and it can type only these characters."""
    if not (text.isascii() and text.isprintable()):
        raise argparse.ArgumentTypeError('use printable ASCII characters only')
    return text


def build_trie(rules, pool, counters):
    root = Node()
    for typo, correction in rules:
        node = root
        for symbol in reversed(typo):
            child = node.children.get(symbol)
            if child is None:
                child = Node()
                node.children[symbol] = child
            node = child
        node.reference = pool.reference(typo, correction, counters.get(typo, UNDO_COUNTER))
    return root


def serialize(root, limit=MAX_OFFSET):
    data = bytearray()

    def emit(node):
        offset = len(data)
        flags = TERMINAL if node.reference is not None else 0
        path = []
        tail = node
        if len(tail.children) == 1:
            while len(tail.children) == 1 and len(path) < COUNT:
                symbol, tail = next(iter(tail.children.items()))
                path.append(symbol)
                if tail.reference is not None:
                    break
            data.append(flags | RUN | len(path))
            if node.reference is not None:
                data.extend(node.reference)
            data.extend(path)
            emit(tail)
        else:
            children = sorted(node.children.items())
            data.append(flags | len(children))
            if node.reference is not None:
                data.extend(node.reference)
            start = len(data)
            data.extend(bytes(3 * len(children)))
            for i, (symbol, child) in enumerate(children):
                target = emit(child)
                if target >= MAX_OFFSET:
                    raise OverflowError('18-bit offset overflow')
                data[start + 3*i:start + 3*i + 3] = ((target << 6) | symbol).to_bytes(3, 'little')
        if len(data) > limit:
            raise OverflowError('Dictionary exceeds budget')
        return offset

    emit(root)
    return bytes(data)


def compile_rules(rules, symbols, budget=MAX_OFFSET, counters=None):
    """`symbols`: every symbol of the alphabet. `budget`: the limit of the trie and the replacements together.
    `counters`: the counter of every typo. They do not change the size, so they may be left out to measure it."""
    pool = ReplacementPool(rules, symbols)
    trie = serialize(build_trie(rules, pool, counters or {}), budget - len(pool.data))
    long_references = sum(bool(pool.reference(typo, correction, 0)[0] & LONG_OFFSET) for typo, correction in rules)
    return CompiledDictionary(trie, bytes(pool.data), len(rules) - long_references, long_references)


def fit(seed, ranked, symbols, budget):
    compiled = compile_rules(seed, symbols, budget)
    lo, hi = 0, len(ranked)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        try:
            candidate = compile_rules(seed + ranked[:mid], symbols, budget)
        except OverflowError:
            hi = mid - 1
        else:
            lo, compiled = mid, candidate
    return seed + ranked[:lo], compiled


def encode_rules(alphabet, seed_rows, ranked_rows, max_length):
    seed, ranked = {}, {}
    skipped = 0

    def encode(row):
        typo, correction = map(alphabet.encode, row)
        if not 0 < len(typo) <= max_length or not 0 < len(correction) <= MAX_REPLACEMENT_LENGTH or typo == correction:
            raise ValueError(f'Invalid rule: {row!r}')
        return typo, correction

    for row in seed_rows:
        typo, correction = encode(row)
        if typo in seed and seed[typo] != correction:
            raise ValueError(f'Conflicting seed rule: {row!r}')
        seed[typo] = correction
    for row in ranked_rows:
        try:
            typo, correction = encode(row)
        except (ValueError, KeyError):
            skipped += 1
            continue
        if typo in seed:
            continue
        if typo in ranked and ranked[typo] != correction:
            raise ValueError(f'Conflicting ranked rule: {row!r}')
        ranked.setdefault(typo, correction)
    return list(seed.items()), list(ranked.items()), skipped


def left_out(rows, corrected):
    """The rules of one ranked file for typos nothing corrects yet. Adds their typos to `corrected`."""
    rules = {}
    for typo, correction in rows:
        if not all(word.isalpha() and word == word.lower() for word in (typo, correction)) or typo == correction:
            raise ValueError(f'Invalid rule: {typo!r} -> {correction!r}')
        if typo in corrected:
            continue
        if rules.setdefault(typo, correction) != correction:
            raise ValueError(f'Conflicting rule: {typo!r}')
    corrected.update(rules)
    return list(rules.items())


def write_tsv(path, rules, kinds):
    with Path(path).open('w', encoding='utf-8', newline='\n') as out:
        for typo, correction in rules:
            out.write(f'{typo}\t{correction}\t{kinds.get((typo, correction), "manual")}\n')


def write_array_header(path, name, data, defines=()):
    with Path(path).open('w', encoding='ascii') as out:
        out.write('#pragma once\n#include <stdint.h>\n\n')
        out.writelines(f'#define {macro} {value}\n' for macro, value in defines)
        out.write(f'static const uint8_t {name}[{len(data)}] = {{\n')
        for i in range(0, len(data), 16):
            out.write('    ' + ', '.join(f'0x{x:02x}' for x in data[i:i+16]) + ',\n')
        out.write('};\n')


def c_string(text):
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def write_metadata_header(path, metadata):
    Path(path).write_text(f"""#pragma once
#include "dictionary.h"

#define AC_STATISTICS_COUNTER_COUNT {metadata.layout.counter_count}

static const ac_dictionary_metadata_t ac_dictionary_metadata = {{
    .dictionary_id = 0x{metadata.dictionary_id:08x},
    .rule_count = {metadata.rule_count},
    .seed_rule_count = {metadata.seed_rule_count},
    .dictionary_size = {metadata.dictionary_size},
    .description = {c_string(metadata.description)},
    .json = {c_string(metadata.to_json())},
}};
""", encoding='ascii')


def write_headers(dictionary_path, compiled, metadata, max_length):
    """The replacements and the metadata go to their own files in the same folder."""
    dictionary_path = Path(dictionary_path)
    write_array_header(dictionary_path, 'ac_dictionary', compiled.trie,
                       [('AC_DICTIONARY_FORMAT', DICTIONARY_FORMAT), ('AC_WORD_MAX_LENGTH', max_length)])
    write_array_header(dictionary_path.with_name(REPLACEMENTS_HEADER_NAME), 'ac_replacements', compiled.replacements)
    write_metadata_header(dictionary_path.with_name(METADATA_HEADER_NAME), metadata)


def archive(folder, args, metadata):
    """Keeps everything needed to understand the statistics of this dictionary later."""
    folder = folder / f'{metadata.dictionary_id:08x}'
    folder.mkdir(parents=True, exist_ok=True)

    def keep(path, name):
        shutil.copyfile(path, folder / name)
        return name

    inputs = {
        'layout': keep(args.layout, f'layout_{Path(args.layout).name}'),
        'seed': [keep(path, f'seed_{number}_{Path(path).name}') for number, path in enumerate(args.seed, 1)],
        'ranked': [{'file': keep(path, f'ranked_{number}_{path.name}'), 'share': share}
                   for number, (path, share) in enumerate(args.ranked, 1)],
    }
    parameters = {'budget': args.budget, 'max_length': args.max_length, 'nwords': args.nwords}
    (folder / 'dictionary.json').write_text(
        json.dumps({'metadata': json.loads(metadata.to_json()), 'inputs': inputs, 'parameters': parameters}, indent=2),
        encoding='utf-8')
    return folder


def print_ranked_tail(selected, origin, sources):
    last = {}
    for row in selected:
        source, rank = origin[row]
        if source not in last or rank > last[source][0]:
            last[source] = (rank, row)
    for source, (path, _, _) in enumerate(sources):
        if source in last:
            rank, (typo, correction) = last[source]
            print(f'  {path.name} ranked #{rank}: {typo} -> {correction}')
        else:
            print(f'  {path.name}: no ranked rules selected')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--layout', required=True)
    parser.add_argument('--seed', action='append', default=[], metavar='FILE',
                        help='Rules that are always included, such as your own recorded typos')
    parser.add_argument('--ranked', action='append', default=[], type=ranked_source, metavar='FILE[:SHARE]',
                        help='Rules to choose from, best first. With several files, SHARE rules are taken from each '
                             'in turn (default 1)')
    parser.add_argument('--budget', type=int, default=160 * 1024,
                        help='Flash for the dictionary and its replacements together, in bytes')
    parser.add_argument('--max-length', type=int, default=16)
    parser.add_argument('--nwords', type=int, help='Maximum total number of rules, including the seed rules')
    parser.add_argument('--output', type=Path,
                        help=f'QMK dictionary header. {REPLACEMENTS_HEADER_NAME} and {METADATA_HEADER_NAME} are '
                             'written next to it')
    parser.add_argument('--description', type=description_argument, default='', metavar='TEXT',
                        help='Any text about the dictionary, shown in the status report of the keyboard')
    parser.add_argument('--dictionary-id', type=dictionary_id_argument, metavar='ID',
                        help='32-bit identifier, used instead of the checksum of the rules')
    parser.add_argument('--list', type=Path, help='TSV of the rules in the dictionary, in the order they were added')
    parser.add_argument('--rest-dir', type=Path,
                        help='Folder for the ranked rules left out of the dictionary, one <name>_rest.tsv per ranked '
                             'file')
    parser.add_argument('--archive-dir', type=Path,
                        help='Folder for copies of the input files, in a subfolder named after the dictionary '
                             'identifier')
    args = parser.parse_args()
    if not (args.output or args.rest_dir or args.list):
        parser.error('At least one output is required')
    if args.nwords is not None and args.nwords < 0:
        parser.error('Invalid rule count limit')
    if not 1 <= args.budget <= MAX_OFFSET or not 1 <= args.max_length <= MAX_BACKSPACES:
        parser.error('Invalid budget or maximum word length')
    seed_rows = [(typo, correction) for path in args.seed for typo, correction, _ in read_rules(path)]
    sources = [(path, share, [(typo, correction) for typo, correction, _ in read_rules(path)])
               for path, share in args.ranked]
    seed_count = len({typo for typo, _ in seed_rows})
    if args.nwords is not None and args.nwords < seed_count:
        parser.error(f'Rule count limit is smaller than the seed rule count ({seed_count})')

    entries = list(interleave([([(source, rank, row) for rank, row in enumerate(rows, 1)], share)
                               for source, (_, share, rows) in enumerate(sources)]))
    origin = {}
    for source, rank, row in entries:
        origin.setdefault(row, (source, rank))

    alphabet = Alphabet(args.layout)
    seed, ranked, skipped = encode_rules(alphabet, seed_rows, [row for _, _, row in entries], args.max_length)
    if args.nwords is not None:
        ranked = ranked[:args.nwords - len(seed)]
    rules, compiled = fit(seed, ranked, alphabet.symbols.values(), args.budget)

    kinds = {}
    seed_file_of = {}
    for path in args.seed + [path for path, _ in args.ranked]:
        for typo, correction, kind in read_rules(path):
            kinds.setdefault((typo, correction), kind)
    for file_index, path in enumerate(args.seed):
        for typo, _, _ in read_rules(path):
            seed_file_of.setdefault(typo, file_index)
    words = [(alphabet.decode(typo), alphabet.decode(correction)) for typo, correction in rules]
    first_kinds = [kinds[rule].partition(',')[0] for rule in words]
    layout = plan_counters([Path(path).name for path in args.seed], first_kinds[:len(seed)], first_kinds[len(seed):])
    counters = {}
    for position, ((typo, _), (word, _), kind) in enumerate(zip(rules, words, first_kinds)):
        counters[typo] = (layout.seed_counter(seed_file_of[word], kind) if position < len(seed)
                          else layout.ranked_counter(position - len(seed), kind))
    compiled = compile_rules(rules, alphabet.symbols.values(), args.budget, counters)
    metadata = describe(rules, len(seed), compiled, counters, layout, args.description, args.dictionary_id)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_headers(args.output, compiled, metadata, args.max_length)
    if args.list:
        args.list.parent.mkdir(parents=True, exist_ok=True)
        write_tsv(args.list, words, kinds)
    print(f'{len(rules)} rules ({len(seed)} seed, {len(rules)-len(seed)} ranked), {compiled.size} bytes, {skipped} unsupported ranked rules')
    print(f'  dictionary id: 0x{metadata.dictionary_id:08x}')
    print(f'  trie: {len(compiled.trie)} bytes, replacements: {len(compiled.replacements)} bytes, '
          f'references: {compiled.short_references} short, {compiled.long_references} long')
    print(f'  counters: {layout.counter_count}, {layout.slice_count} slices of {layout.slice_size} ranked rules')
    print_ranked_tail(words[len(seed):], origin, sources)

    if args.rest_dir:
        args.rest_dir.mkdir(parents=True, exist_ok=True)
        corrected = {alphabet.decode(typo) for typo, _ in rules}
        for path, _, rows in sources:
            target = args.rest_dir / (path.stem + '_rest.tsv')
            rest = left_out(rows, corrected)
            write_tsv(target, rest, kinds)
            print(f'  {target.name}: {len(rest)} rules left out of the dictionary')

    if args.archive_dir:
        folder = archive(args.archive_dir, args, metadata)
        write_tsv(folder / 'rules.tsv', words, kinds)
        print(f'  inputs archived in {folder}')


if __name__ == '__main__':
    main()
