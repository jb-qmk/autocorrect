// A storage for counter_store that can lose power in the middle of a write.
#include "counter_store.h"
#include <string.h>

enum {
    NO_PAGE = -1,
    NEVER = -1,
};

// What the page being written holds after the power loss.
typedef enum {
    TORN_UNCHANGED,
    TORN_COMPLETE,
    TORN_PARTIAL,
    TORN_FILLED,
    TORN_BITS_CLEARED,
    TORN_BITS_SET,
    TORN_GARBAGE,
} torn_page_t;

static uint8_t storage[COUNTER_STORE_PAGE_COUNT][COUNTER_STORE_PAGE_SIZE];
static unsigned long write_count[COUNTER_STORE_PAGE_COUNT];
static bool power_is_off;
static long writes_before_power_loss = NEVER;
static torn_page_t torn_page;
static uint8_t torn_parameter;
static uint8_t garbage[COUNTER_STORE_PAGE_SIZE];
static int broken_page = NO_PAGE;

static void tear_page(uint8_t* stored, const uint8_t* written) {
    for (size_t position = 0; position < COUNTER_STORE_PAGE_SIZE; position++) {
        switch (torn_page) {
            case TORN_UNCHANGED:
                break;
            case TORN_COMPLETE:
                stored[position] = written[position];
                break;
            case TORN_PARTIAL:
                if (position < torn_parameter)
                    stored[position] = written[position];
                break;
            case TORN_FILLED:
                stored[position] = torn_parameter;
                break;
            case TORN_BITS_CLEARED:
                stored[position] &= written[position];
                break;
            case TORN_BITS_SET:
                stored[position] |= written[position];
                break;
            case TORN_GARBAGE:
                stored[position] = garbage[position];
                break;
        }
    }
}

void counter_storage_read_page(uint8_t page, void* data) {
    memcpy(data, storage[page], COUNTER_STORE_PAGE_SIZE);
}

void counter_storage_write_page(uint8_t page, const void* data) {
    if (power_is_off)
        return;
    if (writes_before_power_loss == 0) {
        power_is_off = true;
        tear_page(storage[page], data);
        return;
    }
    if (writes_before_power_loss > 0)
        writes_before_power_loss--;
    write_count[page]++;
    if (page != broken_page)
        memcpy(storage[page], data, COUNTER_STORE_PAGE_SIZE);
}

void mock_set_storage(const uint8_t* content) {
    memcpy(storage, content, sizeof(storage));
}

void mock_get_storage(uint8_t* content) {
    memcpy(content, storage, sizeof(storage));
}

void mock_power_on(void) {
    power_is_off = false;
    writes_before_power_loss = NEVER;
}

void mock_lose_power(long writes_before, int torn, uint8_t parameter, const uint8_t* garbage_page) {
    writes_before_power_loss = writes_before;
    torn_page = (torn_page_t)torn;
    torn_parameter = parameter;
    memcpy(garbage, garbage_page, sizeof(garbage));
}

bool mock_power_is_off(void) {
    return power_is_off;
}

void mock_break_page(int page) {
    broken_page = page;
}

void mock_clear_write_counts(void) {
    memset(write_count, 0, sizeof(write_count));
}

unsigned long mock_page_write_count(uint8_t page) {
    return write_count[page];
}

void mock_call_task(int times) {
    for (int call = 0; call < times; call++)
        counter_store_task();
}

int mock_page_count(void) {
    return COUNTER_STORE_PAGE_COUNT;
}

int mock_counter_count(void) {
    return COUNTER_STORE_COUNTER_COUNT;
}

int mock_flush_threshold(void) {
    return COUNTER_STORE_FLUSH_THRESHOLD;
}

int mock_counter_page_count(void) {
    return COUNTER_STORE_COUNTER_PAGE_COUNT;
}

int mock_journal_page_count(void) {
    return COUNTER_STORE_JOURNAL_PAGE_COUNT;
}
