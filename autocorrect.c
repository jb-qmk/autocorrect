#include "quantum.h"
#include "autocorrect.h"
#include "dictionary.h"
#include <string.h>

ASSERT_COMMUNITY_MODULES_MIN_API_VERSION(1, 0, 0);

#ifndef AC_DICTIONARY_HEADER
#    define AC_DICTIONARY_HEADER "autocorrect_dictionary.h"
#endif

#if __has_include(AC_DICTIONARY_HEADER)
#    include AC_DICTIONARY_HEADER
#    define AC_HAS_DICTIONARY 1
#else
#    define AC_HAS_DICTIONARY 0
#endif

#ifdef AUTOCORRECT_ENABLE
#    error "Disable QMK built-in Autocorrect when using this module"
#endif

__attribute__((weak)) bool ac_is_transparent_keycode(uint16_t keycode) {
    (void)keycode;
    return false;
}

#if AC_HAS_DICTIONARY

_Static_assert(AC_DICTIONARY_FORMAT == 1, "Unsupported dictionary format");
_Static_assert(AC_WORD_MAX_LENGTH > 0 && AC_WORD_MAX_LENGTH <= 255, "Invalid word length");

#define AC_UPPERCASE 0x80
#define AC_SYMBOL_MASK 0x3f
#define AC_ALLOWED_LETTER_MODS (MOD_MASK_SHIFT | MOD_BIT(KC_RALT))

static bool enabled = true;
static bool known = true;
static uint8_t word[AC_WORD_MAX_LENGTH];
static uint8_t length;
static uint8_t cursor;

void ac_reset(void) {
    length = cursor = 0;
    known = false;
}

static void boundary(void) {
    length = cursor = 0;
    known = true;
}

void ac_on(void) {
    if (!enabled) {
        ac_reset();
        enabled = true;
    }
}

void ac_off(void) {
    enabled = false;
    ac_reset();
}

bool ac_is_enabled(void) {
    return enabled;
}

static bool caps_active(void) {
#ifdef CAPS_WORD_ENABLE
    if (is_caps_word_on()) {
        return true;
    }
#endif
    return host_keyboard_led_state().caps_lock;
}

static uint8_t effective_mods(void) {
    uint8_t mods = get_mods() | get_weak_mods();
#ifndef NO_ACTION_ONESHOT
    mods |= get_oneshot_mods();
#endif
    return mods;
}

static uint8_t keycode_mods(uint16_t keycode) {
    const uint8_t mods = QK_MODS_GET_MODS(keycode);
    return (mods & 0x10) ? (mods & 0x0f) << 4 : mods;
}

static uint8_t letter_symbol(uint16_t keycode, uint8_t mods) {
    if (IS_QK_MODS(keycode)) {
        mods |= keycode_mods(keycode);
        keycode = QK_MODS_GET_BASIC_KEYCODE(keycode);
    }
    if (keycode < KC_A || keycode > KC_Z || (mods & ~AC_ALLOWED_LETTER_MODS)) {
        return 0;
    }
    return (keycode - KC_A + 1 + ((mods & MOD_BIT(KC_RALT)) ? 26 : 0)) |
           ((mods & MOD_MASK_SHIFT) ? AC_UPPERCASE : 0);
}

static void insert(uint8_t letter) {
    if (!known) {
        return;
    }
    if (length == sizeof(word)) {
        ac_reset();
        return;
    }
    memmove(word + cursor + 1, word + cursor, length - cursor);
    word[cursor++] = letter;
    ++length;
}

void ac_observe_letter(uint16_t keycode, bool shifted) {
    if (!enabled) {
        return;
    }
    if (caps_active()) {
        ac_reset();
        return;
    }
    const uint8_t symbol = letter_symbol(keycode, shifted ? MOD_BIT(KC_LSFT) : 0);
    if (symbol) {
        insert(symbol);
    } else {
        ac_reset();
    }
}

static bool is_separator(uint16_t keycode, uint8_t mods) {
    if (mods & ~MOD_MASK_SHIFT) {
        return false;
    }
    switch (keycode) {
        case KC_SPC:
        case KC_ENT:
        case KC_COMM:
        case KC_DOT:
        case KC_SLSH:
        case KC_SCLN:
        case KC_QUOT:
        case KC_LBRC:
        case KC_RBRC:
        case KC_BSLS:
        case KC_EQL:
        case KC_GRV:
            return true;
        case KC_TAB:
        case KC_MINS:
            return !(mods & MOD_MASK_SHIFT);
        case KC_1 ... KC_0:
            return (mods & MOD_MASK_SHIFT) != 0;
        default:
            return false;
    }
}

static void apply_match(const ac_match_t *match, bool title, bool upper) {
    const uint8_t mods = get_mods();
    const uint8_t weak = get_weak_mods();
#ifndef NO_ACTION_ONESHOT
    const uint8_t oneshot = get_oneshot_mods();
    clear_oneshot_mods();
#endif
    clear_mods();
    clear_weak_mods();
    send_keyboard_report();
    for (uint8_t i = 0; i < match->backspaces; ++i) {
        tap_code(KC_BSPC);
    }
    const size_t prefix_length = length - match->backspaces;
    for (uint8_t i = 0; i < match->suffix_length; ++i) {
        const uint8_t symbol = match->suffix[i];
        const bool shifted = upper || (title && prefix_length + i == 0);
        uint16_t keycode = KC_A + (symbol - 1) % 26;
        if (symbol > 26) {
            keycode = ALGR(keycode);
        }
        if (shifted) {
            keycode = S(keycode);
        }
        tap_code16(keycode);
    }
    set_mods(mods);
    set_weak_mods(weak);
#ifndef NO_ACTION_ONESHOT
    set_oneshot_mods(oneshot);
#endif
    send_keyboard_report();
}

static void finish_word(void) {
    if (!known || !length) {
        boundary();
        return;
    }
    if (cursor != length) {
        ac_reset();
        return;
    }
    uint8_t symbols[AC_WORD_MAX_LENGTH];
    uint8_t uppercase_count = 0;
    for (uint8_t i = 0; i < length; ++i) {
        symbols[i] = word[i] & AC_SYMBOL_MASK;
        uppercase_count += (word[i] & AC_UPPERCASE) != 0;
    }
    const bool title = uppercase_count == 1 && (word[0] & AC_UPPERCASE);
    const bool upper = uppercase_count == length && length > 1;
    if (!uppercase_count || title || upper) {
        ac_match_t match;
        if (ac_dictionary_match(ac_dictionary, sizeof(ac_dictionary), symbols, length, &match)) {
            apply_match(&match, title, upper);
        }
    }
    boundary();
}

static void edit(uint16_t keycode) {
    if (!known) {
        return;
    }
    switch (keycode) {
        case KC_BSPC:
            if (!cursor) {
                ac_reset();
                return;
            }
            memmove(word + cursor - 1, word + cursor, length - cursor);
            --cursor;
            --length;
            return;
        case KC_DEL:
            if (cursor == length) {
                ac_reset();
                return;
            }
            memmove(word + cursor, word + cursor + 1, length - cursor - 1);
            --length;
            return;
        case KC_LEFT:
            if (!cursor) {
                ac_reset();
            } else {
                --cursor;
            }
            return;
        case KC_RGHT:
            if (cursor == length) {
                ac_reset();
            } else {
                ++cursor;
            }
            return;
    }
}

static void observe(uint16_t keycode, keyrecord_t *record) {
    (void)record;
    if (IS_MODIFIER_KEYCODE(keycode) || ac_is_transparent_keycode(keycode) ||
        (keycode >= QK_LAYER_MOD && keycode <= QK_PERSISTENT_DEF_LAYER_MAX)) {
        return;
    }
#ifndef NO_ACTION_TAPPING
    if (IS_QK_MOD_TAP(keycode) || IS_QK_LAYER_TAP(keycode)) {
        if (!record->tap.count) {
            return;
        }
        keycode = IS_QK_MOD_TAP(keycode) ? QK_MOD_TAP_GET_TAP_KEYCODE(keycode) : QK_LAYER_TAP_GET_TAP_KEYCODE(keycode);
    }
#endif
    uint8_t mods = effective_mods();
    const uint8_t symbol = letter_symbol(keycode, mods);
    if (IS_QK_MODS(keycode)) {
        mods |= keycode_mods(keycode);
        keycode = QK_MODS_GET_BASIC_KEYCODE(keycode);
    }
    if (caps_active()) {
        ac_reset();
        if (is_separator(keycode, mods)) {
            boundary();
        }
        return;
    }
    if (symbol) {
        insert(symbol);
        return;
    }
    if (is_separator(keycode, mods)) {
        finish_word();
        return;
    }
    if (!mods && (keycode == KC_BSPC || keycode == KC_DEL || keycode == KC_LEFT || keycode == KC_RGHT)) {
        edit(keycode);
        return;
    }
    ac_reset();
}

#else

void ac_reset(void) {}
void ac_on(void) {}
void ac_off(void) {}
bool ac_is_enabled(void) { return false; }
void ac_observe_letter(uint16_t keycode, bool shifted) {
    (void)keycode;
    (void)shifted;
}

#endif

void ac_toggle(void) {
    if (ac_is_enabled()) {
        ac_off();
    } else {
        ac_on();
    }
}

bool process_record_autocorrect(uint16_t keycode, keyrecord_t *record) {
    if (!process_record_autocorrect_kb(keycode, record)) {
        ac_reset();
        return false;
    }
    switch (keycode) {
        case ACX_ON:
        case ACX_OFF:
        case ACX_TOG:
            if (record->event.pressed) {
                if (keycode == ACX_ON) ac_on();
                else if (keycode == ACX_OFF) ac_off();
                else ac_toggle();
            }
            return false;
    }
#if AC_HAS_DICTIONARY
    if (enabled && record->event.pressed) {
        observe(keycode, record);
    }
#endif
    return true;
}

void suspend_wakeup_init_autocorrect(void) {
    suspend_wakeup_init_autocorrect_kb();
    ac_reset();
}
