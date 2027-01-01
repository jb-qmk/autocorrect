// How often the rules of the dictionary are used. One counter covers many rules: tools/compile_dictionary.py
// (CounterLayout) decides which ones, tools/correction_statistics.py reads the counters and explains them.
#pragma once

#include <stdbool.h>
#include <stdint.h>

// The counters survive a power loss only with AC_STATS_EEPROM_ENABLE. Otherwise they start from zero.
void ac_statistics_init(uint32_t dictionary_id);

void ac_statistics_count_correction(uint8_t counter);
// The last correction counted by `counter` was taken back.
void ac_statistics_count_undo(uint8_t counter);

uint16_t ac_statistics_read(uint8_t counter);
// `values`: COUNTER_STORE_COUNTER_COUNT of them. With the EEPROM it takes about 200 ms.
void ac_statistics_replace_all(const uint16_t* values);

// Writes to the EEPROM from time to time. To be called from housekeeping_task.
void ac_statistics_task(void);
void ac_statistics_flush(void);

// False also after a failed write: the counters are then kept in RAM until the next start.
bool ac_statistics_are_persistent(void);
