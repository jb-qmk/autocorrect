#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#define ASSERT_COMMUNITY_MODULES_MIN_API_VERSION(a, b, c) _Static_assert(1, "API")
#define KC_A 4
#define KC_Z 29
#define KC_1 30
#define KC_0 39
#define KC_ENT 40
#define KC_ESC 41
#define KC_BSPC 42
#define KC_TAB 43
#define KC_SPC 44
#define KC_MINS 45
#define KC_EQL 46
#define KC_LBRC 47
#define KC_RBRC 48
#define KC_BSLS 49
#define KC_SCLN 51
#define KC_QUOT 52
#define KC_GRV 53
#define KC_COMM 54
#define KC_DOT 55
#define KC_SLSH 56
#define KC_DEL 76
#define KC_RGHT 79
#define KC_LEFT 80
#define KC_LCTL 224
#define KC_LSFT 225
#define KC_RALT 230
#define KC_RGUI 231
#define MOD_BIT(kc) (1u << ((kc) - KC_LCTL))
#define MOD_MASK_SHIFT 0x22
#define ALGR(kc) ((kc) | 0x1400)
#define S(kc) ((kc) | 0x0200)
#define RSA(kc) ((kc) | 0x1600)
#define IS_QK_MODS(kc) ((kc) >= 0x0100 && (kc) <= 0x1fff)
#define QK_MODS_GET_MODS(kc) (((kc) >> 8) & 0x1f)
#define QK_MODS_GET_BASIC_KEYCODE(kc) ((kc) & 0xff)
#define IS_MODIFIER_KEYCODE(kc) ((kc) >= KC_LCTL && (kc) <= KC_RGUI)
#define QK_LAYER_MOD 0x5000
#define QK_PERSISTENT_DEF_LAYER_MAX 0x52ff
#define IS_QK_MOD_TAP(kc) ((kc) >= 0x2000 && (kc) <= 0x3fff)
#define IS_QK_LAYER_TAP(kc) ((kc) >= 0x4000 && (kc) <= 0x4fff)
#define QK_MOD_TAP_GET_TAP_KEYCODE(kc) ((kc) & 0xff)
#define QK_LAYER_TAP_GET_TAP_KEYCODE(kc) ((kc) & 0xff)
#define ACX_ON 0x7d00
#define ACX_OFF 0x7d01
#define ACX_TOG 0x7d02
#define ACX_STATS_FLUSH 0x7d03
#define dprintf(...) ((void)0)
#define CAPS_WORD_ENABLE

typedef struct {
    uint8_t col;
    uint8_t row;
} keypos_t;
#define KEYEQ(keya, keyb) ((keya).row == (keyb).row && (keya).col == (keyb).col)
uint32_t timer_read32(void);
uint32_t timer_elapsed32(uint32_t last);
typedef struct {
    struct {
        keypos_t key;
        bool pressed;
    } event;
    struct {
        uint8_t count;
    } tap;
} keyrecord_t;
typedef struct {
    bool caps_lock;
} led_t;
uint8_t get_mods(void);
uint8_t get_weak_mods(void);
uint8_t get_oneshot_mods(void);
void set_mods(uint8_t mods);
void set_weak_mods(uint8_t mods);
void set_oneshot_mods(uint8_t mods);
void clear_mods(void);
void clear_weak_mods(void);
void clear_oneshot_mods(void);
uint8_t extract_mod_bits(uint16_t code);
void send_keyboard_report(void);
void tap_code(uint8_t code);
void tap_code16(uint16_t code);
led_t host_keyboard_led_state(void);
bool is_caps_word_on(void);
bool process_record_autocorrect_kb(uint16_t keycode, keyrecord_t* record);
void suspend_wakeup_init_autocorrect_kb(void);
void housekeeping_task_autocorrect_kb(void);
void eeconfig_update_autocorrect_datablock(const void* data, uint32_t offset, uint32_t length);
void eeconfig_read_autocorrect_datablock(void* data, uint32_t offset, uint32_t length);
void keyboard_post_init_autocorrect_kb(void);
