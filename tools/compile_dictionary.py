#!/usr/bin/env python3

import argparse
import json
from pathlib import Path
from itertools import islice

MAX_OFFSET = 1 << 18
TERMINAL = 0x80
RUN = 0x40
COUNT = 0x3f


class Node:
    __slots__ = ('children', 'replacement')

    def __init__(self):
        self.children = {}
        self.replacement = None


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


def replacement(typo, correction):
    common = 0
    for a, b in zip(typo, correction):
        if a != b:
            break
        common += 1
    suffix = correction[common:]
    return bytes((len(typo) - common, len(suffix))) + suffix


def build_trie(rules):
    root = Node()
    for typo, correction in rules:
        node = root
        for symbol in reversed(typo):
            child = node.children.get(symbol)
            if child is None:
                child = Node()
                node.children[symbol] = child
            node = child
        node.replacement = replacement(typo, correction)
    return root


def serialize(root, limit=MAX_OFFSET):
    data = bytearray()

    def emit(node):
        offset = len(data)
        flags = TERMINAL if node.replacement is not None else 0
        path = []
        tail = node
        if len(tail.children) == 1:
            while len(tail.children) == 1 and len(path) < COUNT:
                symbol, tail = next(iter(tail.children.items()))
                path.append(symbol)
                if tail.replacement is not None:
                    break
            data.append(flags | RUN | len(path))
            if node.replacement is not None:
                data.extend(node.replacement)
            data.extend(path)
            emit(tail)
        else:
            children = sorted(node.children.items())
            data.append(flags | len(children))
            if node.replacement is not None:
                data.extend(node.replacement)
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


def compile_rules(rules, budget=MAX_OFFSET):
    return serialize(build_trie(rules), budget)


def fit(manual, ranked, budget):
    blob = compile_rules(manual, budget)
    lo, hi = 0, len(ranked)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        try:
            candidate = compile_rules(manual + ranked[:mid], budget)
        except OverflowError:
            hi = mid - 1
        else:
            lo, blob = mid, candidate
    return manual + ranked[:lo], blob


def encode_rules(alphabet, manual_rows, ranked_rows, max_length):
    manual, ranked = {}, {}
    skipped = 0

    def encode(row):
        typo, correction = map(alphabet.encode, row)
        if not 0 < len(typo) <= max_length or not 0 < len(correction) <= 255 or typo == correction:
            raise ValueError(f'Invalid rule: {row!r}')
        return typo, correction

    for row in manual_rows:
        typo, correction = encode(row)
        if typo in manual and manual[typo] != correction:
            raise ValueError(f'Conflicting manual rule: {row!r}')
        manual[typo] = correction
    for row in ranked_rows:
        try:
            typo, correction = encode(row)
        except (ValueError, KeyError):
            skipped += 1
            continue
        if typo in manual:
            continue
        if typo in ranked and ranked[typo] != correction:
            raise ValueError(f'Conflicting ranked rule: {row!r}')
        ranked.setdefault(typo, correction)
    return list(manual.items()), list(ranked.items()), skipped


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


def write_ahk(path, rules):
    with Path(path).open('w', encoding='utf-8-sig', newline='\n') as out:
        for typo, correction in rules:
            out.write(f'::{typo}::{correction}\n')


def write_header(path, blob, max_length):
    with Path(path).open('w', encoding='ascii') as out:
        out.write('#pragma once\n#include <stdint.h>\n\n')
        out.write(f'#define AC_DICTIONARY_FORMAT 1\n#define AC_WORD_MAX_LENGTH {max_length}\n')
        out.write(f'static const uint8_t ac_dictionary[{len(blob)}] = {{\n')
        for i in range(0, len(blob), 16):
            out.write('    ' + ', '.join(f'0x{x:02x}' for x in blob[i:i+16]) + ',\n')
        out.write('};\n')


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
    parser.add_argument('--manual', action='append', default=[], metavar='FILE')
    parser.add_argument('--ranked', action='append', default=[], type=ranked_source, metavar='FILE[:SHARE]',
                        help='Rules to choose from, best first. With several files, SHARE rules are taken from each '
                             'in turn (default 1)')
    parser.add_argument('--budget', type=int, default=160 * 1024)
    parser.add_argument('--max-length', type=int, default=16)
    parser.add_argument('--nwords', type=int, help='Maximum total number of rules, including manual rules')
    parser.add_argument('--output', type=Path, help='QMK dictionary header')
    parser.add_argument('--list', type=Path, help='TSV of the rules in the dictionary, in the order they were added')
    parser.add_argument('--ahk-dir', type=Path,
                        help='Folder for the ranked rules left out of the dictionary, one AutoHotkey file per ranked '
                             'file')
    args = parser.parse_args()
    if not (args.output or args.ahk_dir or args.list):
        parser.error('At least one output is required')
    if args.nwords is not None and args.nwords < 0:
        parser.error('Invalid rule count limit')
    if not 1 <= args.budget <= MAX_OFFSET or not 1 <= args.max_length <= 255:
        parser.error('Invalid budget or maximum word length')
    manual_rows = [(typo, correction) for path in args.manual for typo, correction, _ in read_rules(path)]
    sources = [(path, share, [(typo, correction) for typo, correction, _ in read_rules(path)])
               for path, share in args.ranked]
    manual_count = len({typo for typo, _ in manual_rows})
    if args.nwords is not None and args.nwords < manual_count:
        parser.error(f'Rule count limit is smaller than the manual rule count ({manual_count})')

    entries = list(interleave([([(source, rank, row) for rank, row in enumerate(rows, 1)], share)
                               for source, (_, share, rows) in enumerate(sources)]))
    origin = {}
    for source, rank, row in entries:
        origin.setdefault(row, (source, rank))

    alphabet = Alphabet(args.layout)
    manual, ranked, skipped = encode_rules(alphabet, manual_rows, [row for _, _, row in entries], args.max_length)
    if args.nwords is not None:
        ranked = ranked[:args.nwords - len(manual)]
    rules, blob = fit(manual, ranked, args.budget)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_header(args.output, blob, args.max_length)
    if args.list:
        kinds = {}
        for path in args.manual + [path for path, _ in args.ranked]:
            for typo, correction, kind in read_rules(path):
                kinds.setdefault((typo, correction), kind)
        args.list.parent.mkdir(parents=True, exist_ok=True)
        with args.list.open('w', encoding='utf-8', newline='\n') as out:
            for typo, correction in rules:
                typo, correction = alphabet.decode(typo), alphabet.decode(correction)
                out.write(f'{typo}\t{correction}\t{kinds.get((typo, correction), "manual")}\n')
    print(f'{len(rules)} rules ({len(manual)} manual, {len(rules)-len(manual)} ranked), {len(blob)} bytes, {skipped} unsupported ranked rules')
    print_ranked_tail([(alphabet.decode(t), alphabet.decode(w)) for t, w in rules[len(manual):]], origin, sources)

    if args.ahk_dir:
        args.ahk_dir.mkdir(parents=True, exist_ok=True)
        corrected = {alphabet.decode(typo) for typo, _ in rules}
        for path, _, rows in sources:
            target = args.ahk_dir / (path.stem + '.ahk')
            rest = left_out(rows, corrected)
            write_ahk(target, rest)
            print(f'  {target.name}: {len(rest)} rules left out of the dictionary')


if __name__ == '__main__':
    main()
