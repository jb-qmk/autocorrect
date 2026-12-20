# International Autocorrect

A QMK Community Module for whole-word autocorrection in multiple languages, including letters such as **ąćęłńóśżź,
áéíóúñ, äöü** when they are entered with AltGr. Both the typo and its correction can contain international letters.

The keyboard corrects text itself, using a dictionary compiled into the firmware. No host-side application is required.

- **International alphabets:** configure the additional letters used by your language.
- **Multilingual dictionaries:** combine corrections for languages that share a compatible character mapping.
- **Large dictionaries:** a binary dictionary format supporting up to 256 KiB, subject to available firmware Flash.
- Backspace: **undo of the most recent correction**, preserving the original spelling, capitalization and separator.
- Whole-word matching, case preservation, cursor-aware word editing and persistent on/off control.

For example, with the supplied Polish and English samples:

| Typed     | Corrected |
|-----------|-----------|
| `jset`    | `jest`    |
| `sie`     | `się`     |
| `ąż`      | `aż`      |
| `będize`  | `będzie`  |
| `włąśnie` | `właśnie` |
| `łątwo`   | `łatwo`   |
| `równiez` | `również` |
| `thta`    | `that`    |
| `Bracnh`  | `Branch`  |

Corrections are applied when you finish the word, for example by pressing Space or Enter.

Unlike [QMK's built-in Autocorrect](https://docs.qmk.fm/features/autocorrect), whose dictionary uses basic letter
keycodes and 16-bit trie offsets, this module distinguishes ordinary letters from their AltGr variants and uses 18-bit
offsets. Its dictionary format addresses up to 256 KiB rather than 64 KiB.

## International and multilingual support

Polish and English are the supplied examples, not the limit of the module. You can define an alphabet for your own
language by providing a small JSON file. The firmware does not contain language-specific spelling rules; the dictionary
determines which words are corrected.

For example, you could prepare a dictionary for Spanish, a dictionary for German, or a combined English and
another-language dictionary. The requirement is that each additional letter can be typed and emitted using a distinct
AltGr+A–Z combination, with the corresponding Shift combination for uppercase. A compatible host input configuration is
required; these examples do not imply that every standard national layout works unchanged.

The [supplied Polish alphabet](tools/polish.json) covers all nine additional Polish letters: ą, ć, ę, ł, ń, ó, ś, ź, ż.
ASCII letters A–Z are built in. Other alphabets can be defined without modifying the C runtime or the dictionary
compiler.

There is one configured character mapping and dictionary per firmware build.

- Any number of languages can contribute rules provided their letters have a consistent, unambiguous representation in
  that mapping.
- Combining incompatible mappings, such as a conventional Latin input layout and a conventional Cyrillic Ukrainian
  layout, is not supported.
- Languages with letters that cannot be represented by A–Z and AltGr+A–Z need a different input model.
- Dead keys, Compose sequences, IMEs and arbitrary Unicode input are not supported.

## Dictionary capacity

The following are measured serialized dictionary sizes from a real Polish/English dictionary, with 246 manual rules in
each build. These are binary dictionary sizes, not C header file sizes or total firmware sizes.

Sizes should be treated as examples, as they depend on the specific rules and their contents.

| Correction rules | Dictionary size (bytes) |
|-----------------:|------------------------:|
|              300 |                   4,928 |
|            1,000 |                  14,099 |
|            5,000 |                  67,984 |
|           11,893 |                 163,838 |

The 11,893-rule dictionary was built into firmware images of 233,416 bytes for the Keychron K1 V6 and 236,978 bytes for
the K1 Pro, both with 256 KiB of Flash. The K1 V6 image was also successfully downloaded using its DFU bootloader.

The number of rules that fit depends on their contents and shared trie paths. Set `--budget` to the space available for
the dictionary on your target, after accounting for the rest of the firmware. The 256 KiB limit is a property of the
dictionary format, not a minimum MCU Flash requirement.

## Quick start

You need a working QMK build environment, a target with memory-mapped Flash (such as an ARM MCU), Community Modules API
1.1.3 or later, and Python 3. AVR targets are not supported by the current firmware implementation. The compiler uses
only the Python standard library.

### 1. Install the module

From the root of your QMK userspace (or QMK firmware tree, if you keep your keymap there):

```sh
mkdir -p modules/jbanaszczyk
git clone https://github.com/jb-qmk/autocorrect.git modules/jbanaszczyk/autocorrect
```

Add `jbanaszczyk/autocorrect` to the `modules` array in your `keymap.json`:

```json
{
  "modules": [
    "jbanaszczyk/autocorrect"
  ]
}
```

Keep your existing module entries. Do not enable the built-in QMK Autocorrect feature alongside this module.

### 2. Generate a sample dictionary

The module expects `private/autocorrect_dictionary.h` in an existing compiler include directory. In a userspace with a
user directory named `jbanaszczyk`, the following commands generate that file directly from the supplied samples.

Run from the root of the userspace containing `modules/` and `users/`:

```sh
mkdir -p users/jbanaszczyk/private
cd modules/jbanaszczyk/autocorrect/tools
python3 ./compile_dictionary.py \
    --layout ./polish.json \
    --manual ../samples/seed_pl.txt \
    --manual ../samples/seed_en.txt \
    --ranked-ahk ../samples/typos.ahk \
    --pl-count 20 \
    --budget 4096 \
    --max-length 20 \
    --output ../../../../users/jbanaszczyk/private/autocorrect_dictionary.h
```

Replace `jbanaszczyk` in the output path with your userspace name. If your keymap does not use a `users/<name>/`
directory, put the header in `private/` under another directory already on the compiler's include path. No custom
include-name macro is required. The dictionary header is mandatory; a build without it fails.

Expected compiler output:

```text
35 rules (10 manual, 25 ranked), 491 bytes, 0 unsupported ranked rules
  PL ranked #20: równiże -> również
  EN ranked #5: hvae -> have
```

The sample is intentionally small so you can test the entire installation before preparing your own dictionary.

### 3. Compile, flash and try it

Assign `ACX_TOG` to a convenient key in your keymap. Build and flash your firmware using your usual QMK commands. Type
one of the examples at the top of this README followed by Space or Enter.

Autocorrect is enabled by default after EEPROM initialization. Toggle it off and on to compare the original and
corrected text. The enabled state persists across restarts.

## Prepare your own dictionary

The compiler accepts two kinds of input: manual rules, which you want to keep, and ranked rules, from which it selects
as many as fit the configured limits. You can use either or both. The files in [samples/](samples/) are small examples,
not a comprehensive or validated spelling dictionary. Review them for your own language mix and vocabulary.

### Define your language alphabet

A–Z are built in. The JSON file maps additional lowercase letters to the A–Z keycodes that produce them with AltGr. For
example, `"ą": "a"` means AltGr+A produces `ą`; `"ź": "x"` means AltGr+X produces `ź`.

Use [tools/polish.json](tools/polish.json) as an example when defining the alphabet of another language. Every extra
character must have a unique underlying A–Z key. The mapping must agree with the host input configuration for both
typing and applying corrections.

### Manual rules

See [seed_pl.txt](samples/seed_pl.txt) and [seed_en.txt](samples/seed_en.txt). Each UTF-8 line contains a typo and its
replacement, separated by whitespace. For example:

```text
będize będzie
jesłi jeśli
ąż aż
bracnh branch
```

Both words must be lowercase. Blank lines and `#` comments are allowed. Use `--manual` once per file; all manual rules
take precedence over ranked rules with the same typo. Conflicting manual corrections are rejected. All manual rules must
fit the limits.

Manual files may contain words in any language representable by the configured alphabet. There is no need to separate
them by language unless it helps you maintain them.

### Ranked rules

Use `--ranked` for a UTF-8 file of whitespace-separated pairs, or `--ranked-ahk` to import plain AutoHotkey hotstrings
in the form `::typo::correction` (not arbitrary AHK scripts). Put the most important rules first.

The supplied [typos.ahk](samples/typos.ahk) contains exactly 20 Polish rules followed by 5 English rules.
`--pl-count 20` tells the compiler where the Polish section ends and the English section begins. It is a split position
in the input, not a dictionary limit.

With this option the compiler takes four rules from the first section, then one from the second, and repeats until both
sections are exhausted. The 4:1 interleaving is applied before selection; if a section runs out, the rest of the other
section is used. Duplicates, manual overrides and size limits can change the final ratio. It is a priority policy, not
language detection.

Omit `--pl-count` for a single language or for a ranked list whose order you have already chosen. For other language
combinations or ratios, prepare the combined order yourself. The compiler does not generate typos or check whether a
rule could change a valid word in another language; curate your rules accordingly.

### Compiler options

| Option                       | Meaning                                                                                                           |
|------------------------------|-------------------------------------------------------------------------------------------------------------------|
| `--layout FILE`              | Required JSON alphabet mapping.                                                                                   |
| `--manual FILE`              | Mandatory rules; repeat for additional files.                                                                     |
| `--ranked FILE`              | Ranked rules as whitespace-separated pairs.                                                                       |
| `--ranked-ahk FILE`          | Ranked rules as plain AHK hotstrings; alternative to `--ranked`.                                                  |
| `--pl-count N`               | First-section size; enables 4:1 interleaving.                                                                     |
| `--budget BYTES`             | Maximum serialized QMK dictionary size; default 163840 (160 KiB). Choose a budget that fits your target firmware. |
| `--nwords N`                 | Maximum total number of rules, including manual rules, not distinct replacement words. Optional.                  |
| `--max-length N`             | Maximum typo length tracked by the runtime; default 16. The generated header carries this value.                  |
| `--output FILE`              | Generated QMK C header.                                                                                           |
| `--binary FILE`              | Optional raw dictionary binary.                                                                                   |
| `--ahk-output FILE`          | Optional AutoHotkey hotstring export.                                                                             |
| `--espanso-output FILE`      | Optional Espanso word-replacement export.                                                                         |
| `--host-scope all\|selected` | Export all merged rules (default), or only the QMK-selected subset.                                               |

At least one output is required. QMK output obeys both the byte and rule limits. By default, host exports are not
constrained by the QMK byte budget, but still obey `--nwords`. With `--host-scope selected` they contain exactly the
rules selected for QMK. Host-only generation is also supported.

The compiler reports the selected rule count, manual/ranked breakdown, serialized size, unsupported ranked entries and
the last selected rank in each input section. Unsupported or overlength manual entries cause an error; unsupported
ranked entries are skipped.

### Optional host exports

From `tools/`, to generate the same sample rules for AutoHotkey and Espanso:

```sh
python3 ./compile_dictionary.py \
    --layout ./polish.json \
    --manual ../samples/seed_pl.txt \
    --manual ../samples/seed_en.txt \
    --ranked-ahk ../samples/typos.ahk \
    --pl-count 20 \
    --ahk-output autocorrect.ahk \
    --espanso-output autocorrect.yml
```

These exports are optional; the firmware does not use them. Keep personal dictionary inputs and generated private
headers outside the public module repository. Only the sample data is distributed here.

## Behavior

The runtime tracks the current word, its cursor position, and the uppercase state of each letter. Backspace and Delete
edit the tracked word; Left and Right move within it. A match is attempted only at the end of the word on a recognized
separator. The unchanged common prefix is retained, and the keyboard sends the necessary Backspace taps and replacement
suffix before allowing the separator to continue through QMK.

- Lowercase, initial uppercase and all-uppercase words are supported; mixed-case words are left unchanged.
- Space, Enter, unshifted Tab, unshifted hyphen and common punctuation trigger a lookup. Shifted digit keys are treated
  as punctuation.
- Other non-letter keypresses, including digits, function keys and shortcuts, establish a new tracking boundary without
  a lookup. Modifier and standard layer-switch keys are transparent. Editing beyond the tracked word also establishes a
  new boundary.
- A word that exceeds the configured maximum length is invalidated. Caps Word and host Caps Lock suspend correction. A
  separator entered inside the word does not trigger a replacement.
- While the word is invalidated, Backspace, Delete, Left and Right do not resume tracking, because the text around the
  cursor is unknown. Tracking resumes at the next separator or other boundary key.
- Keys may overlap. The modifiers of a still-held `ALGR(x)` or `S(x)` keycode are not applied to the next key, just as
  the host does not see them.
- The module preserves modifier state across a correction, including One Shot modifiers.

The keyboard sees key events, not the contents of the host's document. External mouse navigation and text inserted
outside the observed QMK pipeline can make the tracked word differ from the document. The permissive boundary heuristic
is intentional; a boundary is not proof of the actual cursor position. Custom integrations can use the hooks described
below.

### Held keys and host auto-repeat

The host repeats a held key, and the keyboard cannot see those repeats. A key held longer than
`AUTOREPEAT_SUSPECTED_AFTER_MS` is therefore assumed to be repeating:

- a held letter, Backspace, Delete, Left or Right invalidates the tracked word until the next boundary;
- a held separator only cancels a pending undo, since the cursor still follows a separator.

Modifier and layer-switch keys can be held for any length of time. The default is 200 ms. Set it below the shortest
key-repeat delay used on your hosts, in the `config.h` of your keymap or userspace; the shortest Windows setting is
about 250 ms.

```c
#define AUTOREPEAT_SUSPECTED_AFTER_MS 200
```

A key released between the threshold and the actual repeat delay costs at most the correction of that one word.

### Undo a correction

Press Backspace immediately after a correction to restore the original word, including its capitalization and the
separator that followed it.

For example, `ąż` followed by Space becomes `aż `. Pressing Backspace restores `ąż `. Likewise `ąż,` becomes `aż,` and
Backspace restores `ąż,`.

Modifier and transparent layer-switch keys do not invalidate undo. Any other keypress cancels it, and so does holding
the separator long enough to auto-repeat.

Corrections triggered by Enter or Tab are not undoable. Editors respond to these keys with edits of their own, such as
indentation or an accepted completion, so a single Backspace does not take them back.

## Controls and API

| Keycode   | Action                  |
|-----------|-------------------------|
| `ACX_ON`  | Enable autocorrection.  |
| `ACX_OFF` | Disable autocorrection. |
| `ACX_TOG` | Toggle autocorrection.  |

The enabled state is stored in the module's EEPROM datablock. It defaults to enabled after initialization, and is
written only on a state change. Enabling starts a new tracked word immediately.

For programmatic control, include `autocorrect.h`:

```c
void ac_on(void);
void ac_off(void);
void ac_toggle(void);
bool ac_is_enabled(void);
void ac_reset(void);
```

`ac_reset()` invalidates the tracked word and any pending undo without changing the enabled state. Call it when another
feature changes host text or the input context in a way the module cannot observe. The module also invalidates the word
on its suspend-wakeup hook.

### Optional integration hooks

Most keymaps do not need either hook.

```c
void ac_track_letter(uint16_t keycode, bool shifted);
bool ac_is_transparent_keycode(uint16_t keycode);
```

`ac_track_letter()` records a letter produced outside normal event processing, for example by a custom combo calling
`tap_code()` or `tap_code16()`. It accepts a basic or AltGr-encoded letter keycode and its effective uppercase state. It
does not send anything to the host. Call it once for each emitted letter, in output order, only if those letters are not
already observed through the normal pipeline.

Override the weak `ac_is_transparent_keycode()` only if a custom keycode must be ignored without clearing the word, for
example a private layer-switch key used to enter international letters. Standard modifier and layer-switch events
already have this treatment.

## Integration with Myszałek

[Myszałek](https://github.com/jb-qmk/qmk) is the external userspace in which this module was developed. The following
illustrates integration with a custom keymap; none of these additional hooks is required for a conventional AltGr
keymap.

### Module order

In `layouts/tkl_ansi/jbanaszczyk/keymap.json`, keep the modifier-changing module before Autocorrect and the
separator-intercepting module after it. In this userspace the relevant entries are:

```json
[
  "dave-thompson/dropshift",
  "jbanaszczyk/autocorrect",
  "jbanaszczyk/chat_mode"
]
```

Preserve all other entries in your actual `modules` array. The order lets Autocorrect see the effective modifiers and
process Enter before Chat Mode can consume it.

### Custom AltGr layer key

In `layouts/tkl_ansi/jbanaszczyk/keymap.c`, `RA_LAYER` changes the layer rather than typing a character. The module must
not treat it as a new word boundary:

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
#include "autocorrect.h"

bool ac_is_transparent_keycode(uint16_t keycode) {
    return keycode == RA_LAYER;
}
#endif
```

### Custom digraphs

If `users/jbanaszczyk/digraphs.c` emits `sz` or `cz` through a combo action rather than normal key events, report each
emitted letter. For the existing `digraph(uint8_t first)` handler:

```c
static void digraph(uint8_t first) {
    const uint8_t mods = get_mods();
    const uint8_t weak_mods = get_weak_mods();
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    uint8_t effective = mods | weak_mods;
#ifndef NO_ACTION_ONESHOT
    effective |= get_oneshot_mods();
#endif
    ac_track_letter(first, (effective & MOD_MASK_SHIFT) != 0);
#endif
    tap_code(first);
    del_mods(MOD_MASK_SHIFT);
    del_weak_mods(MOD_MASK_SHIFT);
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    ac_track_letter(KC_Z, false);
#endif
    tap_code(KC_Z);
    set_mods(mods);
    set_weak_mods(weak_mods);
    send_keyboard_report();
}
```

Include `autocorrect.h` under `COMMUNITY_MODULE_AUTOCORRECT_ENABLE` in that file. This example preserves the existing
digraph behavior and only adds observation of its output.

### Reset transient input state

Include the same header in `users/jbanaszczyk/jbanaszczyk.c` and add the following to the existing
`reset_transient_state()`:

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    ac_reset();
#endif
```

The dictionary stays in `users/jbanaszczyk/private/autocorrect_dictionary.h`. A public userspace build that does not
contain a dictionary must omit the module; the module has no dictionary-free mode.

## Dictionary format

The compiled dictionary is a byte array in Flash. The compiler encodes lowercase A–Z as symbols 1–26 and the
corresponding AltGr variants as 27–52. The matcher receives the encoded word in writing order, without a terminator. It
requires a complete match and returns the number of characters to erase and a view of the replacement suffix.

The dictionary uses a reverse radix trie. A node header uses bit 7 for the terminal flag, bit 6 for a compressed unary
path and bits 0–5 for the path or branch count. A terminal stores the Backspace count, suffix length and suffix symbols.
A terminal may also have children. Unary paths store the symbols followed by the child node. Branch entries are three
little-endian bytes: six low bits for the symbol and eighteen high bits for the absolute child offset. The root is at
offset zero, and the format supports up to 262144 bytes. Available firmware Flash may impose a smaller limit.

The C matcher (`dictionary.c`, `dictionary.h`) is independent of QMK and reads the dictionary using ordinary memory
accesses.

## Tests

From the module root, the dictionary matcher and the runtime can be tested on a PC with Python 3 and a C compiler:

```sh
python3 tests/test_dictionary.py
python3 tests/test_runtime.py
```

The runtime tests compile `autocorrect.c` against QMK API mocks in `tests/mock/` and a small built-in dictionary. The
mock host models the resulting text, the modifiers of overlapping keys and key auto-repeat with a 250 ms delay; it does
not model actual USB or Bluetooth HID traffic. The tests cover corrections, undo, overlapping keys, held keys and the
stored on/off state. They also type random sequences with holds and rollover and require every correction to replace a
typo that is really present in the host text.

Both scripts accept `--data DIR` to replay real rules as well. The directory must contain the `seed*.txt` files and the
full generated `typos.ahk`. Target firmware builds and hardware tests are separate.

## License

[Boost Software License 1.0](LICENSE).
