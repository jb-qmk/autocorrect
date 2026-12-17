#!/usr/bin/env python3

import argparse
import json
from pathlib import Path
from itertools import zip_longest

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


def read_seeds(path):
    for number, line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(), 1):
        parts = line.partition('#')[0].split()
        if not parts:
            continue
        if len(parts) != 2:
            raise ValueError(f'{path}:{number}: expected typo and correction')
        yield tuple(parts)


def read_ahk(path):
    for number, line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        if not line.startswith('::') or '::' not in line[2:]:
            raise ValueError(f'{path}:{number}: expected ::typo::correction')
        yield tuple(line[2:].split('::', 1))


def interleave(rows, pl_count):
    if pl_count is None:
        yield from rows
        return
    if not 0 <= pl_count <= len(rows):
        raise ValueError('Invalid Polish rule count')
    pl, en = rows[:pl_count], rows[pl_count:]
    for group, english in zip_longest((pl[i:i + 4] for i in range(0, len(pl), 4)), en):
        if group:
            yield from group
        if english is not None:
            yield english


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


def merge_host_rules(manual_rows, ranked_rows):
    manual, ranked = {}, {}

    def add(rows, target, overrides):
        for typo, correction in rows:
            if not all(word.isalpha() and word == word.lower() for word in (typo, correction)) or typo == correction:
                raise ValueError(f'Invalid host rule: {typo!r} -> {correction!r}')
            if typo in overrides:
                continue
            if typo in target and target[typo] != correction:
                raise ValueError(f'Conflicting host rule: {typo!r}')
            target.setdefault(typo, correction)

    add(manual_rows, manual, {})
    add(ranked_rows, ranked, manual)
    return list(manual.items()) + list(ranked.items())


def write_ahk(path, rules):
    with Path(path).open('w', encoding='utf-8-sig', newline='\n') as out:
        for typo, correction in rules:
            out.write(f'::{typo}::{correction}\n')


def write_espanso(path, rules):
    with Path(path).open('w', encoding='utf-8', newline='\n') as out:
        if not rules:
            out.write('matches: []\n')
            return
        out.write('matches:\n')
        for typo, correction in rules:
            out.write(f'  - trigger: {json.dumps(typo, ensure_ascii=False)}\n')
            out.write(f'    replace: {json.dumps(correction, ensure_ascii=False)}\n')
            out.write('    word: true\n    propagate_case: true\n')


def write_header(path, blob, max_length):
    with Path(path).open('w', encoding='ascii') as out:
        out.write('#pragma once\n#include <stdint.h>\n\n')
        out.write(f'#define AC_DICTIONARY_FORMAT 1\n#define AC_WORD_MAX_LENGTH {max_length}\n')
        out.write(f'static const uint8_t ac_dictionary[{len(blob)}] = {{\n')
        for i in range(0, len(blob), 16):
            out.write('    ' + ', '.join(f'0x{x:02x}' for x in blob[i:i+16]) + ',\n')
        out.write('};\n')


def print_ranked_tail(rules, positions, pl_count):
    tails = {}
    for row in rules:
        index = positions[row]
        if pl_count is None:
            lang, rank = 'Ranked', index + 1
        elif index < pl_count:
            lang, rank = 'PL', index + 1
        else:
            lang, rank = 'EN', index - pl_count + 1
        if lang not in tails or rank > tails[lang][0]:
            tails[lang] = (rank, row)
    for lang in ('Ranked',) if pl_count is None else ('PL', 'EN'):
        if lang in tails:
            rank, (typo, correction) = tails[lang]
            print(f'  {lang} ranked #{rank}: {typo} -> {correction}')
        else:
            print(f'  {lang}: no ranked rules selected')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--layout', required=True)
    parser.add_argument('--manual', action='append', default=[])
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--ranked')
    source.add_argument('--ranked-ahk')
    parser.add_argument('--pl-count', type=int)
    parser.add_argument('--budget', type=int, default=160 * 1024)
    parser.add_argument('--max-length', type=int, default=16)
    parser.add_argument('--nwords', type=int, help='Maximum total number of rules, including manual rules')
    parser.add_argument('--output')
    parser.add_argument('--binary')
    parser.add_argument('--ahk-output', type=Path)
    parser.add_argument('--espanso-output', type=Path)
    parser.add_argument('--host-scope', choices=('all', 'selected'), default='all')
    args = parser.parse_args()
    if not (args.output or args.binary or args.ahk_output or args.espanso_output):
        parser.error('At least one output is required')
    if args.nwords is not None and args.nwords < 0:
        parser.error('Invalid rule count limit')
    if not 1 <= args.budget <= MAX_OFFSET or not 1 <= args.max_length <= 255:
        parser.error('Invalid budget or maximum word length')
    manual_rows = [r for p in args.manual for r in read_seeds(p)]
    ranked_rows = list(read_seeds(args.ranked)) if args.ranked else (
        list(read_ahk(args.ranked_ahk)) if args.ranked_ahk else []
    )
    ranked_entries = list(interleave(list(enumerate(ranked_rows)), args.pl_count))
    ranked_rows = [row for _, row in ranked_entries]
    ranked_positions = {}
    for index, row in ranked_entries:
        ranked_positions.setdefault(row, index)
    qmk_ranked = None
    manual_count = len({t for t, _ in manual_rows})
    if args.nwords is not None and args.nwords < manual_count:
        parser.error(f'Rule count limit is smaller than the manual rule count ({manual_count})')
    if args.output or args.binary or args.host_scope == 'selected':
        alphabet = Alphabet(args.layout)
        manual, ranked, skipped = encode_rules(alphabet, manual_rows, ranked_rows, args.max_length)
        if args.nwords is not None:
            ranked = ranked[:args.nwords - len(manual)]
        rules, blob = fit(manual, ranked, args.budget)
        if args.output:
            write_header(args.output, blob, args.max_length)
        if args.binary:
            Path(args.binary).write_bytes(blob)
        print(f'{len(rules)} rules ({len(manual)} manual, {len(rules)-len(manual)} ranked), {len(blob)} bytes, {skipped} unsupported ranked rules')
        qmk_ranked = [(alphabet.decode(t), alphabet.decode(w)) for t, w in rules[len(manual):]]
        print_ranked_tail(qmk_ranked, ranked_positions, args.pl_count)
    if args.ahk_output or args.espanso_output:
        if args.host_scope == 'selected':
            host_rules = [(alphabet.decode(t), alphabet.decode(w)) for t, w in rules]
        else:
            host_rules = merge_host_rules(manual_rows, ranked_rows)
            if args.nwords is not None:
                host_rules = host_rules[:args.nwords]
        if args.ahk_output:
            write_ahk(args.ahk_output, host_rules)
        if args.espanso_output:
            write_espanso(args.espanso_output, host_rules)
        print(f'{len(host_rules)} host rules ({args.host_scope})')
        host_ranked = host_rules[manual_count:]
        if host_ranked != qmk_ranked:
            print_ranked_tail(host_ranked, ranked_positions, args.pl_count)


if __name__ == '__main__':
    main()
