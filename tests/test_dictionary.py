import argparse
import ctypes as c
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from compile_dictionary import Alphabet, compile_rules, encode_rules, fit, interleave, read_rules


class Match(c.Structure):
    _fields_ = [('backspaces', c.c_uint8), ('suffix_length', c.c_uint8), ('suffix', c.POINTER(c.c_uint8))]


def buffer(data):
    return (c.c_uint8 * len(data)).from_buffer_copy(data)


class Matcher:
    def __init__(self, library, blob):
        self.data = buffer(blob)
        self.fn = library.ac_dictionary_match
        self.fn.argtypes = [c.POINTER(c.c_uint8), c.c_size_t, c.POINTER(c.c_uint8), c.c_size_t, c.POINTER(Match)]
        self.fn.restype = c.c_bool

    def __call__(self, word):
        match = Match()
        if not self.fn(self.data, len(self.data), buffer(word), len(word), c.byref(match)):
            return None
        return word[:len(word) - match.backspaces] + c.string_at(match.suffix, match.suffix_length)


def verify(library, rules, blob):
    expected = dict(rules)
    matcher = Matcher(library, blob)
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
        examples = [('ab', 'a'), ('cab', 'car'), ('abc', 'abca'), ('ba', 'ab'), ('źć', 'ćź')]
        rules, _, _ = encode_rules(alphabet, examples, [], 16)
        verify(library, rules, compile_rules(rules))
        verify(library, [], compile_rules([]))
        rng = random.Random(42)
        random_rules = {bytes(rng.choices(range(1, 53), k=rng.randrange(1, 17))):
                        bytes(rng.choices(range(1, 53), k=rng.randrange(1, 17))) for _ in range(5000)}
        random_rules = list(random_rules.items())
        negatives = verify(library, random_rules, compile_rules(random_rules))
        print(f'Synthetic: {len(random_rules)} positive and {negatives} negative checks passed')
        if not args.data:
            return
        raw = list(interleave([([r[:2] for r in read_rules(p)], 1) for p in sorted(args.data.glob('typos*.tsv'))]))
        seed_groups = {p.stem: [r[:2] for r in read_rules(p)] for p in sorted(args.data.glob('seed*.tsv'))}
        public_seeds = seed_groups['seed_pl'] + seed_groups['seed_en']
        all_seeds = [r for group in seed_groups.values() for r in group]
        for name, manual_rows in [('ranked', []), ('manual', public_seeds), ('all-seeds', all_seeds)]:
            max_length = max(16, max((len(t) for t, _ in manual_rows), default=0))
            manual, ranked, skipped = encode_rules(alphabet, manual_rows, raw, max_length)
            if name == 'all-seeds':
                budgets = [160 * 1024]
            else:
                budgets = [80 * 1024, 120 * 1024, 160 * 1024]
            for budget in budgets:
                rules, blob = fit(manual, ranked, budget)
                negatives = verify(library, rules, blob)
                expected = dict(rules)
                coverage = {name: sum(expected.get(alphabet.encode(t)) == alphabet.encode(w) for t, w in rows)
                            for name, rows in seed_groups.items()}
                print(f'{name}: budget={budget//1024} KiB; rules={len(rules)}; bytes={len(blob)}; '
                      f'manual={len(manual)}; max_length={max_length}; skipped={skipped}; negatives={negatives}; coverage={coverage}')
                if len(rules) - len(manual) < len(ranked):
                    try:
                        compile_rules(manual + ranked[:len(rules)-len(manual)+1], budget)
                    except OverflowError:
                        pass
                    else:
                        raise AssertionError('Next rule fits budget')


if __name__ == '__main__':
    main()
