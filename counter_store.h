// Counters that survive power loss, kept in a small page-oriented storage such as an EEPROM.
// See counter_store.c for the way they are stored.
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifndef COUNTER_STORE_COUNTER_COUNT
#    define COUNTER_STORE_COUNTER_COUNT 128
#endif

// A change is written to the storage when this many changes wait in RAM. Power lost
// during that write loses these changes, power lost at any other moment loses fewer.
#ifndef COUNTER_STORE_FLUSH_THRESHOLD
#    define COUNTER_STORE_FLUSH_THRESHOLD 8
#endif

// More journal pages: fewer writes of each storage page, more storage used.
#ifndef COUNTER_STORE_JOURNAL_PAGE_COUNT
#    define COUNTER_STORE_JOURNAL_PAGE_COUNT 16
#endif

#define COUNTER_STORE_PAGE_SIZE 32
#define COUNTER_STORE_COUNTERS_PER_PAGE 12
#define COUNTER_STORE_COUNTER_PAGE_COUNT ((COUNTER_STORE_COUNTER_COUNT + COUNTER_STORE_COUNTERS_PER_PAGE - 1) / COUNTER_STORE_COUNTERS_PER_PAGE)
// One storage page more than counter pages: a counter page is never overwritten in place.
#define COUNTER_STORE_PAGE_COUNT (COUNTER_STORE_COUNTER_PAGE_COUNT + 1 + COUNTER_STORE_JOURNAL_PAGE_COUNT)
#define COUNTER_STORE_SIZE (COUNTER_STORE_PAGE_COUNT * COUNTER_STORE_PAGE_SIZE)

// Reads the counters from the storage. Pages written with another owner_id are ignored,
// so a new owner_id starts with every counter at zero. Writes nothing.
// The first write of a new owner erases the whole storage, one page per step.
void counter_store_init(uint32_t owner_id);

// Both change RAM only. A counter stays at 65535 when incremented and at 0 when decremented.
void counter_store_increment(uint8_t counter);
void counter_store_decrement(uint8_t counter);

uint16_t counter_store_read(uint8_t counter);

// Sets all COUNTER_STORE_COUNTER_COUNT counters and writes them now, over an erased storage.
// Power lost before it returns leaves some of them at zero.
void counter_store_replace_all(const uint16_t* values);

// To be called repeatedly, for example from housekeeping_task. Writes at most one page per call,
// and only when COUNTER_STORE_FLUSH_THRESHOLD changes wait in RAM.
void counter_store_task(void);

// Writes every waiting change now. Usually one page, at most COUNTER_STORE_COUNTER_PAGE_COUNT + 1,
// and COUNTER_STORE_PAGE_COUNT more for the first write of a new owner.
void counter_store_flush(void);

// True after a page read back from the storage differed from the page written.
// From then on nothing is written until the next counter_store_init; the counters keep working in RAM.
bool counter_store_has_failed(void);

// The storage: COUNTER_STORE_PAGE_COUNT pages of COUNTER_STORE_PAGE_SIZE bytes, provided by the code
// that uses the counter store. One page should be what the storage device writes in one operation.
void counter_storage_read_page(uint8_t page, void* data);
void counter_storage_write_page(uint8_t page, const void* data);
