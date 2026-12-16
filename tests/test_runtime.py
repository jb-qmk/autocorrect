import argparse
import ctypes as c
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from compile_dictionary import Alphabet, compile_rules, encode_rules, interleave, read_ahk, read_seeds, write_header

A = 4
SPACE, ENTER, TAB = 44, 40, 43
BACKSPACE, DELETE, LEFT, RIGHT = 42, 76, 80, 79
SHIFT = 2
CTRL = 1
RA_LAYER = 0x7e40


def keycode(symbol):
    return A + (symbol - 1) % 26 | (0x1400 if symbol > 26 else 0)


class Host:
    def __init__(self, path):
        self.lib = c.CDLL(str(path))
        self.lib.mock_text.restype = c.POINTER(c.c_uint8)
        self.lib.mock_length.restype = c.c_size_t
        self.lib.mock_correction_taps.restype = c.c_size_t
        self.lib.mock_key.argtypes = [c.c_uint16]
        self.lib.mock_combo_letter.argtypes = [c.c_uint16, c.c_bool]
        self.lib.get_mods.restype = c.c_uint8
        self.lib.get_oneshot_mods.restype = c.c_uint8
        self.lib.ac_is_enabled.restype = c.c_bool
        self.lib.mock_caps_word.argtypes = [c.c_bool]
        self.lib.mock_caps.argtypes = [c.c_bool]

    def reset(self):
        self.lib.mock_reset()

    def key(self, code):
        self.lib.mock_key(code)

    def type(self, symbols, uppercase=()):
        for i, symbol in enumerate(symbols):
            self.lib.set_mods(SHIFT if i in uppercase else 0)
            self.key(keycode(symbol))
        self.lib.set_mods(0)

    def text(self):
        return c.string_at(self.lib.mock_text(), self.lib.mock_length())

    def expect(self, expected):
        assert self.text() == expected, (self.text(), expected)


def build(tmp, name, extra=()):
    so = tmp / f'{name}.so'
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                    *extra, '-I', str(ROOT / 'tests/mock'), '-I', str(ROOT), '-I', str(tmp),
                    str(ROOT / 'autocorrect.c'), str(ROOT / 'dictionary.c'),
                    str(ROOT / 'tests/mock/host.c'), '-o', str(so)], check=True)
    return Host(so)


def exercise(host, alphabet):
    e = alphabet.encode
    count = 0

    def check(inp, out, uppercase=(), output_uppercase=(), end=SPACE):
        nonlocal count
        host.reset()
        host.type(e(inp), uppercase)
        assert host.lib.mock_correction_taps() == 0
        host.key(end)
        host.expect(bytes(x | (0x80 if i in output_uppercase else 0) for i, x in enumerate(e(out))) + b'\x60')
        count += 1

    check('jset', 'jest')
    check('jset', 'jest', (0,), (0,), ENTER)
    check('jset', 'jest', range(4), range(4), TAB)
    check('jset', 'jset', (1,), (1,))
    check('sie', 'się')
    check('sąm', 'sam')
    check('zą', 'ąż', (0,), (0,))
    check('zą', 'ąż', range(2), range(2))
    check('xjset', 'xjset')
    check('jseta', 'jseta')
    check('a' * 21 + 'jset', 'a' * 21 + 'jset')

    host.reset()
    host.type(e('jsext'))
    host.key(LEFT)
    host.key(BACKSPACE)
    host.key(RIGHT)
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1

    host.reset()
    host.type(e('jsetx'))
    host.key(LEFT)
    host.key(DELETE)
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1

    host.reset()
    host.type(e('jst'))
    host.key(LEFT)
    host.type(e('e'))
    host.key(RIGHT)
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1

    host.reset()
    host.type(e('jset'))
    host.key(LEFT)
    host.key(SPACE)
    host.expect(e('jse') + b'\x60' + e('t'))
    count += 1

    host.reset()
    host.type(e('jset'))
    host.lib.set_mods(SHIFT)
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    assert host.lib.get_mods() == SHIFT
    count += 1

    host.reset()
    host.type(e('jset'))
    host.lib.set_mods(CTRL)
    host.key(SPACE)
    host.expect(e('jset'))
    assert host.lib.mock_correction_taps() == 0
    count += 1

    host.reset()
    host.type(e('jset'))
    host.key(0x7d01)
    host.key(SPACE)
    host.expect(e('jset') + b'\x60')
    assert not host.lib.ac_is_enabled()
    count += 1

    host.reset()
    host.type(e('s'))
    host.key(RA_LAYER)
    host.type(e('ąm'))
    host.key(SPACE)
    host.expect(e('sam') + b'\x60')
    count += 1

    host.reset()
    host.lib.mock_combo_letter(keycode(e('s')[0]), False)
    host.lib.mock_combo_letter(keycode(e('z')[0]), False)
    host.type(e('et'))
    host.key(SPACE)
    host.expect(e('szed') + b'\x60')
    count += 1

    host.reset()
    host.lib.mock_caps_word(True)
    host.type(e('jset'))
    host.key(SPACE)
    host.expect(bytes(x | 0x80 for x in e('jset')) + b'\x60')
    assert host.lib.mock_correction_taps() == 0
    count += 1

    host.reset()
    host.type(e('jset'))
    host.lib.set_oneshot_mods(SHIFT)
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    assert host.lib.get_oneshot_mods() == 0
    count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path)
    args = parser.parse_args()
    alphabet = Alphabet(ROOT / 'tools/pl_programmers.json')
    examples = [('jset', 'jest'), ('sie', 'się'), ('sąm', 'sam'), ('zą', 'ąż'), ('szet', 'szed')]
    rules, _, _ = encode_rules(alphabet, examples, [], 20)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        write_header(tmp / 'autocorrect_dictionary.h', compile_rules(rules), 20)
        host = build(tmp, 'runtime')
        print(f'{exercise(host, alphabet)} runtime checks passed')
        no_oneshot = build(tmp, 'no_oneshot', ('-DNO_ACTION_ONESHOT',))
        no_oneshot.reset()
        no_oneshot.type(alphabet.encode('jset'))
        no_oneshot.key(SPACE)
        no_oneshot.expect(alphabet.encode('jest') + b'\x60')
        missing = build(tmp, 'missing', ('-DAC_DICTIONARY_HEADER="missing_dictionary.h"',))
        missing.reset()
        missing.type(alphabet.encode('jset'))
        missing.key(SPACE)
        missing.expect(alphabet.encode('jset') + b'\x60')
        assert not missing.lib.ac_is_enabled()
        print('NO_ACTION_ONESHOT and missing dictionary builds passed')
        if args.data:
            manual = [r for p in sorted(args.data.glob('seed*.txt')) for r in read_seeds(p)]
            ranked = list(interleave(list(read_ahk(args.data / 'typos.ahk')), 32000))
            manual, ranked, _ = encode_rules(alphabet, manual, ranked, 20)
            rules = manual + ranked[:300-len(manual)]
            blob = compile_rules(rules)
            write_header(tmp / 'autocorrect_dictionary.h', blob, 20)
            host = build(tmp, 'real_data')
            for typo, correction in rules:
                host.reset()
                host.type(typo)
                host.key(SPACE)
                host.expect(correction + b'\x60')
                host.reset()
                host.type(typo, (0,))
                host.key(ENTER)
                host.expect(bytes([correction[0] | 0x80]) + correction[1:] + b'\x60')
            print(f'{len(rules)} actual rules, {len(blob)} bytes; lowercase and title-case replay passed')


if __name__ == '__main__':
    main()
