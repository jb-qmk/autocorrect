# International Autocorrect

A QMK Community Module for whole-word autocorrection using a compiled dictionary of ordinary and AltGr letter keys. The dictionary is generated offline and stored in Flash. The module targets 32-bit QMK platforms with byte-addressable Flash.

The runtime and dictionary matcher do not depend on a particular language. The supplied Polish (Programmers) alphabet is an example of a layout in which international letters are produced with AltGr and A–Z. The host layout must agree with the alphabet used to compile the dictionary.

## Installation

Place the module in `modules/jbanaszczyk/autocorrect` and add `jbanaszczyk/autocorrect` to the `modules` array in `keymap.json`. Do not enable the built-in QMK Autocorrect feature at the same time.

Generate `autocorrect_dictionary.h` in an include directory belonging to the userspace. If the file is stored elsewhere, set its include name in the userspace configuration, for example:

```c
#define AC_DICTIONARY_HEADER "private/autocorrect/autocorrect_dictionary.h"
```

A missing dictionary disables the module without preventing a public userspace build. No personal data or generated dictionary is distributed with this repository.

## Behaviour

The module collects a word as it is typed, recording the effective Shift state and the AltGr variant of each letter. Backspace and Delete edit the buffer; Left and Right move its cursor. A correction is considered only when a separator is pressed at the end of the tracked word. The maximum word length comes from the generated header, not a second configuration constant.

On a match, the runtime sends the required Backspace taps and the replacement suffix, then lets the original separator continue through the QMK pipeline. Lowercase, initial uppercase and all-uppercase words are supported; mixed-case words are left unchanged. Modifier state is restored after the correction. One Shot Shift intended for the separator is preserved.

Space, Enter, unshifted Tab, and ordinary punctuation terminate a word. Digits and underscores invalidate the token instead of splitting identifiers. Shifted digit keys are treated as punctuation. Shortcuts involving Ctrl, left Alt or GUI invalidate the tracked word. RightAlt is interpreted as AltGr for letter keys only.

Caps Word and host Caps Lock suspend autocorrection. If editing moves outside the tracked word, the word is too long, or a separator is inserted in its middle, no correction is attempted. A subsequent separator establishes a new boundary.

The module sees QMK events rather than the host's document. External mouse navigation, host-side auto-repeat and text inserted outside the observed event pipeline are not modelled. Integrations that emit their own key sequences should either report the emitted letters or invalidate the tracked word.

## Controls and API

`ACX_ON`, `ACX_OFF`, and `ACX_TOG` enable, disable and toggle the module. With a dictionary present, it starts enabled. The setting is runtime-only; no EEPROM allocation is required.

```c
void ac_reset(void);
void ac_on(void);
void ac_off(void);
void ac_toggle(void);
bool ac_is_enabled(void);
void ac_observe_letter(uint16_t keycode, bool shifted);
bool ac_is_transparent_keycode(uint16_t keycode);
```

Call `ac_reset()` when another mechanism changes the document without providing its input events. It invalidates the current word until the next separator. `ac_observe_letter()` records a letter emitted by a custom handler, such as a combo action. It accepts the ordinary or AltGr-encoded keycode and its effective uppercase state. It does not emit any HID reports.

Override the weak `ac_is_transparent_keycode()` for custom keycodes that change layers without changing text. Standard modifier and layer-switch events are already transparent.

When used alongside other modules, place it after modules that change the effective modifiers (such as Dropshift), and before modules that intercept separators (such as Chat Mode). Do not place it after a module that consumes ordinary input unless that module supplies the appropriate observation or reset hooks. The module does not record or export typed text.

## Dictionary compiler

The compiler is Python 3 standard library only. It accepts UTF-8 whitespace-separated `typo correction` pairs and the existing plain AutoHotkey hotstring export as a transitional input format. Manual entries override ranked entries.

```bash
python tools/compile_dictionary.py \
    --layout tools/pl_programmers.json \
    --manual seed_pl.txt \
    --manual seed_en.txt \
    --ranked-ahk typos.ahk \
    --pl-count 32000 \
    --budget 163840 \
    --max-length 20 \
    --nwords 300 \
    --output autocorrect_dictionary.h
```

`--pl-count` is the index separating the Polish and English sections of this particular input, not a rule limit. The compiler interleaves four Polish rules with one English rule. `--nwords` limits the total number of rules, including manual rules. `--budget` limits the serialized dictionary size in bytes. Use `--ranked` for a plain ranked UTF-8 list instead of the AutoHotkey import.

Optional outputs are `--binary`, `--ahk-output`, and `--espanso-output`. Host exports use the complete merged list subject to `--nwords`, or the QMK subset when `--host-scope selected` is supplied. The compiler reports the last selected ranked entry for each language.

Keep source dictionaries and generated private dictionaries outside the public module repository.

## Dictionary format

The compiler maps lower-case ASCII `a`–`z` to 1–26, and layout-specific AltGr letters to 27–52 in the order of the underlying A–Z keycodes. The layout JSON maps each additional character to its underlying ASCII key. The matcher takes these symbol bytes in normal writing order, without a terminator. It matches only the entire supplied word.

`ac_dictionary_match()` takes the dictionary address and size, word address and length, and an output `ac_match_t`. A match provides a backspace count and a borrowed pointer to the replacement suffix with its length. The unchanged common prefix is retained.

Version 1 uses a reverse radix trie. Root offset is zero. Each node begins with one header byte: bit 7 indicates a terminal payload, bit 6 a compressed unary path, and bits 0–5 the number of path symbols or branch entries. A terminal payload contains a byte for backspace count, a byte for suffix length and the suffix symbols. A terminal may also have children.

A unary path consists of the specified number of symbol bytes followed directly by its child. Otherwise, each branch entry occupies three little-endian bytes: the six low bits encode the symbol and the upper 18 bits encode the child's absolute byte offset. The maximum dictionary size is 262144 bytes. AVR Flash access is not implemented.

## Tests

```bash
python tests/test_dictionary.py
python tests/test_runtime.py
python tests/test_runtime.py --data /path/to/dictionary_inputs
```

The dictionary tests compile the C matcher on a PC. The runtime tests compile the actual runtime against a QMK API mock and simulate the resulting host text, including word editing and modifier handling. The optional data directory contains the AutoHotkey export and seed files used to reproduce the dictionary experiment. These tests are not a substitute for testing the target firmware and host HID reports.

## License

[Boost Software License 1.0](LICENSE).
