#include "autocorrect.h"
#include "dictionary.h"
#include "quantum.h"
#include <string.h>

ASSERT_COMMUNITY_MODULES_MIN_API_VERSION(1, 1, 3);

#include "private/autocorrect_dictionary.h"

#ifdef AUTOCORRECT_ENABLE
#    error "Disable QMK built-in Autocorrect when using this module"
#endif

__attribute__((weak)) bool ac_is_transparent_keycode(uint16_t keycode) {
    (void)keycode;
    return false;
}

_Static_assert(AC_DICTIONARY_FORMAT == 1, "Unsupported dictionary format");
_Static_assert(AC_WORD_MAX_LENGTH > 0 && AC_WORD_MAX_LENGTH <= UINT8_MAX, "Invalid word length");

enum {
    AC_ALPHABET_SIZE = KC_Z - KC_A + 1,
    AC_BASIC_FIRST = 1,
    AC_ALTGR_FIRST = AC_BASIC_FIRST + AC_ALPHABET_SIZE
};

#define AC_ALLOWED_LETTER_MODS (MOD_MASK_SHIFT | MOD_BIT(KC_RALT))

extern uint8_t extract_mod_bits(uint16_t code);

typedef struct {
    uint16_t keycode;
    uint8_t mods;
} key_input_t;

typedef struct {
    uint8_t symbol;
    bool uppercase;
} letter_t;

typedef struct {
    letter_t letters[AC_WORD_MAX_LENGTH];
    uint8_t length;
    uint8_t cursor;
    bool valid;
} word_t;

typedef enum {
    WORD_LOWERCASE,
    WORD_TITLE_CASE,
    WORD_UPPERCASE
} word_case_t;

typedef struct {
    ac_match_t match;
    word_case_t letter_case;
    uint8_t prefix_length;
} word_correction_t;

typedef struct {
    word_t original;
    uint8_t prefix_length;
    uint8_t suffix_length;
    uint8_t separator;
    bool undoable;
} correction_undo_t;

static word_t word = {.valid = true};
static correction_undo_t last_correction;
static bool module_enabled = true;

static key_input_t decode_keycode(uint16_t keycode, uint8_t mods) {
    if (IS_QK_MODS(keycode)) {
        mods |= extract_mod_bits(keycode);
        keycode = QK_MODS_GET_BASIC_KEYCODE(keycode);
    }
    return (key_input_t){
        .keycode = keycode,
        .mods = mods,
    };
}

static letter_t letter_from_key(key_input_t key) {
    if (key.mods & ~AC_ALLOWED_LETTER_MODS)
        return (letter_t){0};
    if (key.keycode < KC_A || key.keycode > KC_Z)
        return (letter_t){0};
    const bool altgr = (key.mods & MOD_BIT(KC_RALT)) != 0;
    const uint8_t first = altgr ? AC_ALTGR_FIRST : AC_BASIC_FIRST;
    return (letter_t){
        .symbol = first + key.keycode - KC_A,
        .uppercase = (key.mods & MOD_MASK_SHIFT) != 0,
    };
}

static uint16_t letter_to_keycode(letter_t letter) {
    if (letter.symbol >= AC_ALTGR_FIRST) {
        const uint16_t keycode = KC_A + letter.symbol - AC_ALTGR_FIRST;
        return letter.uppercase ? RSA(keycode) : ALGR(keycode);
    }
    const uint16_t keycode = KC_A + letter.symbol - AC_BASIC_FIRST;
    return letter.uppercase ? S(keycode) : keycode;
}

static void word_clear(word_t* value) {
    *value = (word_t){.valid = true};
}

static void word_invalidate(word_t* value) {
    *value = (word_t){0};
}

static void word_key_insert(word_t* value, letter_t letter) {
    if (!value->valid)
        return;
    if (value->length == AC_WORD_MAX_LENGTH) {
        word_invalidate(value);
        return;
    }
    memmove(value->letters + value->cursor + 1, value->letters + value->cursor, (value->length - value->cursor) * sizeof(value->letters[0]));
    value->letters[value->cursor++] = letter;
    ++value->length;
}

static void word_key_backspace(word_t* value) {
    if (!value->valid || !value->cursor) {
        word_clear(value);
        return;
    }
    memmove(value->letters + value->cursor - 1, value->letters + value->cursor, (value->length - value->cursor) * sizeof(value->letters[0]));
    --value->cursor;
    --value->length;
}

static void word_key_delete(word_t* value) {
    if (!value->valid || value->cursor == value->length) {
        word_clear(value);
        return;
    }
    memmove(value->letters + value->cursor, value->letters + value->cursor + 1, (value->length - value->cursor - 1) * sizeof(value->letters[0]));
    --value->length;
}

static void word_key_move_left(word_t* value) {
    if (!value->valid || !value->cursor) {
        word_clear(value);
        return;
    }
    --value->cursor;
}

static void word_key_move_right(word_t* value) {
    if (!value->valid || value->cursor == value->length) {
        word_clear(value);
        return;
    }
    ++value->cursor;
}

static bool word_match(const word_t* value, word_correction_t* correction) {
    if (!value->valid || !value->length || value->cursor != value->length)
        return false;
    uint8_t symbols[AC_WORD_MAX_LENGTH];
    uint16_t uppercase_count = 0;
    for (uint16_t i = 0; i < value->length; ++i) {
        symbols[i] = value->letters[i].symbol;
        uppercase_count += value->letters[i].uppercase;
    }
    word_case_t letter_case;
    if (!uppercase_count)
        letter_case = WORD_LOWERCASE;
    else if (uppercase_count == 1 && value->letters[0].uppercase)
        letter_case = WORD_TITLE_CASE;
    else if (uppercase_count == value->length)
        letter_case = WORD_UPPERCASE;
    else
        return false;
    ac_match_t match;
    if (!ac_dictionary_match(ac_dictionary, sizeof(ac_dictionary), symbols, value->length, &match))
        return false;
    *correction = (word_correction_t){
        .match = match,
        .letter_case = letter_case,
        .prefix_length = value->length - match.backspaces,
    };
    return true;
}

static void undo_invalidate(void) {
    last_correction.original.valid = false;
}

void ac_reset(void) {
    undo_invalidate();
    word_invalidate(&word);
}

static bool caps_active(void) {
#ifdef CAPS_WORD_ENABLE
    if (is_caps_word_on())
        return true;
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

void ac_track_letter(uint16_t keycode, bool shifted) {
    if (!module_enabled)
        return;
    undo_invalidate();
    if (caps_active()) {
        ac_reset();
        return;
    }
    const letter_t letter = letter_from_key(decode_keycode(keycode, shifted ? MOD_BIT(KC_LSFT) : 0));
    if (letter.symbol)
        word_key_insert(&word, letter);
    else
        ac_reset();
}

static bool is_separator(key_input_t key) {
    if (key.mods & ~MOD_MASK_SHIFT)
        return false;
    switch (key.keycode) {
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
            return !(key.mods & MOD_MASK_SHIFT);
        case KC_1 ... KC_0:
            return (key.mods & MOD_MASK_SHIFT) != 0;
        default:
            return false;
    }
}

static bool is_undoable_separator(key_input_t key) {
    return key.keycode == KC_SPC && !key.mods;
}

static void undo_save(const word_t* original, const word_correction_t* correction, key_input_t key) {
    last_correction = (correction_undo_t){
        .original = *original,
        .prefix_length = correction->prefix_length,
        .suffix_length = correction->match.suffix_length,
        .separator = key.keycode,
        .undoable = is_undoable_separator(key)};
}

static void undo_apply(void) {
    tap_code(KC_BSPC);
    for (uint8_t i = 0; i < last_correction.suffix_length; ++i)
        tap_code(KC_BSPC);
    for (uint8_t i = last_correction.prefix_length; i < last_correction.original.length; ++i)
        tap_code16(letter_to_keycode(last_correction.original.letters[i]));
    tap_code(last_correction.separator);
    undo_invalidate();
    word_clear(&word);
}

static void apply_match(const word_correction_t* correction) {
    const uint8_t mods = get_mods();
    const uint8_t weak = get_weak_mods();
#ifndef NO_ACTION_ONESHOT
    const uint8_t oneshot = get_oneshot_mods();
    clear_oneshot_mods();
#endif
    clear_mods();
    clear_weak_mods();
    send_keyboard_report();
    for (uint8_t i = 0; i < correction->match.backspaces; ++i)
        tap_code(KC_BSPC);
    for (uint8_t i = 0; i < correction->match.suffix_length; ++i) {
        const letter_t letter = {
            .symbol = correction->match.suffix[i],
            .uppercase = correction->letter_case == WORD_UPPERCASE || (correction->letter_case == WORD_TITLE_CASE && correction->prefix_length + i == 0)};
        tap_code16(letter_to_keycode(letter));
    }
    set_mods(mods);
    set_weak_mods(weak);
#ifndef NO_ACTION_ONESHOT
    set_oneshot_mods(oneshot);
#endif
    send_keyboard_report();
}

static bool process_keypress(uint16_t keycode, keyrecord_t* record) {
    (void)record;
    if (IS_MODIFIER_KEYCODE(keycode) || ac_is_transparent_keycode(keycode) || (keycode >= QK_LAYER_MOD && keycode <= QK_PERSISTENT_DEF_LAYER_MAX))
        return true;
#ifndef NO_ACTION_TAPPING
    if (IS_QK_MOD_TAP(keycode) || IS_QK_LAYER_TAP(keycode)) {
        if (!record->tap.count)
            return true;
        keycode = IS_QK_MOD_TAP(keycode) ? QK_MOD_TAP_GET_TAP_KEYCODE(keycode) : QK_LAYER_TAP_GET_TAP_KEYCODE(keycode);
    }
#endif
    const key_input_t key = decode_keycode(keycode, effective_mods());
    const bool caps = caps_active();
    if (!caps && last_correction.original.valid && key.keycode == KC_BSPC && !key.mods && last_correction.undoable) {
        undo_apply();
        return false;
    }
    undo_invalidate();
    if (caps) {
        if (is_separator(key))
            word_clear(&word);
        else
            ac_reset();
        return true;
    }
    const letter_t letter = letter_from_key(key);
    if (letter.symbol) {
        word_key_insert(&word, letter);
        return true;
    }
    if (is_separator(key)) {
        word_correction_t correction;
        if (word_match(&word, &correction)) {
            undo_save(&word, &correction, key);
            apply_match(&correction);
        }
        word_clear(&word);
        return true;
    }
    if (!key.mods) {
        switch (key.keycode) {
            case KC_BSPC:
                word_key_backspace(&word);
                return true;
            case KC_DEL:
                word_key_delete(&word);
                return true;
            case KC_LEFT:
                word_key_move_left(&word);
                return true;
            case KC_RGHT:
                word_key_move_right(&word);
                return true;
            default:
                break;
        }
    }
    word_clear(&word);
    return true;
}

//-----------------------

static void persist_module_state(void) {
    const uint8_t stored = module_enabled;
    eeconfig_update_autocorrect_datablock(&stored, 0, sizeof(stored));
}

void eeconfig_init_autocorrect_datablock(void) {
    module_enabled = true;
    undo_invalidate();
    word_clear(&word);
    persist_module_state();
}

void keyboard_post_init_autocorrect(void) {
    uint8_t stored;
    eeconfig_read_autocorrect_datablock(&stored, 0, sizeof(stored));
    module_enabled = stored != 0;
    keyboard_post_init_autocorrect_kb();
}
void ac_on(void) {
    if (!module_enabled) {
        word_clear(&word);
        module_enabled = true;
        persist_module_state();
    }
}

void ac_off(void) {
    if (module_enabled) {
        module_enabled = false;
        ac_reset();
        persist_module_state();
    }
}

bool ac_is_enabled(void) {
    return module_enabled;
}

void ac_toggle(void) {
    if (ac_is_enabled())
        ac_off();
    else
        ac_on();
}

//-----------------------

bool process_record_autocorrect(uint16_t keycode, keyrecord_t* record) {
    if (!process_record_autocorrect_kb(keycode, record)) {
        ac_reset();
        return false;
    }
    switch (keycode) {
        case ACX_ON:
        case ACX_OFF:
        case ACX_TOG:
            if (record->event.pressed) {
                switch (keycode) {
                    case ACX_ON:
                        ac_on();
                        break;
                    case ACX_OFF:
                        ac_off();
                        break;
                    case ACX_TOG:
                        ac_toggle();
                        break;
                    default:
                        break;
                }
            }
            return false;
        default:
            break;
    }
    if (module_enabled && record->event.pressed)
        return process_keypress(keycode, record);
    return true;
}

void suspend_wakeup_init_autocorrect(void) {
    suspend_wakeup_init_autocorrect_kb();
    ac_reset();
}
