#pragma once

#include <stdbool.h>
#include <stdint.h>

void ac_reset(void);
void ac_on(void);
void ac_off(void);
void ac_toggle(void);
bool ac_is_enabled(void);

unsigned long ac_get_dictionary_id(void);
unsigned long ac_get_rule_count(void);
unsigned long ac_get_seed_rule_count(void); // rules that are always included, a part of the rule count
unsigned long ac_get_dictionary_size(void); // bytes of Flash
const char* ac_get_dictionary_description(void);
const char* ac_get_dictionary_json(void); // everything above and the layout of the statistics counters
uint16_t ac_get_statistics_counter_count(void);

bool ac_is_transparent_keycode(uint16_t keycode);
