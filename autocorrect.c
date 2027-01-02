#include "autocorrect.h"
#include "correction_statistics.h"
#include "counter_store.h"
#include "dictionary.h"
#include "quantum.h"
#include <string.h>

ASSERT_COMMUNITY_MODULES_MIN_API_VERSION(1, 1, 3);

#if __has_include("private/autocorrect_dictionary.h")
#    include "private/autocorrect_dictionary.h"
#    include "private/autocorrect_replacements.h"
#    include "private/autocorrect_metadata.h"
#else
#    pragma message "No private/autocorrect_dictionary.h: building with the small sample dictionary"
#    include "samples/autocorrect_dictionary.h"
#    include "samples/autocorrect_replacements.h"
#    include "samples/autocorrect_metadata.h"
#endif

#ifdef AUTOCORRECT_ENABLE
#    error "Disable QMK built-in Autocorrect when using this module"
#endif

_Static_assert(AC_DICTIONARY_FORMAT == 3, "Unsupported dictionary format: run tools/compile_dictionary.py again");
_Static_assert(AC_WORD_MAX_LENGTH > 0 && AC_WORD_MAX_LENGTH <= 63, "The dictionary stores the number of backspaces in 6 bits");

_Static_assert(AC_STATISTICS_COUNTER_COUNT <= COUNTER_STORE_COUNTER_COUNT, "The dictionary uses more counters than there are");

#if defined(CONSOLE_ENABLE) && defined(AC_DEBUG)
#    define debug_log(format, ...) dprintf("autocorrect: " format "\n", ##__VA_ARGS__)
#else
#    define debug_log(format, ...) \
        do {                         \
        } while (0)
#endif

#if defined(CONSOLE_ENABLE)
#    define debug_warning(format, ...) dprintf("autocorrect: warning: " format "\n", ##__VA_ARGS__)
#else
#    define debug_warning(format, ...) \
        do {                             \
        } while (0)
#endif

static const ac_dictionary_t dictionary = {
    .trie = ac_dictionary,
    .trie_size = sizeof(ac_dictionary),
    .replacements = ac_replacements,
    .replacements_size = sizeof(ac_replacements),
};

// Defined in quantum.c, declared in no header.
extern uint8_t extract_mod_bits(uint16_t code);

//----------------------- Keys and letters

// A pressed key: its basic keycode and every modifier that applies to it.
typedef struct {
    uint16_t keycode;
    uint8_t mods;
} keystroke_t;

// Dictionary symbols: 1..26 are the keys A..Z, 27..52 the same keys with AltGr.
enum {
    NO_SYMBOL = 0,
    SYMBOL_A = 1,
    SYMBOL_ALTGR_A = SYMBOL_A + KC_Z - KC_A + 1,
};

typedef struct {
    uint8_t symbol;
    bool uppercase;
} letter_t;

static keystroke_t keystroke(uint16_t keycode, uint8_t mods) {
    if (IS_QK_MODS(keycode)) {
        mods |= extract_mod_bits(keycode);
        keycode = QK_MODS_GET_BASIC_KEYCODE(keycode);
    }
    return (keystroke_t){
        .keycode = keycode,
        .mods = mods,
    };
}

static bool has_shift(keystroke_t key) {
    return (key.mods & MOD_MASK_SHIFT) != 0;
}

static bool has_altgr(keystroke_t key) {
    return (key.mods & MOD_BIT(KC_RALT)) != 0;
}

static bool has_mods_other_than(keystroke_t key, uint8_t allowed) {
    return (key.mods & ~allowed) != 0;
}

static bool is_plain(keystroke_t key, uint16_t keycode) {
    return key.keycode == keycode && !key.mods;
}

static bool is_letter(letter_t letter) {
    return letter.symbol != NO_SYMBOL;
}

static letter_t letter_of(keystroke_t key) {
    if (key.keycode < KC_A || key.keycode > KC_Z || has_mods_other_than(key, MOD_MASK_SHIFT | MOD_BIT(KC_RALT)))
        return (letter_t){.symbol = NO_SYMBOL};
    return (letter_t){
        .symbol = (has_altgr(key) ? SYMBOL_ALTGR_A : SYMBOL_A) + key.keycode - KC_A,
        .uppercase = has_shift(key),
    };
}

static uint16_t keycode_of(letter_t letter) {
    if (letter.symbol >= SYMBOL_ALTGR_A) {
        const uint16_t keycode = KC_A + letter.symbol - SYMBOL_ALTGR_A;
        return letter.uppercase ? RSA(keycode) : ALGR(keycode);
    }
    const uint16_t keycode = KC_A + letter.symbol - SYMBOL_A;
    return letter.uppercase ? S(keycode) : keycode;
}

// Shifted digits are punctuation: ! @ # $ % ^ & * ( ). Shift+Minus is an underscore.
static bool is_separator(keystroke_t key) {
    if (has_mods_other_than(key, MOD_MASK_SHIFT))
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
            return !has_shift(key);
        case KC_1 ... KC_0:
            return has_shift(key);
        default:
            return false;
    }
}

//----------------------- Modifiers

typedef struct {
    uint8_t real;
    uint8_t weak;
    uint8_t oneshot;
} mods_t;

// The modifiers the host will see with the key being processed. Weak mods are left out: here they are leftovers
// of an ALGR(x) or S(x) key that is still held, and QMK clears them before the current key is sent.
static uint8_t active_mods(void) {
    uint8_t mods = get_mods();
#ifndef NO_ACTION_ONESHOT
    mods |= get_oneshot_mods();
#endif
    return mods;
}

// Taps sent by this module must reach the host without the modifiers that are currently held.
static mods_t release_mods(void) {
    const mods_t held = {
        .real = get_mods(),
        .weak = get_weak_mods(),
#ifndef NO_ACTION_ONESHOT
        .oneshot = get_oneshot_mods(),
#endif
    };
#ifndef NO_ACTION_ONESHOT
    clear_oneshot_mods();
#endif
    clear_mods();
    clear_weak_mods();
    send_keyboard_report();
    return held;
}

static void restore_mods(mods_t held) {
    set_mods(held.real);
    set_weak_mods(held.weak);
#ifndef NO_ACTION_ONESHOT
    set_oneshot_mods(held.oneshot);
#endif
    send_keyboard_report();
}

static bool caps_active(void) {
#ifdef CAPS_WORD_ENABLE
    if (is_caps_word_on())
        return true;
#endif
    return host_keyboard_led_state().caps_lock;
}

//----------------------- Tracked word

typedef struct {
    letter_t letters[AC_WORD_MAX_LENGTH];
    uint8_t length;
    uint8_t cursor;
} word_t;

typedef enum {
    CASE_LOWER,
    CASE_TITLE,
    CASE_UPPER,
    CASE_MIXED,
} word_case_t;

static word_t word;

// False: what stands before the host cursor is unknown. Nothing is tracked until a key starts a new word.
static bool tracking = true;

static void start_new_word(void) {
    word = (word_t){0};
    tracking = true;
}

static void stop_tracking(void) {
    word = (word_t){0};
    tracking = false;
}

static bool word_is_full(void) {
    return word.length == AC_WORD_MAX_LENGTH;
}

static bool has_letter_before_cursor(void) {
    return word.cursor > 0;
}

static bool has_letter_after_cursor(void) {
    return word.cursor < word.length;
}

static bool cursor_ends_word(void) {
    return tracking && word.length > 0 && word.cursor == word.length;
}

static void word_insert(letter_t letter) {
    if (!tracking)
        return;
    if (word_is_full()) {
        debug_log("word skipped: too long");
        stop_tracking();
        return;
    }
    letter_t* at_cursor = word.letters + word.cursor;
    memmove(at_cursor + 1, at_cursor, (word.length - word.cursor) * sizeof(letter_t));
    *at_cursor = letter;
    ++word.cursor;
    ++word.length;
}

static void word_remove(uint8_t index) {
    memmove(word.letters + index, word.letters + index + 1, (word.length - index - 1) * sizeof(letter_t));
    --word.length;
}

// Backspace, Delete, Left and Right are followed inside the tracked word. One that leaves it starts a new word
// at the cursor: a guess, the cursor may be in the middle of other text. While nothing is tracked they change
// nothing: the text around the cursor stays unknown.

static void word_backspace(void) {
    if (!has_letter_before_cursor()) {
        start_new_word();
        return;
    }
    --word.cursor;
    word_remove(word.cursor);
}

static void word_delete(void) {
    if (!has_letter_after_cursor()) {
        start_new_word();
        return;
    }
    word_remove(word.cursor);
}

static void word_move_left(void) {
    if (!has_letter_before_cursor()) {
        start_new_word();
        return;
    }
    --word.cursor;
}

static void word_move_right(void) {
    if (!has_letter_after_cursor()) {
        start_new_word();
        return;
    }
    ++word.cursor;
}

static bool is_edit_key(keystroke_t key) {
    return is_plain(key, KC_BSPC) || is_plain(key, KC_DEL) || is_plain(key, KC_LEFT) || is_plain(key, KC_RGHT);
}

static void word_edit(keystroke_t key) {
    if (!tracking)
        return;
    switch (key.keycode) {
        case KC_BSPC:
            word_backspace();
            break;
        case KC_DEL:
            word_delete();
            break;
        case KC_LEFT:
            word_move_left();
            break;
        case KC_RGHT:
            word_move_right();
            break;
        default:
            break;
    }
}

static word_case_t word_case(void) {
    uint8_t uppercase_count = 0;
    for (uint8_t i = 0; i < word.length; ++i)
        uppercase_count += word.letters[i].uppercase;
    if (uppercase_count == 0)
        return CASE_LOWER;
    if (uppercase_count == 1 && word.letters[0].uppercase)
        return CASE_TITLE;
    if (uppercase_count == word.length)
        return CASE_UPPER;
    return CASE_MIXED;
}

//----------------------- Correction

typedef struct {
    ac_match_t match;
    word_case_t letter_case;
    uint8_t kept_length; // letters at the start of the word that stay as typed
} correction_t;

static bool find_correction(correction_t* correction) {
    if (!cursor_ends_word())
        return false;
    const word_case_t letter_case = word_case();
    if (letter_case == CASE_MIXED) {
        debug_log("word skipped: mixed case");
        return false;
    }
    uint8_t symbols[AC_WORD_MAX_LENGTH];
    for (uint8_t i = 0; i < word.length; ++i)
        symbols[i] = word.letters[i].symbol;
    ac_match_t match;
    if (!ac_dictionary_match(&dictionary, symbols, word.length, &match))
        return false;
    *correction = (correction_t){
        .match = match,
        .letter_case = letter_case,
        .kept_length = word.length - match.backspaces,
    };
    return true;
}

static bool is_uppercase_at(word_case_t letter_case, uint8_t position) {
    return letter_case == CASE_UPPER || (letter_case == CASE_TITLE && position == 0);
}

static void tap_backspaces(uint8_t count) {
    for (uint8_t i = 0; i < count; ++i)
        tap_code(KC_BSPC);
}

static void apply_correction(const correction_t* correction) {
    const mods_t held = release_mods();
    tap_backspaces(correction->match.backspaces);
    for (uint8_t i = 0; i < correction->match.suffix_length; ++i) {
        const letter_t letter = {
            .symbol = correction->match.suffix[i],
            .uppercase = is_uppercase_at(correction->letter_case, correction->kept_length + i),
        };
        tap_code16(keycode_of(letter));
    }
    restore_mods(held);
}

//----------------------- Undo

// Armed by a correction, until the next key.
typedef struct {
    bool armed;
    word_t typed;
    uint8_t kept_length;
    uint8_t replacement_length;
    uint8_t counter;
    keystroke_t separator;
} undo_t;

static undo_t undo;

// Editors answer Enter and Tab with edits of their own (indentation, an accepted completion), so one Backspace
// does not take such a separator back.
static bool is_undoable_separator(keystroke_t key) {
    return key.keycode != KC_ENT && key.keycode != KC_TAB;
}

static void undo_arm(const correction_t* correction, keystroke_t separator) {
    undo = (undo_t){
        .armed = true,
        .typed = word,
        .kept_length = correction->kept_length,
        .replacement_length = correction->match.suffix_length,
        .counter = correction->match.counter,
        .separator = separator,
    };
}

static void undo_disarm(void) {
    undo.armed = false;
}

static bool undoes_correction(keystroke_t key) {
    return undo.armed && is_plain(key, KC_BSPC) && !caps_active();
}

static void undo_correction(void) {
    const mods_t held = release_mods();
    tap_backspaces(1 + undo.replacement_length); // the separator, then the replacement
    for (uint8_t i = undo.kept_length; i < undo.typed.length; ++i)
        tap_code16(keycode_of(undo.typed.letters[i]));
    tap_code16(has_shift(undo.separator) ? S(undo.separator.keycode) : undo.separator.keycode);
    restore_mods(held);
    debug_log("correction undone, counter #%u", undo.counter);
    ac_statistics_count_undo(undo.counter);
    undo_disarm();
    start_new_word();
}

//----------------------- Host autorepeat

// A key held this long is assumed to be repeating on the host, where the repeats cannot be seen.
// Keep it below the repeat delay of the host.
#ifndef AUTOREPEAT_SUSPECTED_AFTER_MS
#    define AUTOREPEAT_SUSPECTED_AFTER_MS 200
#endif

// The host repeats only the key pressed last.
typedef struct {
    bool held;
    keypos_t position;
    uint32_t since;
    bool separator;
} last_press_t;

static last_press_t last_press;

static void last_press_set(const keyrecord_t* record, keystroke_t key) {
    last_press = (last_press_t){
        .held = true,
        .position = record->event.key,
        .since = timer_read32(),
        .separator = is_separator(key),
    };
}

static void last_press_forget(void) {
    last_press.held = false;
}

static bool autorepeat_suspected(void) {
    return last_press.held && timer_elapsed32(last_press.since) > AUTOREPEAT_SUSPECTED_AFTER_MS;
}

// Repeated separators leave the cursor at a word boundary, as the first one did. Any other repeated key
// leaves unknown text around the cursor, so the next letter starts a new word.
static void assume_autorepeat(void) {
    debug_log("autorepeat suspected");
    undo_disarm();
    if (!last_press.separator)
        start_new_word();
    last_press_forget();
}

//----------------------- Key events

__attribute__((weak)) bool ac_is_transparent_keycode(uint16_t keycode) {
    (void)keycode;
    return false;
}

// LM, TO, MO, DF, TG, OSL, OSM, TT and PDF keycodes form one contiguous range.
static bool is_layer_or_mod_switch(uint16_t keycode) {
    return keycode >= QK_LAYER_MOD && keycode <= QK_PERSISTENT_DEF_LAYER_MAX;
}

// Narrows a press to the keycode it types. False: it types nothing, so it neither extends nor ends the word.
static bool typed_keycode(uint16_t* keycode, const keyrecord_t* record) {
    if (IS_MODIFIER_KEYCODE(*keycode) || is_layer_or_mod_switch(*keycode) || ac_is_transparent_keycode(*keycode))
        return false;
#ifndef NO_ACTION_TAPPING
    if (IS_QK_MOD_TAP(*keycode) || IS_QK_LAYER_TAP(*keycode)) {
        if (!record->tap.count)
            return false;
        *keycode = IS_QK_MOD_TAP(*keycode) ? QK_MOD_TAP_GET_TAP_KEYCODE(*keycode) : QK_LAYER_TAP_GET_TAP_KEYCODE(*keycode);
    }
#else
    (void)record;
#endif
    return true;
}

static void correct_word(keystroke_t separator) {
    correction_t correction;
    if (!find_correction(&correction))
        return;
    if (is_undoable_separator(separator))
        undo_arm(&correction, separator);
    debug_log("corrected: %u backspaces, %u letters, counter #%u", correction.match.backspaces, correction.match.suffix_length, correction.match.counter);
    apply_correction(&correction);
    ac_statistics_count_correction(correction.match.counter);
}

static void track(keystroke_t key) {
    if (caps_active()) {
        // The host changes the case of letters typed now: the word is skipped, tracking resumes after it.
        if (is_separator(key))
            start_new_word();
        else
            stop_tracking();
        return;
    }
    const letter_t letter = letter_of(key);
    if (is_letter(letter)) {
        word_insert(letter);
        return;
    }
    if (is_separator(key)) {
        correct_word(key);
        start_new_word();
        return;
    }
    if (is_edit_key(key))
        word_edit(key);
    else
        start_new_word();
}

// False: the press was consumed and must not reach the host.
static bool process_keypress(uint16_t keycode, const keyrecord_t* record) {
    if (!typed_keycode(&keycode, record))
        return true;
    if (autorepeat_suspected())
        assume_autorepeat();
    const keystroke_t key = keystroke(keycode, active_mods());
    if (undoes_correction(key)) {
        undo_correction();
        last_press_forget(); // the separator was tapped again, so the host sees no key held
        return false;
    }
    last_press_set(record, key);
    undo_disarm();
    track(key);
    return true;
}

static void process_keyrelease(const keyrecord_t* record) {
    if (!last_press.held || !KEYEQ(record->event.key, last_press.position))
        return;
    if (autorepeat_suspected())
        assume_autorepeat();
    last_press_forget();
}

//----------------------- Public API

static bool enabled = true;

static void save_enabled(void) {
    debug_log("%s", enabled ? "enabled" : "disabled");
    const uint8_t stored = enabled;
    eeconfig_update_autocorrect_datablock(&stored, 0, sizeof(stored));
}

// The next letter starts a new word. After a connection or a wake-up that is nearly always true, and without this guess
// the first word would never be corrected.
void ac_reset(void) {
    undo_disarm();
    start_new_word();
    last_press_forget();
}

void ac_on(void) {
    if (enabled)
        return;
    enabled = true;
    save_enabled();
}

void ac_off(void) {
    if (!enabled)
        return;
    enabled = false;
    ac_reset();
    save_enabled();
}

void ac_toggle(void) {
    if (enabled)
        ac_off();
    else
        ac_on();
}

bool ac_is_enabled(void) {
    return enabled;
}

unsigned long ac_get_dictionary_id(void) {
    return ac_dictionary_metadata.dictionary_id;
}

unsigned long ac_get_rule_count(void) {
    return ac_dictionary_metadata.rule_count;
}

unsigned long ac_get_seed_rule_count(void) {
    return ac_dictionary_metadata.seed_rule_count;
}

unsigned long ac_get_dictionary_size(void) {
    return ac_dictionary_metadata.dictionary_size;
}

const char* ac_get_dictionary_description(void) {
    return ac_dictionary_metadata.description;
}

const char* ac_get_dictionary_json(void) {
    return ac_dictionary_metadata.json;
}

uint16_t ac_get_statistics_counter_count(void) {
    return AC_STATISTICS_COUNTER_COUNT;
}

//----------------------- QMK hooks

void eeconfig_init_autocorrect_datablock(void) {
    enabled = true;
    ac_reset();
    save_enabled();
}

void keyboard_post_init_autocorrect(void) {
    uint8_t stored;
    eeconfig_read_autocorrect_datablock(&stored, 0, sizeof(stored));
    enabled = stored != 0;
    ac_statistics_init(ac_get_dictionary_id());
    keyboard_post_init_autocorrect_kb();
}

bool process_record_autocorrect(uint16_t keycode, keyrecord_t* record) {
    if (!process_record_autocorrect_kb(keycode, record)) {
        ac_reset();
        return false;
    }
    switch (keycode) {
        case ACX_ON:
            if (record->event.pressed)
                ac_on();
            return false;
        case ACX_OFF:
            if (record->event.pressed)
                ac_off();
            return false;
        case ACX_TOG:
            if (record->event.pressed)
                ac_toggle();
            return false;
        case ACX_STATS_FLUSH:
            if (record->event.pressed) {
                ac_statistics_flush();
                if (ac_statistics_are_persistent())
                    debug_log("statistics written");
                else
                    debug_warning("statistics are not persistent");
            }
            return false;
        default:
            break;
    }
    if (!enabled)
        return true;
    if (record->event.pressed)
        return process_keypress(keycode, record);
    process_keyrelease(record);
    return true;
}

void housekeeping_task_autocorrect(void) {
    housekeeping_task_autocorrect_kb();
    ac_statistics_task();
}

void suspend_wakeup_init_autocorrect(void) {
    suspend_wakeup_init_autocorrect_kb();
    ac_reset();
}
