#include "quantum.h"
#include "autocorrect.h"
#include "eeprom.h"
#include "raw_hid.h"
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
static uint8_t eeprom = 1;
void eeconfig_update_autocorrect_datablock(const void* data, uint32_t offset, uint32_t size) {
    (void)offset;
    (void)size;
    eeprom = *(const uint8_t*)data;
}
void eeconfig_read_autocorrect_datablock(void* data, uint32_t offset, uint32_t size) {
    (void)offset;
    (void)size;
    *(uint8_t*)data = eeprom;
}
void keyboard_post_init_autocorrect_kb(void) {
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
void housekeeping_task_autocorrect_kb(void) {
}

static uint8_t eeprom_content[TOTAL_EEPROM_BYTE_COUNT];
static size_t lowest_written_address = TOTAL_EEPROM_BYTE_COUNT;
void eeprom_read_block(void* data, const void* address, size_t size) {
    assert((uintptr_t)address + size <= TOTAL_EEPROM_BYTE_COUNT);
    memcpy(data, eeprom_content + (uintptr_t)address, size);
}
void eeprom_write_block(const void* data, void* address, size_t size) {
    assert((uintptr_t)address + size <= TOTAL_EEPROM_BYTE_COUNT);
    if ((uintptr_t)address < lowest_written_address)
        lowest_written_address = (uintptr_t)address;
    memcpy(eeprom_content + (uintptr_t)address, data, size);
}
size_t mock_lowest_written_address(void) {
    return lowest_written_address;
}

static uint8_t sent_report[32];
void raw_hid_send(uint8_t* data, uint8_t size) {
    assert(size == sizeof(sent_report));
    memcpy(sent_report, data, size);
}
const uint8_t* mock_sent_report(void) {
    return sent_report;
}
bool ac_is_transparent_keycode(uint16_t keycode) {
    return keycode == 0x7e40;
}

uint8_t extract_mod_bits(uint16_t code) {
    const uint8_t m = (code >> 8) & 0x1f;
    return (m & 0x10) ? (m & 0xf) << 4 : m;
}

static uint32_t now;
static bool host_held;
static uint16_t host_held_code;
static uint32_t host_held_since, host_repeats;
uint32_t timer_read32(void) {
    return now;
}
uint32_t timer_elapsed32(uint32_t last) {
    return now - last;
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
            host_insert(((mods & MOD_MASK_SHIFT) ? 0x40 : 0) | (code & 0x3f));
            break;
    }
}

void tap_code(uint8_t code) {
    ++correction_taps;
    host_held = false;
    emit(code);
}
void tap_code16(uint16_t code) {
    ++correction_taps;
    host_held = false;
    emit(code);
}
// Host autorepeat: 250 ms delay, then one repeat per 33 ms, only for the key pressed last.
void mock_advance(uint32_t ms) {
    now += ms;
    if (!host_held || now - host_held_since < 250)
        return;
    const uint32_t due = (now - host_held_since - 250) / 33 + 1;
    for (; host_repeats < due; ++host_repeats)
        emit(host_held_code);
}
size_t mock_cursor(void) {
    return cursor;
}
static bool hold;
void mock_hold(bool state) {
    hold = state;
}
uint8_t mock_eeprom(void) {
    return eeprom;
}
void mock_set_eeprom(uint8_t value) {
    eeprom = value;
}
void mock_press(uint16_t code) {
    keyrecord_t record = {.event.pressed = true, .event.key = {code & 0xff, code >> 8}, .tap.count = hold ? 0 : 1};
    if (process_record_autocorrect(code, &record)) {
        weak_mods = 0;
        if (IS_QK_MOD_TAP(code) || IS_QK_LAYER_TAP(code)) {
            if (!hold)
                emit(code & 0xff);
            return;
        }
        emit(code);
        if (code != 0x7e40 && !IS_MODIFIER_KEYCODE(code) && !(code >= QK_LAYER_MOD && code <= QK_PERSISTENT_DEF_LAYER_MAX)) {
            host_held = true;
            host_held_code = code;
            host_held_since = now;
            host_repeats = 0;
        }
        if (IS_QK_MODS(code))
            weak_mods |= extract_mod_bits(code);
    }
}
void mock_release(uint16_t code) {
    keyrecord_t record = {.event.pressed = false, .event.key = {code & 0xff, code >> 8}, .tap.count = 1};
    process_record_autocorrect(code, &record);
    if (host_held && host_held_code == code)
        host_held = false;
    if (IS_QK_MODS(code))
        weak_mods &= ~extract_mod_bits(code);
}
void mock_key(uint16_t code) {
    mock_press(code);
    mock_release(code);
}
void mock_caps_word(bool state) {
    caps_word = state;
}
void mock_caps(bool state) {
    caps = state;
}
void mock_reset(void) {
    real_mods = weak_mods = oneshot_mods = 0;
    host_held = false;
    caps = caps_word = false;
    length = cursor = correction_taps = 0;
    ac_on();
    ac_reset();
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
