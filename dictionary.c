#include "dictionary.h"

bool ac_dictionary_match(const uint8_t *dictionary, size_t dictionary_size,
                         const uint8_t *word, size_t word_length, ac_match_t *match) {
    size_t offset = 0;
    size_t remaining = word_length;

    if (!word_length) {
        return false;
    }

    while (offset < dictionary_size) {
        const uint8_t header = dictionary[offset++];
        const size_t count = header & 0x3f;

        if (header & 0x80) {
            if (dictionary_size - offset < 2) {
                return false;
            }
            const uint8_t backspaces = dictionary[offset++];
            const uint8_t suffix_length = dictionary[offset++];
            if (dictionary_size - offset < suffix_length) {
                return false;
            }
            if (!remaining) {
                if (backspaces > word_length) {
                    return false;
                }
                *match = (ac_match_t){backspaces, suffix_length, dictionary + offset};
                return true;
            }
            offset += suffix_length;
        } else if (!remaining) {
            return false;
        }

        if (!count) {
            return false;
        }

        if (header & 0x40) {
            if (remaining < count || dictionary_size - offset < count) {
                return false;
            }
            for (size_t i = 0; i < count; ++i) {
                if (word[--remaining] != dictionary[offset++]) {
                    return false;
                }
            }
        } else {
            if (dictionary_size - offset < count * 3) {
                return false;
            }
            const uint8_t symbol = word[--remaining];
            bool found = false;
            for (size_t i = 0; i < count; ++i, offset += 3) {
                const uint32_t entry = (uint32_t)dictionary[offset] |
                                       ((uint32_t)dictionary[offset + 1] << 8) |
                                       ((uint32_t)dictionary[offset + 2] << 16);
                if ((entry & 0x3f) == symbol) {
                    const size_t target = entry >> 6;
                    if (target <= offset || target >= dictionary_size) {
                        return false;
                    }
                    offset = target;
                    found = true;
                    break;
                }
            }
            if (!found) {
                return false;
            }
        }
    }
    return false;
}
