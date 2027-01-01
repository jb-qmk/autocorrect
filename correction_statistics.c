#include "correction_statistics.h"
#include "counter_store.h"

enum { UNDO_COUNTER = 0 };

#ifdef AC_STATS_EEPROM_ENABLE

//----------------------- Counters in the EEPROM

#    include "quantum.h"
#    include "eeprom.h"
#    include "nvm_eeprom_eeconfig_internal.h"

// The end of the EEPROM. Settings of QMK and data of the modules are at its beginning.
#    define STORAGE_ADDRESS (TOTAL_EEPROM_BYTE_COUNT - COUNTER_STORE_SIZE)

_Static_assert(STORAGE_ADDRESS >= EECONFIG_SIZE, "The counters would overwrite the settings");
_Static_assert(STORAGE_ADDRESS % COUNTER_STORE_PAGE_SIZE == 0, "A page of the counter store must be one page of the EEPROM");
#    if defined(VIA_ENABLE) || defined(DYNAMIC_KEYMAP_ENABLE)
#        error "The dynamic keymap uses the same part of the EEPROM as the statistics"
#    endif

static void* page_address(uint8_t page) {
    return (void*)(uintptr_t)(STORAGE_ADDRESS + page * COUNTER_STORE_PAGE_SIZE);
}

void counter_storage_read_page(uint8_t page, void* data) {
    eeprom_read_block(data, page_address(page), COUNTER_STORE_PAGE_SIZE);
}

void counter_storage_write_page(uint8_t page, const void* data) {
    eeprom_write_block(data, page_address(page), COUNTER_STORE_PAGE_SIZE);
}

void ac_statistics_init(uint32_t dictionary_id) {
    counter_store_init(dictionary_id);
}

static void increment(uint8_t counter) {
    counter_store_increment(counter);
}

static void decrement(uint8_t counter) {
    counter_store_decrement(counter);
}

uint16_t ac_statistics_read(uint8_t counter) {
    return counter_store_read(counter);
}

void ac_statistics_replace_all(const uint16_t* values) {
    counter_store_replace_all(values);
}

void ac_statistics_task(void) {
    counter_store_task();
}

void ac_statistics_flush(void) {
    counter_store_flush();
}

bool ac_statistics_are_persistent(void) {
    return !counter_store_has_failed();
}

#else

//----------------------- Counters in RAM only

#    include <string.h>

static uint16_t counters[COUNTER_STORE_COUNTER_COUNT];

void ac_statistics_init(uint32_t dictionary_id) {
    (void)dictionary_id;
    memset(counters, 0, sizeof(counters));
}

static void increment(uint8_t counter) {
    if (counter < COUNTER_STORE_COUNTER_COUNT && counters[counter] < UINT16_MAX)
        ++counters[counter];
}

static void decrement(uint8_t counter) {
    if (counter < COUNTER_STORE_COUNTER_COUNT && counters[counter] > 0)
        --counters[counter];
}

uint16_t ac_statistics_read(uint8_t counter) {
    return counter < COUNTER_STORE_COUNTER_COUNT ? counters[counter] : 0;
}

void ac_statistics_replace_all(const uint16_t* values) {
    memcpy(counters, values, sizeof(counters));
}

void ac_statistics_task(void) {
}

void ac_statistics_flush(void) {
}

bool ac_statistics_are_persistent(void) {
    return false;
}

#endif

//----------------------- Counting

void ac_statistics_count_correction(uint8_t counter) {
    increment(counter);
}

void ac_statistics_count_undo(uint8_t counter) {
    decrement(counter);
    increment(UNDO_COUNTER);
}
