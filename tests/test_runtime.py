import argparse
import ctypes as c
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from compile_dictionary import Alphabet, compile_rules, describe, encode_rules, interleave, read_rules, write_headers

A = 4
SPACE, ENTER, TAB = 44, 40, 43
BACKSPACE, DELETE, LEFT, RIGHT = 42, 76, 80, 79
COMMA, DOT, MINUS, SEMICOLON, DIGIT_1, DIGIT_9 = 54, 55, 45, 51, 30, 38
SHIFT = 2
CTRL = 1
SHIFT_KEY = 225
SHIFTED = 0x0200
RA_LAYER = 0x7e40
ACX_OFF = 0x7d01
AUTOREPEAT_SUSPECTED_AFTER_MS = 200
EXAMPLES = [('jset', 'jest'), ('sie', 'się'), ('sąm', 'sam'), ('zą', 'ąż'), ('szet', 'szed')]


def keycode(symbol):
    return A + (symbol - 1) % 26 | (0x1400 if symbol > 26 else 0)


class Host:
    def __init__(self, path):
        self.lib = c.CDLL(str(path))
        self.lib.mock_text.restype = c.POINTER(c.c_uint8)
        self.lib.mock_length.restype = c.c_size_t
        self.lib.mock_correction_taps.restype = c.c_size_t
        self.lib.mock_cursor.restype = c.c_size_t
        for getter in ('id', 'size'):
            getattr(self.lib, f'ac_get_dictionary_{getter}').restype = c.c_ulong
        self.lib.ac_get_rule_count.restype = c.c_ulong
        self.lib.ac_get_seed_rule_count.restype = c.c_ulong
        self.lib.ac_get_dictionary_description.restype = c.c_char_p
        self.lib.mock_eeprom.restype = c.c_uint8
        self.lib.mock_set_eeprom.argtypes = [c.c_uint8]
        self.lib.mock_advance.argtypes = [c.c_uint32]
        self.lib.mock_key.argtypes = [c.c_uint16]
        self.lib.mock_press.argtypes = [c.c_uint16]
        self.lib.mock_release.argtypes = [c.c_uint16]
        self.lib.get_mods.restype = c.c_uint8
        self.lib.get_oneshot_mods.restype = c.c_uint8
        self.lib.ac_is_enabled.restype = c.c_bool
        self.lib.mock_caps_word.argtypes = [c.c_bool]
        self.lib.mock_caps.argtypes = [c.c_bool]

    def expect_metadata(self, metadata):
        found = (self.lib.ac_get_dictionary_id(), self.lib.ac_get_rule_count(), self.lib.ac_get_seed_rule_count(),
                 self.lib.ac_get_dictionary_size(), self.lib.ac_get_dictionary_description().decode('ascii'))
        assert found == metadata, (found, metadata)

    def reset(self):
        self.lib.mock_reset()

    def key(self, code):
        self.lib.mock_key(code)

    def press(self, code):
        self.lib.mock_press(code)

    def release(self, code):
        self.lib.mock_release(code)

    def advance(self, ms):
        self.lib.mock_advance(ms)

    def hold(self, code, ms):
        self.press(code)
        self.advance(ms)
        self.release(code)

    def taps(self):
        return self.lib.mock_correction_taps()

    def type(self, symbols, uppercase=(), held=None, ms=0):
        for i, symbol in enumerate(symbols):
            self.lib.set_mods(SHIFT if i in uppercase else 0)
            self.hold(keycode(symbol), ms if i == held else 0)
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


def upper(symbols, positions):
    return bytes(x | (0x80 if i in positions else 0) for i, x in enumerate(symbols))


def exercise_undo(host, alphabet):
    e = alphabet.encode
    count = 0
    undoable = [SPACE, SHIFTED | SPACE, COMMA, DOT, MINUS, SHIFTED | SEMICOLON, SHIFTED | DIGIT_1, SHIFTED | DIGIT_9]
    not_undoable = [ENTER, SHIFTED | ENTER, TAB]
    for typo, _ in EXAMPLES:
        for uppercase in ((), (0,), range(len(typo))):
            for separator in undoable + not_undoable:
                host.reset()
                host.key(ACX_OFF)
                host.type(e(typo), uppercase)
                host.key(separator)
                as_typed = host.text()
                host.reset()
                host.type(e(typo), uppercase)
                host.key(separator)
                corrected = host.text()
                assert corrected != as_typed
                host.key(BACKSPACE)
                if separator in undoable:
                    host.expect(as_typed)
                    host.key(BACKSPACE)
                    host.expect(as_typed[:-1])
                else:
                    host.expect(corrected[:-1])
                count += 1

    host.reset()
    host.type(e('jset'))
    host.key(SPACE)
    host.key(SHIFT_KEY)
    host.key(RA_LAYER)
    host.key(BACKSPACE)
    host.expect(e('jset') + b'\x60')
    host.key(SPACE)
    host.expect(e('jset') + b'\x60\x60')
    count += 1

    host.reset()
    host.type(e('jset'))
    host.key(SPACE)
    host.type(e('a'))
    host.key(BACKSPACE)
    host.key(BACKSPACE)
    host.expect(e('jest'))
    count += 1
    return count


def exercise_rollover(host, alphabet):
    e = alphabet.encode
    count = 0
    a_ogonek = keycode(e('ą')[0])

    host.reset()
    host.type(e('s'))
    host.press(a_ogonek)
    host.type(e('m'))
    host.release(a_ogonek)
    host.key(SPACE)
    host.expect(e('sam') + b'\x60')
    count += 1

    host.reset()
    host.type(e('z'))
    host.press(a_ogonek)
    host.key(SPACE)
    host.release(a_ogonek)
    host.expect(e('ąż') + b'\x60')
    count += 1

    host.reset()
    shifted_j = SHIFTED | keycode(e('j')[0])
    host.press(shifted_j)
    host.type(e('s'))
    host.release(shifted_j)
    host.type(e('et'))
    host.key(SPACE)
    host.expect(upper(e('jest'), (0,)) + b'\x60')
    count += 1

    host.reset()
    host.type(e('jse'))
    host.press(keycode(e('t')[0]))
    host.advance(100)
    host.press(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1
    return count


def exercise_autorepeat(host, alphabet):
    e = alphabet.encode
    count = 0

    host.reset()
    host.type(e('jset'), held=1, ms=190)
    host.hold(SPACE, 190)
    host.expect(e('jest') + b'\x60')
    count += 1

    host.reset()
    host.type(e('jset'), held=0, ms=320)
    host.key(SPACE)
    assert host.taps() == 0 and len(host.text()) > 5 and host.text().endswith(e('set') + b'\x60'), host.text()
    host.type(e('jset'))
    host.key(SPACE)
    assert host.text().endswith(e('jest') + b'\x60'), host.text()
    count += 1

    host.reset()
    host.type(e('jset'), held=2, ms=230)
    host.key(SPACE)
    host.expect(e('jset') + b'\x60')
    count += 1

    host.reset()
    host.type(e('szet'))
    host.key(SPACE)
    host.type(e('jsetx'))
    host.hold(BACKSPACE, 320)
    taps = host.taps()
    host.type(e('set'))
    host.key(SPACE)
    assert host.taps() == taps, host.text()
    count += 1

    host.reset()
    host.type(e('zzz'), held=2, ms=320)
    host.key(BACKSPACE)
    host.key(BACKSPACE)
    host.type(e('zą'))
    host.key(SPACE)
    assert host.text().endswith(e('ąż') + b'\x60'), host.text()
    count += 1

    host.reset()
    host.type(e('jset'))
    host.hold(SPACE, 320)
    spaces = len(host.text()) - 4
    assert spaces > 1
    host.key(BACKSPACE)
    host.expect(e('jest') + b'\x60' * (spaces - 1))
    host.type(e('szet'))
    host.key(SPACE)
    assert host.text().endswith(e('szed') + b'\x60'), host.text()
    count += 1

    host.reset()
    host.type(e('jset'))
    host.hold(SPACE, 230)
    host.key(BACKSPACE)
    host.expect(e('jest'))
    count += 1

    host.reset()
    host.type(e('jset'))
    host.hold(SPACE, 150)
    host.key(BACKSPACE)
    host.expect(e('jset') + b'\x60')
    count += 1

    host.reset()
    host.type(e('jse'))
    host.press(keycode(e('t')[0]))
    host.advance(320)
    host.press(SPACE)
    assert host.taps() == 0, host.text()
    count += 1

    host.reset()
    host.press(SHIFT_KEY)
    host.type(e('jset'), range(4))
    host.advance(500)
    host.release(SHIFT_KEY)
    host.key(SPACE)
    host.expect(upper(e('jest'), range(4)) + b'\x60')
    count += 1

    host.reset()
    host.type(e('s'))
    host.press(RA_LAYER)
    host.advance(400)
    host.type(e('ąm'))
    host.release(RA_LAYER)
    host.key(SPACE)
    host.expect(e('sam') + b'\x60')
    count += 1

    host.reset()
    host.type(e('js'))
    host.advance(5000)
    host.type(e('et'))
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1
    return count


def exercise_state(host, alphabet):
    e = alphabet.encode
    count = 0

    host.reset()
    host.lib.mock_caps(True)
    host.type(e('jset'))
    host.key(SPACE)
    assert host.taps() == 0
    host.lib.mock_caps(False)
    host.type(e('jset'))
    host.key(SPACE)
    assert host.taps() > 0
    count += 1

    host.reset()
    host.lib.suspend_wakeup_init_autocorrect()
    host.type(e('jset'))
    host.key(SPACE)
    host.expect(e('jest') + b'\x60')
    count += 1

    host.reset()
    host.type(e('js'))
    host.lib.suspend_wakeup_init_autocorrect()
    host.type(e('et'))
    host.key(SPACE)
    host.expect(e('jset') + b'\x60')
    count += 1

    for edit in (BACKSPACE, DELETE, LEFT, RIGHT):
        host.reset()
        host.type(e('a' * 21))
        host.key(edit)
        host.type(e('jset'))
        host.key(SPACE)
        assert host.taps() == 0, host.text()
        count += 1

    host.reset()
    host.key(ACX_OFF)
    assert host.lib.mock_eeprom() == 0 and not host.lib.ac_is_enabled()
    host.lib.ac_on()
    assert host.lib.mock_eeprom() == 1
    host.lib.mock_set_eeprom(0)
    host.lib.keyboard_post_init_autocorrect()
    assert not host.lib.ac_is_enabled()
    host.lib.eeconfig_init_autocorrect_datablock()
    assert host.lib.ac_is_enabled() and host.lib.mock_eeprom() == 1
    count += 1
    return count


def is_letter(value):
    return 1 <= (value & 0x7f) <= 52


def fuzz(host, alphabet, max_hold, sequences=3000):
    """Random typing with holds and rollover: every correction must replace a typo that is really on the host.

    Once a key has been held longer than the module assumes the host repeats it, tracking starts again from the next letter, so until
    the next separator a correction may replace only the end of a longer word."""
    e = alphabet.encode
    typos = {bytes(e(typo)) for typo, _ in EXAMPLES}
    words = [typo for typo, _ in EXAMPLES] + ['jest', 'xjset', 'set', 'et']
    separators = [SPACE, SPACE, SPACE, ENTER, COMMA, DOT, SHIFTED | DIGIT_1]
    rng = random.Random(3)
    corrections = 0
    for _ in range(sequences):
        host.reset()
        pending = None
        pending_ms = 0
        repeated = False

        def press(code):
            nonlocal corrections, pending, pending_ms, repeated
            before, cursor, taps = host.text(), host.lib.mock_cursor(), host.taps()
            host.press(code)
            if host.taps() > taps:
                corrections += 1
                start = cursor
                while start and is_letter(before[start - 1]):
                    start -= 1
                word = bytes(x & 0x7f for x in before[start:cursor])
                assert not (cursor < len(before) and is_letter(before[cursor])), (before, cursor)
                assert any(word.endswith(typo) for typo in typos) if repeated else word in typos, (before, cursor)
            if code in separators:
                repeated = False
            held = 0
            if pending is not None:
                overlap = min(rng.choice([10, 60, 300]), max_hold - pending_ms)
                host.advance(overlap)
                held += overlap
                repeated |= pending_ms + overlap > AUTOREPEAT_SUSPECTED_AFTER_MS
                host.release(pending)
                pending = None
            ms = rng.choice([20, 60, 120, 180, 220, 300, 450]) if rng.random() < 0.25 else rng.choice([30, 60, 90])
            ms = max(0, min(ms, max_hold - held))
            host.advance(ms)
            held += ms
            if rng.random() < 0.25 and held < max_hold:
                pending, pending_ms = code, held
            else:
                repeated |= held > AUTOREPEAT_SUSPECTED_AFTER_MS
                host.release(code)
                host.advance(rng.choice([0, 20, 80]))

        for _ in range(rng.randint(2, 8)):
            for symbol in e(rng.choice(words)):
                press(keycode(symbol))
                if rng.random() < 0.1:
                    press(BACKSPACE)
                    press(keycode(symbol))
            press(rng.choice(separators))
    return corrections


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path)
    args = parser.parse_args()
    alphabet = Alphabet(ROOT / 'tools/polish.json')
    rules, _, _ = encode_rules(alphabet, EXAMPLES, [], 20)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / 'private').mkdir()
        header = tmp / 'private/autocorrect_dictionary.h'
        compiled = compile_rules(rules, alphabet.symbols.values())
        metadata = describe(rules, 2, compiled, r'PL/EN "3:1" \n', 0xfedcba98)
        write_headers(header, compiled, metadata, 20)
        host = build(tmp, 'runtime')
        host.expect_metadata(metadata)
        print(f'{exercise(host, alphabet)} correction checks passed')
        print(f'{exercise_undo(host, alphabet)} undo checks passed')
        print(f'{exercise_rollover(host, alphabet)} rollover checks passed')
        print(f'{exercise_autorepeat(host, alphabet)} autorepeat checks passed')
        print(f'{exercise_state(host, alphabet)} state checks passed')
        for max_hold in (150, 450):
            print(f'Random typing, keys held up to {max_hold} ms: {fuzz(host, alphabet, max_hold)} corrections, all of real typos')
        for option in ('NO_ACTION_ONESHOT', 'NO_ACTION_TAPPING'):
            variant = build(tmp, option.lower(), (f'-D{option}',))
            variant.reset()
            variant.type(alphabet.encode('jset'))
            variant.key(SPACE)
            variant.expect(alphabet.encode('jest') + b'\x60')
        print('NO_ACTION_ONESHOT and NO_ACTION_TAPPING builds passed')
        if args.data:
            seed = [r[:2] for p in sorted(args.data.glob('seed*.tsv')) for r in read_rules(p)]
            ranked = list(interleave([([r[:2] for r in read_rules(p)], 1) for p in sorted(args.data.glob('typos*.tsv'))]))
            seed, ranked, _ = encode_rules(alphabet, seed, ranked, 20)
            rules = seed + ranked[:300]
            compiled = compile_rules(rules, alphabet.symbols.values())
            write_headers(header, compiled, describe(rules, len(seed), compiled), 20)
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
            print(f'{len(rules)} actual rules, {compiled.size} bytes; lowercase and title-case replay passed')


if __name__ == '__main__':
    main()
