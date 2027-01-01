// How the counters are stored
//
// The storage holds two kinds of pages.
//
// A counter page holds 12 counters. There is one storage page more than counter pages, and a
// counter page is always written to the storage page that holds no current counter page.
// Power lost during that write leaves the previous copy untouched.
//
// A journal page holds a list of changes ("counter 17: +1"). The changes waiting in RAM are
// written as one journal page, whichever counters they belong to. Journal pages are numbered
// in the order of writing (the sequence) and each one overwrites the oldest.
//
// A counter page remembers the sequence of the newest journal page whose changes it includes.
// Reading the storage takes the newest valid copy of every counter page and then applies the
// changes of the journal pages that are newer than that copy.
//
// Before a journal page is overwritten, every counter page that still depends on it is written.
// This is the only moment when counter pages are written.
//
// Every page ends with a checksum. A page torn by a power loss fails the check and is ignored.
// The checksum depends on the owner, so pages of another owner are ignored as well. They are
// erased before the first write, otherwise a return to the earlier owner would find a part of them.

#include "counter_store.h"
#include <stddef.h>
#include <string.h>

enum {
    COUNTERS_PER_PAGE = COUNTER_STORE_COUNTERS_PER_PAGE,
    COUNTER_PAGE_COUNT = COUNTER_STORE_COUNTER_PAGE_COUNT,
    COUNTER_STORAGE_PAGE_COUNT = COUNTER_PAGE_COUNT + 1,
    JOURNAL_PAGE_COUNT = COUNTER_STORE_JOURNAL_PAGE_COUNT,
    JOURNAL_FIRST_STORAGE_PAGE = COUNTER_STORAGE_PAGE_COUNT,
    CHANGES_PER_PAGE = 12,
    NOT_STORED = UINT8_MAX,
    // Neither value occurs in a page filled with 0x00 or with 0xff.
    KIND_COUNTER_PAGE = 'C',
    KIND_JOURNAL_PAGE = 'J',
    ERASED_BYTE = 0,
    CHECKSUM_START = 0xffff,
    CHECKSUM_POLYNOMIAL = 0x1021,
};

typedef struct {
    uint32_t journal_sequence;
    uint8_t counter_page;
    uint8_t kind;
    uint16_t counters[COUNTERS_PER_PAGE];
    uint16_t checksum;
} stored_counter_page_t;

typedef struct {
    uint8_t counter;
    int8_t delta;
} change_t;

typedef struct {
    uint32_t sequence;
    uint8_t change_count;
    uint8_t kind;
    change_t changes[CHANGES_PER_PAGE];
    uint16_t checksum;
} stored_journal_page_t;

enum { CHECKSUM_OFFSET = COUNTER_STORE_PAGE_SIZE - sizeof(uint16_t) };

_Static_assert(sizeof(stored_counter_page_t) == COUNTER_STORE_PAGE_SIZE, "A counter page must fill a storage page");
_Static_assert(sizeof(stored_journal_page_t) == COUNTER_STORE_PAGE_SIZE, "A journal page must fill a storage page");
_Static_assert(offsetof(stored_counter_page_t, checksum) == CHECKSUM_OFFSET, "The checksum must be the last field");
_Static_assert(offsetof(stored_journal_page_t, checksum) == CHECKSUM_OFFSET, "The checksum must be the last field");
_Static_assert(COUNTER_STORE_COUNTER_COUNT >= 1 && COUNTER_STORE_COUNTER_COUNT <= 256, "A counter number must fit in one byte");
_Static_assert(COUNTER_PAGE_COUNT <= 32, "journal_changed_pages has one bit per counter page");
_Static_assert(COUNTER_STORE_FLUSH_THRESHOLD >= 1 && COUNTER_STORE_FLUSH_THRESHOLD <= CHANGES_PER_PAGE, "The waiting changes must fit in one journal page");
_Static_assert(JOURNAL_PAGE_COUNT >= 1, "The journal needs at least one page");
_Static_assert(COUNTER_STORE_PAGE_COUNT <= UINT8_MAX, "A storage page number must fit in one byte");

// The current values: what the storage holds plus the pending changes.
static uint16_t counters[COUNTER_PAGE_COUNT * COUNTERS_PER_PAGE];

// Changes made since the last journal page was written.
static change_t pending_changes[CHANGES_PER_PAGE];
static uint8_t pending_change_count;

// Where the current copy of each counter page is (NOT_STORED: never written)
// and the newest journal page that copy includes.
static uint8_t storage_page_of[COUNTER_PAGE_COUNT];
static uint32_t stored_sequence_of[COUNTER_PAGE_COUNT];

// What each journal page in the storage holds: its sequence (0: nothing valid)
// and one bit for every counter page it changes.
static uint32_t journal_sequence[JOURNAL_PAGE_COUNT];
static uint32_t journal_changed_pages[JOURNAL_PAGE_COUNT];

static uint32_t next_sequence;
// Storage pages that may hold data of another owner; they are erased from the last one down.
static uint8_t pages_to_erase;
static uint16_t checksum_seed;
static bool has_failed;

//----------------------- Checksum

static uint16_t update_checksum(uint16_t checksum, const void* data, size_t size) {
    const uint8_t* bytes = data;
    for (size_t position = 0; position < size; position++) {
        checksum ^= (uint16_t)(bytes[position] << 8);
        for (uint8_t bit = 0; bit < 8; bit++)
            checksum = (checksum & 0x8000) ? (uint16_t)((checksum << 1) ^ CHECKSUM_POLYNOMIAL) : (uint16_t)(checksum << 1);
    }
    return checksum;
}

// Pages of another owner or of another geometry must not pass the check,
// so both are part of every checksum.
static uint16_t calculate_checksum_seed(uint32_t owner_id) {
    const uint32_t identity[] = {owner_id, COUNTER_STORE_COUNTER_COUNT, JOURNAL_PAGE_COUNT};
    return update_checksum(CHECKSUM_START, identity, sizeof(identity));
}

static uint16_t calculate_page_checksum(const void* page) {
    return update_checksum(checksum_seed, page, CHECKSUM_OFFSET);
}

//----------------------- Pages in the storage

// The parameter is wider than a counter number, so that the check compiles for 256 counters too.
static bool is_counter(uint16_t counter) {
    return counter < COUNTER_STORE_COUNTER_COUNT;
}

static uint8_t page_of_counter(uint8_t counter) {
    return counter / COUNTERS_PER_PAGE;
}

static uint8_t journal_page_of_sequence(uint32_t sequence) {
    return sequence % JOURNAL_PAGE_COUNT;
}

static bool read_counter_page(uint8_t storage_page, stored_counter_page_t* page) {
    counter_storage_read_page(storage_page, page);
    return page->checksum == calculate_page_checksum(page) && page->kind == KIND_COUNTER_PAGE && page->counter_page < COUNTER_PAGE_COUNT;
}

static bool read_journal_page(uint8_t journal_page, stored_journal_page_t* page) {
    counter_storage_read_page(JOURNAL_FIRST_STORAGE_PAGE + journal_page, page);
    return page->checksum == calculate_page_checksum(page) && page->kind == KIND_JOURNAL_PAGE && journal_page_of_sequence(page->sequence) == journal_page && page->change_count <= CHANGES_PER_PAGE;
}

static bool write_page(uint8_t storage_page, const void* page) {
    uint8_t written[COUNTER_STORE_PAGE_SIZE];
    counter_storage_write_page(storage_page, page);
    counter_storage_read_page(storage_page, written);
    if (memcmp(written, page, sizeof(written)) != 0)
        has_failed = true;
    return !has_failed;
}

static bool is_counter_storage_page_used(uint8_t storage_page) {
    for (uint8_t counter_page = 0; counter_page < COUNTER_PAGE_COUNT; counter_page++) {
        if (storage_page_of[counter_page] == storage_page)
            return true;
    }
    return false;
}

static uint8_t find_unused_counter_storage_page(void) {
    uint8_t storage_page = 0;
    // Always ends: there is one storage page more than counter pages.
    while (is_counter_storage_page_used(storage_page))
        storage_page++;
    return storage_page;
}

static void write_counter_page(uint8_t counter_page) {
    stored_counter_page_t page = {.journal_sequence = next_sequence - 1, .counter_page = counter_page, .kind = KIND_COUNTER_PAGE};
    memcpy(page.counters, &counters[counter_page * COUNTERS_PER_PAGE], sizeof(page.counters));
    // The pending changes are left out: they are not in the journal yet, and reading the
    // storage after they are would count them twice.
    for (uint8_t position = 0; position < pending_change_count; position++) {
        const change_t change = pending_changes[position];
        if (page_of_counter(change.counter) == counter_page)
            page.counters[change.counter % COUNTERS_PER_PAGE] -= change.delta;
    }
    page.checksum = calculate_page_checksum(&page);

    const uint8_t storage_page = find_unused_counter_storage_page();
    if (!write_page(storage_page, &page))
        return;
    storage_page_of[counter_page] = storage_page;
    stored_sequence_of[counter_page] = page.journal_sequence;
}

static uint32_t list_changed_pages(const change_t* changes, uint8_t change_count) {
    uint32_t changed_pages = 0;
    for (uint8_t position = 0; position < change_count; position++) {
        if (is_counter(changes[position].counter))
            changed_pages |= UINT32_C(1) << page_of_counter(changes[position].counter);
    }
    return changed_pages;
}

static void write_journal_page(void) {
    stored_journal_page_t page = {.sequence = next_sequence, .change_count = pending_change_count, .kind = KIND_JOURNAL_PAGE};
    memcpy(page.changes, pending_changes, pending_change_count * sizeof(change_t));
    page.checksum = calculate_page_checksum(&page);

    const uint8_t journal_page = journal_page_of_sequence(next_sequence);
    if (!write_page(JOURNAL_FIRST_STORAGE_PAGE + journal_page, &page))
        return;
    journal_sequence[journal_page] = next_sequence;
    journal_changed_pages[journal_page] = list_changed_pages(pending_changes, pending_change_count);
    next_sequence++;
    pending_change_count = 0;
}

// Finds a counter page whose stored copy lacks changes of the given journal page.
static bool find_counter_page_depending_on(uint8_t journal_page, uint8_t* counter_page) {
    for (uint8_t page = 0; page < COUNTER_PAGE_COUNT; page++) {
        const bool is_changed = (journal_changed_pages[journal_page] >> page) & 1;
        if (is_changed && stored_sequence_of[page] < journal_sequence[journal_page]) {
            *counter_page = page;
            return true;
        }
    }
    return false;
}

static void erase_next_page(void) {
    uint8_t erased[COUNTER_STORE_PAGE_SIZE];
    memset(erased, ERASED_BYTE, sizeof(erased));
    if (write_page(pages_to_erase - 1, erased))
        pages_to_erase--;
}

// One step of writing the pending changes: a page to erase, or a counter page that depends
// on the journal page about to be overwritten, or, when there is none left, the journal page.
static void write_next_page(void) {
    uint8_t counter_page;
    if (pages_to_erase > 0)
        erase_next_page();
    else if (find_counter_page_depending_on(journal_page_of_sequence(next_sequence), &counter_page))
        write_counter_page(counter_page);
    else
        write_journal_page();
}

//----------------------- Reading the storage

static bool add_to_counter(uint8_t counter, int8_t delta) {
    const int32_t value = (int32_t)counters[counter] + delta;
    if (value < 0 || value > UINT16_MAX)
        return false;
    counters[counter] = (uint16_t)value;
    return true;
}

static void load_counter_pages(void) {
    for (uint8_t storage_page = 0; storage_page < COUNTER_STORAGE_PAGE_COUNT; storage_page++) {
        stored_counter_page_t page;
        if (!read_counter_page(storage_page, &page))
            continue;
        const bool is_first_copy = storage_page_of[page.counter_page] == NOT_STORED;
        if (!is_first_copy && page.journal_sequence <= stored_sequence_of[page.counter_page])
            continue;
        storage_page_of[page.counter_page] = storage_page;
        stored_sequence_of[page.counter_page] = page.journal_sequence;
        memcpy(&counters[page.counter_page * COUNTERS_PER_PAGE], page.counters, sizeof(page.counters));
    }
}

static uint32_t find_newest_sequence(void) {
    uint32_t newest = 0;
    for (uint8_t journal_page = 0; journal_page < JOURNAL_PAGE_COUNT; journal_page++) {
        stored_journal_page_t page;
        if (read_journal_page(journal_page, &page) && page.sequence > newest)
            newest = page.sequence;
    }
    for (uint8_t counter_page = 0; counter_page < COUNTER_PAGE_COUNT; counter_page++) {
        if (stored_sequence_of[counter_page] > newest)
            newest = stored_sequence_of[counter_page];
    }
    return newest;
}

static void apply_journal_page(const stored_journal_page_t* page) {
    for (uint8_t position = 0; position < page->change_count; position++) {
        const change_t change = page->changes[position];
        if (is_counter(change.counter) && page->sequence > stored_sequence_of[page_of_counter(change.counter)])
            add_to_counter(change.counter, change.delta);
    }
}

// Applies the journal pages from the oldest to the newest.
static void apply_journal(uint32_t newest_sequence) {
    const uint32_t oldest_sequence = newest_sequence >= JOURNAL_PAGE_COUNT ? newest_sequence - JOURNAL_PAGE_COUNT + 1 : 1;
    for (uint32_t sequence = oldest_sequence; sequence <= newest_sequence; sequence++) {
        const uint8_t journal_page = journal_page_of_sequence(sequence);
        stored_journal_page_t page;
        if (!read_journal_page(journal_page, &page) || page.sequence != sequence)
            continue;
        journal_sequence[journal_page] = sequence;
        journal_changed_pages[journal_page] = list_changed_pages(page.changes, page.change_count);
        apply_journal_page(&page);
    }
}

static bool holds_no_page_of_this_owner(uint32_t newest_sequence) {
    for (uint8_t counter_page = 0; counter_page < COUNTER_PAGE_COUNT; counter_page++) {
        if (storage_page_of[counter_page] != NOT_STORED)
            return false;
    }
    return newest_sequence == 0;
}

//----------------------- Interface

static void forget_everything(void) {
    memset(counters, 0, sizeof(counters));
    memset(storage_page_of, NOT_STORED, sizeof(storage_page_of));
    memset(stored_sequence_of, 0, sizeof(stored_sequence_of));
    memset(journal_sequence, 0, sizeof(journal_sequence));
    memset(journal_changed_pages, 0, sizeof(journal_changed_pages));
    pending_change_count = 0;
    next_sequence = 1;
    pages_to_erase = 0;
    has_failed = false;
}

void counter_store_init(uint32_t owner_id) {
    forget_everything();
    checksum_seed = calculate_checksum_seed(owner_id);

    load_counter_pages();
    const uint32_t newest_sequence = find_newest_sequence();
    apply_journal(newest_sequence);
    next_sequence = newest_sequence + 1;
    pages_to_erase = holds_no_page_of_this_owner(newest_sequence) ? COUNTER_STORE_PAGE_COUNT : 0;
}

static void change_counter(uint8_t counter, int8_t delta) {
    if (!is_counter(counter))
        return;
    if (pending_change_count == CHANGES_PER_PAGE)
        counter_store_flush();
    if (!add_to_counter(counter, delta) || has_failed)
        return;
    pending_changes[pending_change_count++] = (change_t){.counter = counter, .delta = delta};
}

void counter_store_increment(uint8_t counter) {
    change_counter(counter, 1);
}

void counter_store_decrement(uint8_t counter) {
    change_counter(counter, -1);
}

uint16_t counter_store_read(uint8_t counter) {
    return is_counter(counter) ? counters[counter] : 0;
}

void counter_store_replace_all(const uint16_t* values) {
    forget_everything();
    memcpy(counters, values, COUNTER_STORE_COUNTER_COUNT * sizeof(counters[0]));

    pages_to_erase = COUNTER_STORE_PAGE_COUNT;
    while (!has_failed && pages_to_erase > 0)
        erase_next_page();
    for (uint8_t counter_page = 0; !has_failed && counter_page < COUNTER_PAGE_COUNT; counter_page++)
        write_counter_page(counter_page);
}

void counter_store_task(void) {
    if (!has_failed && pending_change_count >= COUNTER_STORE_FLUSH_THRESHOLD)
        write_next_page();
}

void counter_store_flush(void) {
    while (!has_failed && pending_change_count > 0)
        write_next_page();
}

bool counter_store_has_failed(void) {
    return has_failed;
}
