#include "quantum.h"
#include "autocorrect.h"
#include <string.h>
#include <assert.h>

bool process_record_autocorrect(uint16_t keycode, keyrecord_t* record);
static uint8_t real_mods, weak_mods, oneshot_mods;
static bool caps, caps_word;
static uint8_t text[1024];
static size_t length, cursor;
static size_t correction_taps;

uint8_t get_mods(void) {
    return real_mods;
}
uint8_t get_weak_mods(void) {
    return weak_mods;
}
uint8_t get_oneshot_mods(void) {
    return oneshot_mods;
}
void set_mods(uint8_t mods) {
    real_mods = mods;
}
void set_weak_mods(uint8_t mods) {
    weak_mods = mods;
}
void set_oneshot_mods(uint8_t mods) {
    oneshot_mods = mods;
}
void clear_mods(void) {
    real_mods = 0;
}
void clear_weak_mods(void) {
    weak_mods = 0;
}
void clear_oneshot_mods(void) {
    oneshot_mods = 0;
}
void send_keyboard_report(void) {
}
led_t host_keyboard_led_state(void) {
    return (led_t){caps};
}
bool is_caps_word_on(void) {
    return caps_word;
}
bool process_record_autocorrect_kb(uint16_t keycode, keyrecord_t* record) {
    (void)keycode;
    (void)record;
    return true;
}
void suspend_wakeup_init_autocorrect_kb(void) {
}
bool ac_is_transparent_keycode(uint16_t keycode) {
    return keycode == 0x7e40;
}

uint8_t extract_mod_bits(uint16_t code) {
    const uint8_t m = (code >> 8) & 0x1f;
    return (m & 0x10) ? (m & 0xf) << 4 : m;
}

static void host_insert(uint8_t c) {
    assert(length < sizeof(text));
    memmove(text + cursor + 1, text + cursor, length - cursor);
    text[cursor++] = c;
    ++length;
}

static void emit(uint16_t code) {
    if (code == 0x7e40 || IS_MODIFIER_KEYCODE(code) || (code >= QK_LAYER_MOD && code <= QK_PERSISTENT_DEF_LAYER_MAX))
        return;
    uint8_t mods = real_mods | weak_mods | oneshot_mods;
    if (IS_QK_MODS(code)) {
        mods |= extract_mod_bits(code);
        code = QK_MODS_GET_BASIC_KEYCODE(code);
    }
    oneshot_mods = 0;
    if (mods & 0x99)
        return;
    if (code >= KC_A && code <= KC_Z) {
        uint8_t value = code - KC_A + 1 + ((mods & 0x40) ? 26 : 0);
        if (((mods & MOD_MASK_SHIFT) != 0) != caps || caps_word)
            value |= 0x80;
        host_insert(value);
        return;
    }
    switch (code) {
        case KC_BSPC:
            if (cursor) {
                memmove(text + cursor - 1, text + cursor, length - cursor);
                --length;
                --cursor;
            }
            break;
        case KC_DEL:
            if (cursor < length) {
                memmove(text + cursor, text + cursor + 1, length - cursor - 1);
                --length;
            }
            break;
        case KC_LEFT:
            if (cursor)
                --cursor;
            break;
        case KC_RGHT:
            if (cursor < length)
                ++cursor;
            break;
        case KC_SPC:
        case KC_ENT:
        case KC_TAB:
            host_insert(0x60);
            caps_word = false;
            break;
        case KC_MINS:
            host_insert((mods & MOD_MASK_SHIFT) ? 0x62 : 0x61);
            break;
        default:
            host_insert(0x61);
            break;
    }
}

void tap_code(uint8_t code) {
    ++correction_taps;
    emit(code);
}
void tap_code16(uint16_t code) {
    ++correction_taps;
    emit(code);
}
void mock_key(uint16_t code) {
    keyrecord_t record = {.event.pressed = true, .tap.count = 1};
    if (process_record_autocorrect(code, &record))
        emit(code);
    record.event.pressed = false;
    process_record_autocorrect(code, &record);
}
void mock_combo_letter(uint16_t code, bool shifted) {
    ac_observe_letter(code, shifted);
    emit(shifted ? S(code) : code);
}
void mock_caps_word(bool state) {
    caps_word = state;
}
void mock_caps(bool state) {
    caps = state;
}
void mock_reset(void) {
    real_mods = weak_mods = oneshot_mods = 0;
    caps = caps_word = false;
    length = cursor = correction_taps = 0;
    ac_on();
    ac_reset();
    mock_key(KC_SPC);
    length = cursor = 0;
}
size_t mock_length(void) {
    return length;
}
const uint8_t* mock_text(void) {
    return text;
}
size_t mock_correction_taps(void) {
    return correction_taps;
}
