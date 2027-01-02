// Protocol of tools/correction_statistics.py. Every request gets one response with the same command.
//
//   bytes 0-3   "ACS1"
//   byte  4     command
//   byte  5     status, 0 in requests
//   bytes 6-31  payload, numbers are little-endian
//
//   command           request payload                          response payload
//   DESCRIBE          -                                        dictionary id: 4, JSON length: 2, counters: 2, persistent: 1
//   READ_JSON         offset: 2                                26 characters, zeros after the end
//   READ_COUNTERS     first counter: 2                         13 counters, zeros after the last one
//   RESTORE_BEGIN     dictionary id: 4                         -
//   RESTORE_COUNTERS  first counter: 2, how many: 2, 11 x 2    -
//   RESTORE_COMMIT    -                                        -
//
// The restored counters are collected in RAM, in order, and replace the current ones only at the commit.

#include "statistics_raw_hid.h"
#include "autocorrect.h"
#include "correction_statistics.h"
#include "counter_store.h"
#include "quantum.h"
#include "raw_hid.h"
#include <string.h>

#if defined(CONSOLE_ENABLE) && defined(AC_DEBUG)
#    define debug_log(format, ...) dprintf("autocorrect: " format "\n", ##__VA_ARGS__)
#else
#    define debug_log(format, ...) \
        do {                         \
        } while (0)
#endif

#if defined(CONSOLE_ENABLE)
#    define debug_warning(format, ...) dprintf("autocorrect: warning: " format "\n", ##__VA_ARGS__)
#else
#    define debug_warning(format, ...) \
        do {                             \
        } while (0)
#endif

enum {
    REPORT_SIZE = 32,
    PROTOCOL_ID_SIZE = 4,
    PAYLOAD_SIZE = REPORT_SIZE - PROTOCOL_ID_SIZE - 2,
    COUNTERS_PER_RESPONSE = PAYLOAD_SIZE / 2,
    RESTORED_COUNTERS_OFFSET = 4,
    COUNTERS_PER_REQUEST = (PAYLOAD_SIZE - RESTORED_COUNTERS_OFFSET) / 2,
};

static const char PROTOCOL_ID[PROTOCOL_ID_SIZE] = {'A', 'C', 'S', '1'};

enum {
    COMMAND_DESCRIBE = 1,
    COMMAND_READ_JSON,
    COMMAND_READ_COUNTERS,
    COMMAND_RESTORE_BEGIN,
    COMMAND_RESTORE_COUNTERS,
    COMMAND_RESTORE_COMMIT,
};

typedef enum {
    STATUS_OK,
    STATUS_UNKNOWN_COMMAND,
    STATUS_OTHER_DICTIONARY,
    STATUS_OUT_OF_ORDER,
    STATUS_WRITE_FAILED,
} status_t;

typedef struct {
    char protocol_id[PROTOCOL_ID_SIZE];
    uint8_t command;
    uint8_t status;
    uint8_t payload[PAYLOAD_SIZE];
} report_t;

_Static_assert(sizeof(report_t) == REPORT_SIZE, "The report must have no padding");

static uint16_t restored_counters[COUNTER_STORE_COUNTER_COUNT];
static uint16_t restored_count;
static bool restoring;

static uint16_t read_uint16(const uint8_t* bytes) {
    return bytes[0] | bytes[1] << 8;
}

static uint32_t read_uint32(const uint8_t* bytes) {
    return read_uint16(bytes) | (uint32_t)read_uint16(bytes + 2) << 16;
}

static void write_uint16(uint8_t* bytes, uint16_t value) {
    bytes[0] = value & 0xff;
    bytes[1] = value >> 8;
}

static void write_uint32(uint8_t* bytes, uint32_t value) {
    write_uint16(bytes, value & 0xffff);
    write_uint16(bytes + 2, value >> 16);
}

static status_t describe(uint8_t* response) {
    write_uint32(response, ac_get_dictionary_id());
    write_uint16(response + 4, strlen(ac_get_dictionary_json()));
    write_uint16(response + 6, ac_get_statistics_counter_count());
    response[8] = ac_statistics_are_persistent();
    return STATUS_OK;
}

static status_t read_json(const uint8_t* request, uint8_t* response) {
    const char* json = ac_get_dictionary_json();
    const size_t length = strlen(json);
    const size_t offset = read_uint16(request);
    if (offset < length)
        memcpy(response, json + offset, length - offset < PAYLOAD_SIZE ? length - offset : PAYLOAD_SIZE);
    return STATUS_OK;
}

static status_t read_counters(const uint8_t* request, uint8_t* response) {
    const uint32_t first = read_uint16(request);
    for (uint8_t i = 0; i < COUNTERS_PER_RESPONSE && first + i < ac_get_statistics_counter_count(); ++i)
        write_uint16(response + 2 * i, ac_statistics_read(first + i));
    return STATUS_OK;
}

static status_t restore_begin(const uint8_t* request) {
    restoring = read_uint32(request) == ac_get_dictionary_id();
    restored_count = 0;
    memset(restored_counters, 0, sizeof(restored_counters));
    return restoring ? STATUS_OK : STATUS_OTHER_DICTIONARY;
}

static status_t restore_counters(const uint8_t* request) {
    const uint16_t first = read_uint16(request);
    const uint16_t count = read_uint16(request + 2);
    if (!restoring || first != restored_count || count > COUNTERS_PER_REQUEST || count > ac_get_statistics_counter_count() - restored_count)
        return STATUS_OUT_OF_ORDER;
    for (uint8_t i = 0; i < count; ++i)
        restored_counters[restored_count++] = read_uint16(request + RESTORED_COUNTERS_OFFSET + 2 * i);
    return STATUS_OK;
}

static status_t restore_commit(void) {
    if (!restoring || restored_count != ac_get_statistics_counter_count())
        return STATUS_OUT_OF_ORDER;
    restoring = false;
    const bool was_persistent = ac_statistics_are_persistent();
    ac_statistics_replace_all(restored_counters);
    debug_log("statistics restored");
    return was_persistent && !ac_statistics_are_persistent() ? STATUS_WRITE_FAILED : STATUS_OK;
}

static status_t execute(const report_t* request, uint8_t* response) {
    switch (request->command) {
        case COMMAND_DESCRIBE:
            return describe(response);
        case COMMAND_READ_JSON:
            return read_json(request->payload, response);
        case COMMAND_READ_COUNTERS:
            return read_counters(request->payload, response);
        case COMMAND_RESTORE_BEGIN:
            return restore_begin(request->payload);
        case COMMAND_RESTORE_COUNTERS:
            return restore_counters(request->payload);
        case COMMAND_RESTORE_COMMIT:
            return restore_commit();
        default:
            return STATUS_UNKNOWN_COMMAND;
    }
}

bool ac_statistics_raw_hid_receive(uint8_t* data, uint8_t length) {
    if (length != REPORT_SIZE || memcmp(data, PROTOCOL_ID, PROTOCOL_ID_SIZE) != 0)
        return false;

    report_t request;
    memcpy(&request, data, sizeof(request));
    report_t response = {.command = request.command};
    memcpy(response.protocol_id, PROTOCOL_ID, PROTOCOL_ID_SIZE);
    response.status = execute(&request, response.payload);
    if (response.status != STATUS_OK)
        debug_warning("statistics command %u failed, status %u", request.command, response.status);
    raw_hid_send((uint8_t*)&response, sizeof(response));
    return true;
}
