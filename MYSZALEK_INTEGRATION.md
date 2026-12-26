# Myszałek integration

The generated private dictionary remains in `users/jbanaszczyk/private/autocorrect/autocorrect_dictionary.h`. The latest compiler is included in `tools/`; there is no need to replace an identical local copy.

## `layouts/tkl_ansi/jbanaszczyk/keymap.json`

Move the existing Dropshift entry immediately before the new Autocorrect entry, and place both immediately before the existing Chat Mode entry. Preserve the remaining module entries.

```json
"dave-thompson/dropshift",
"jbanaszczyk/autocorrect",
"jbanaszczyk/chat_mode",
```

## `users/jbanaszczyk/config.h`

```c
#define AC_DICTIONARY_HEADER "private/autocorrect/autocorrect_dictionary.h"
```

## `layouts/tkl_ansi/jbanaszczyk/keymap.c`

Add a transparent custom-keycode classification after the includes. `RA_LAYER` is defined by the keymap.

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
#include "autocorrect.h"

bool ac_is_transparent_keycode(uint16_t keycode) {
    return keycode == RA_LAYER;
}
#endif
```

Assign `ACX_TOG` to a free key on the Fn layer for testing.

## `users/jbanaszczyk/digraphs.c`

Add the module header near the existing includes:

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
#include "autocorrect.h"
#endif
```

Replace `digraph()` with the following version, which reports the two generated letters in the same order as their HID output.

```c
static void digraph(uint8_t first) {
    const uint8_t mods = get_mods();
    const uint8_t weak_mods = get_weak_mods();

#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    uint8_t effective = mods | weak_mods;
#ifndef NO_ACTION_ONESHOT
    effective |= get_oneshot_mods();
#endif
    ac_observe_letter(first, (effective & MOD_MASK_SHIFT) != 0);
#endif

    tap_code(first);
    del_mods(MOD_MASK_SHIFT);
    del_weak_mods(MOD_MASK_SHIFT);

#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    ac_observe_letter(KC_Z, false);
#endif

    tap_code(KC_Z);
    set_mods(mods);
    set_weak_mods(weak_mods);
    send_keyboard_report();
}
```

## `users/jbanaszczyk/jbanaszczyk.c`

Include the module header alongside the other module headers:

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
#include "autocorrect.h"
#endif
```

Add to the existing `reset_transient_state()`:

```c
#ifdef COMMUNITY_MODULE_AUTOCORRECT_ENABLE
    ac_reset();
#endif
```

The module also resets on USB wakeup. No EEPROM data, new scheduler or Raw HID handler is required.

## First hardware verification

Use the existing 300-rule generated header. Test corrections on Space and Enter, Polish AltGr letters, initial uppercase, editing a tracked word with Backspace and arrows, the `sz`/`cz` combos, and the toggle. Test USB and Bluetooth separately. Test the public build without the private submodule.
