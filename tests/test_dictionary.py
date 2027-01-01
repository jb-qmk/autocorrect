import argparse
import ctypes as c
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from compile_dictionary import (MAX_COUNTERS, Alphabet, CompiledDictionary, ReplacementPool, compile_rules, encode_rules, fingerprint, fit,
                                interleave, plan_counters, read_rules)


SHORT_OFFSET_LIMIT = 1 << 9
SHORT_OFFSET_HIGH_BIT = 1 << 8
LONG_OFFSET_HIGH_BIT = 1 << 16


class Dictionary(c.Structure):
    _fields_ = [('trie', c.POINTER(c.c_uint8)), ('trie_size', c.c_size_t),
                ('replacements', c.POINTER(c.c_uint8)), ('replacements_size', c.c_size_t)]


class Match(c.Structure):
    _fields_ = [('backspaces', c.c_uint8), ('suffix_length', c.c_uint8), ('suffix', c.POINTER(c.c_uint8)),
                ('counter', c.c_uint8)]


def buffer(data):
    return (c.c_uint8 * len(data)).from_buffer_copy(data)


class Matcher:
    def __init__(self, library, compiled):
        self.trie = buffer(compiled.trie)
        self.replacements = buffer(compiled.replacements)
        self.dictionary = Dictionary(self.trie, len(self.trie), self.replacements, len(self.replacements))
        self.fn = library.ac_dictionary_match
        self.fn.argtypes = [c.POINTER(Dictionary), c.POINTER(c.c_uint8), c.c_size_t, c.POINTER(Match)]
        self.fn.restype = c.c_bool

    def match(self, word):
        match = Match()
        found = self.fn(c.byref(self.dictionary), buffer(word), len(word), c.byref(match))
        return match if found else None

    def __call__(self, word):
        match = self.match(word)
        if match is None:
            return None
        return word[:len(word) - match.backspaces] + c.string_at(match.suffix, match.suffix_length)


def verify(library, rules, compiled):
    expected = dict(rules)
    matcher = Matcher(library, compiled)
    for typo, correction in rules:
        assert matcher(typo) == correction, (typo, correction, matcher(typo))
    assert matcher(b'') is None
    negatives = 0
    for typo in expected:
        for candidate in (typo[1:], b'\x01' + typo, typo + b'\x01'):
            if candidate not in expected and candidate:
                assert matcher(candidate) is None, candidate
                negatives += 1
    return negatives


def verify_pool(library, rng):
    """Every kind of reference: empty, short and long, each with and without the high offset bit."""
    symbols = range(1, 53)
    shared = [(b'\x01\x02', b'\x01\x03\x04'), (b'\x01\x02\x05', b'\x01\x03\x04')]
    pool = ReplacementPool(shared, symbols)
    assert pool.data.count(b'\x02\x03\x04') == 1
    assert pool.reference(*shared[0], 0)[1:] == pool.reference(*shared[1], 0)[1:]
    assert pool.reference(*shared[0], 0)[0] != pool.reference(*shared[1], 0)[0]

    rules = {bytes((1,)) + bytes(rng.choices(symbols, k=8)): bytes(rng.choices(range(2, 53), k=12)) for _ in range(8000)}
    rules[b'\x07\x08'] = b'\x07'
    rules = list(rules.items())
    offsets = ReplacementPool(rules, symbols).offsets.values()
    assert 0 in offsets
    assert any(SHORT_OFFSET_HIGH_BIT <= offset < SHORT_OFFSET_LIMIT for offset in offsets)
    assert any(SHORT_OFFSET_LIMIT <= offset < LONG_OFFSET_HIGH_BIT for offset in offsets)
    assert any(offset >= LONG_OFFSET_HIGH_BIT for offset in offsets)
    counters = {typo: rng.randrange(256) for typo, _ in rules}
    compiled = compile_rules(rules, symbols, counters=counters)
    verify(library, rules, compiled)
    assert compiled.size == compile_rules(rules, symbols).size
    matcher = Matcher(library, compiled)
    assert all(matcher.match(typo).counter == counters[typo] for typo, _ in rules)

    for replacements in (compiled.replacements[:1], compiled.replacements[:SHORT_OFFSET_LIMIT]):
        matcher = Matcher(library, CompiledDictionary(compiled.trie, replacements, 0, 0))
        found = [matcher(typo) for typo, _ in rules]
        assert None in found and all(match in (None, correction) for match, (_, correction) in zip(found, rules))
    print('Replacement pool checks passed')


def verify_fingerprint():
    rules = [(b'\x01\x02', b'\x03'), (b'\x04', b'\x05\x06'), (b'\x07', b'\x08')]
    layout = plan_counters(['seed.tsv'], ['swap'], ['swap', 'miss'])
    counters = {b'\x01\x02': 1, b'\x04': 2, b'\x07': 3, b'\x01': 1}
    variants = [(rules, counters, layout), (rules, counters | {b'\x07': 2}, layout), (rules[:2], counters, layout),
                (rules[::-1], counters, layout), ([(b'\x01', b'\x02\x03')] + rules[1:], counters, layout),
                (rules, counters, plan_counters(['other.tsv'], ['swap'], ['swap', 'miss']))]
    fingerprints = {fingerprint(*variant) for variant in variants}
    assert len(fingerprints) == len(variants)
    assert fingerprint(list(rules), dict(counters), layout) == fingerprint(rules, counters, layout)
    print('Dictionary identifier checks passed')


def verify_counter_layout(rng):
    kinds = ['double', 'drop', 'extend', 'insert', 'miss', 'shift', 'strip', 'subst', 'swap', 'vowel']
    for seed_file_count in range(0, 4):
        for ranked_rule_count in (0, 1, 7, 100, 12723):
            files = [f'{index}.tsv' for index in range(seed_file_count)]
            seed_kinds = kinds + ['alt', 'manual'] if files else []
            ranked_kinds = [rng.choice(kinds) for _ in range(ranked_rule_count)]
            layout = plan_counters(files, seed_kinds, ranked_kinds)
            assert layout.counter_count <= MAX_COUNTERS
            groups = [layout.seed_counter(index, kind) for index in range(seed_file_count) for kind in layout.seed_kinds]
            groups += [layout.slice_counter(index, kind) for index in range(layout.slice_count) for kind in layout.ranked_kinds]
            assert sorted(groups) == list(range(1, layout.counter_count)), 'Counters must not overlap'
            used = {layout.ranked_counter(position, kind) for position, kind in enumerate(ranked_kinds)}
            assert used <= set(groups[seed_file_count * len(layout.seed_kinds):])
    print('Counter layout checks passed')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path)
    args = parser.parse_args()
    alphabet = Alphabet(ROOT / 'tools/polish.json')
    with tempfile.TemporaryDirectory() as tmp:
        so = Path(tmp) / 'dictionary.so'
        subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-pedantic', '-shared', '-fPIC',
                        str(ROOT / 'dictionary.c'), '-o', str(so)], check=True)
        library = c.CDLL(str(so))
        symbols = alphabet.symbols.values()
        examples = [('ab', 'a'), ('cab', 'car'), ('abc', 'abca'), ('ba', 'ab'), ('źć', 'ćź')]
        rules, _, _ = encode_rules(alphabet, examples, [], 16)
        verify(library, rules, compile_rules(rules, symbols))
        verify(library, [], compile_rules([], symbols))
        rng = random.Random(42)
        random_rules = {bytes(rng.choices(range(1, 53), k=rng.randrange(1, 17))):
                        bytes(rng.choices(range(1, 53), k=rng.randrange(1, 17))) for _ in range(5000)}
        random_rules = list(random_rules.items())
        negatives = verify(library, random_rules, compile_rules(random_rules, range(1, 53)))
        print(f'Synthetic: {len(random_rules)} positive and {negatives} negative checks passed')
        verify_pool(library, rng)
        verify_fingerprint()
        verify_counter_layout(rng)
        if not args.data:
            return
        raw = list(interleave([([r[:2] for r in read_rules(p)], 1) for p in sorted(args.data.glob('typos*.tsv'))]))
        seed_groups = {p.stem: [r[:2] for r in read_rules(p)] for p in sorted(args.data.glob('seed*.tsv'))}
        public_seeds = seed_groups['seed_pl'] + seed_groups['seed_en']
        all_seeds = [r for group in seed_groups.values() for r in group]
        for name, seed_rows in [('ranked', []), ('seeds', public_seeds), ('all-seeds', all_seeds)]:
            max_length = max(16, max((len(t) for t, _ in seed_rows), default=0))
            seed, ranked, skipped = encode_rules(alphabet, seed_rows, raw, max_length)
            if name == 'all-seeds':
                budgets = [160 * 1024]
            else:
                budgets = [80 * 1024, 120 * 1024, 160 * 1024]
            for budget in budgets:
                rules, compiled = fit(seed, ranked, symbols, budget)
                negatives = verify(library, rules, compiled)
                expected = dict(rules)
                coverage = {name: sum(expected.get(alphabet.encode(t)) == alphabet.encode(w) for t, w in rows)
                            for name, rows in seed_groups.items()}
                print(f'{name}: budget={budget//1024} kB; rules={len(rules)}; bytes={compiled.size}; '
                      f'seeds={len(seed)}; max_length={max_length}; skipped={skipped}; negatives={negatives}; coverage={coverage}')
                if len(rules) - len(seed) < len(ranked):
                    try:
                        compile_rules(seed + ranked[:len(rules)-len(seed)+1], symbols, budget)
                    except OverflowError:
                        pass
                    else:
                        raise AssertionError('Next rule fits budget')


if __name__ == '__main__':
    main()
