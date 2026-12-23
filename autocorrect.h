#pragma once

#include <stdbool.h>
#include <stdint.h>

void ac_reset(void);
void ac_on(void);
void ac_off(void);
void ac_toggle(void);
bool ac_is_enabled(void);
void ac_track_key(uint16_t keycode, uint8_t mods);
bool ac_is_transparent_keycode(uint16_t keycode);
