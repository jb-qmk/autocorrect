# Myszałek integration

How the module is wired into the author's own userspace.

## Dictionary

The generated dictionary is private and lives in `users/jbanaszczyk/private/`: `autocorrect_dictionary.h`,
`autocorrect_replacements.h` and `autocorrect_metadata.h`, always made together by `compile_dictionary.py`. The module includes them as `private/...`,
and falls back to the same files in `samples/` when they are missing.
The compiler is in `tools/`.

## `layouts/tkl_ansi/jbanaszczyk/keymap.json`

The order of the modules matters:

```json
"dave-thompson/dropshift",
"jbanaszczyk/autocorrect",
"jbanaszczyk/chat_mode",
```

Dropshift comes first, so that Autocorrect sees a letter after a late Shift has been dropped. Autocorrect comes before
Chat Mode, so that it sees every Enter, also the ones that Chat Mode takes over.

## `layouts/tkl_ansi/jbanaszczyk/keymap.c`

`RA_LAYER` is a custom keycode that only switches a layer. Autocorrect cannot know that, and would end the word on it:

```c
#include "autocorrect.h"

bool ac_is_transparent_keycode(uint16_t keycode) {
    return keycode == RA_LAYER;
}
```

`keyboard_post_init_help_user()` adds the dictionary to the status report of the `help` module:

```c
help_register_bool("Autocorrect enabled", ac_is_enabled);
help_register_ulong("Autocorrect dictionary ID", "0x%08lX", ac_get_dictionary_id);
help_register_bool("Autocorrect statistics persistent", ac_statistics_are_persistent);
help_register_string("Autocorrect dictionary", ac_get_dictionary_description);
help_register_ulong("Autocorrect dictionary size", "%lu B", ac_get_dictionary_size);
help_register_ulong("Autocorrect rules", "%lu", ac_get_rule_count);
help_register_ulong("Autocorrect seed rules", "%lu", ac_get_seed_rule_count);
```

## Statistics

`AC_STATS_EEPROM_ENABLE` is defined in `keyboards/jbanaszczyk/config.h`, for both keyboards.

`users/jbanaszczyk/raw_hid_dispatcher.c` shares Raw HID between the modules:

```c
void raw_hid_receive(uint8_t* data, uint8_t length) {
    if (!secrets_raw_hid_receive(data, length))
        ac_statistics_raw_hid_receive(data, length);
}
```

After adding a keycode to `qmk_module.json` run `qmk clean`: a build does not notice the change by itself.

## `users/jbanaszczyk/digraphs.c`

Fast typing overlaps `s` and `z`, often in the wrong order. A combo puts them right and types both letters. It does not
send them with `tap_code()`, which Autocorrect would not see, but passes them to `process_record()`:

```c
static void type_letter_as_key_press(uint16_t keycode) {
    keyrecord_t record = {.event = MAKE_COMBOEVENT(true), .keycode = keycode};
    process_record(&record);

    record.event.pressed = false;
    process_record(&record);
}
```

Autocorrect tracks them like any other letters, so it needs no function of its own for combos.

## `users/jbanaszczyk/transient_state.c`

`transient_state_reset()` runs after 5 minutes without a key press and on wake-up. It calls `ac_reset()`: the word
typed before the break is forgotten, and the next letter starts a new one. It also calls
`ac_statistics_flush()`, so corrections that wait in RAM are saved before the keyboard may be unplugged.

## Hardware verification

Corrections on Space and Enter, Polish AltGr letters, initial uppercase, editing a tracked word with Backspace and
arrows, overlapped `sz` / `cz` / `dz`, the toggle. USB and Bluetooth separately.
