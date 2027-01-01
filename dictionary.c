#include "dictionary.h"

enum {
    NODE_IS_TERMINAL = 0x80,
    NODE_IS_RUN = 0x40,
    NODE_COUNT_MASK = 0x3f,

    REFERENCE_IS_LONG = 0x80,
    REFERENCE_HIGH_OFFSET_BIT = 0x40,
    REFERENCE_BACKSPACES_MASK = 0x3f,

    CHILD_SIZE = 3,
    CHILD_SYMBOL_BITS = 6,
    CHILD_SYMBOL_MASK = 0x3f,
};

static size_t reference_size(uint8_t first_byte) {
    return first_byte & REFERENCE_IS_LONG ? 4 : 3;
}

static size_t replacement_offset(const uint8_t* reference) {
    const size_t high_bit = reference[0] & REFERENCE_HIGH_OFFSET_BIT ? 1 : 0;
    if (reference[0] & REFERENCE_IS_LONG)
        return high_bit << 16 | (size_t)reference[2] << 8 | reference[1];
    return high_bit << 8 | reference[1];
}

static bool read_match(const ac_dictionary_t* dictionary, const uint8_t* reference, size_t word_length, ac_match_t* match) {
    const uint8_t backspaces = reference[0] & REFERENCE_BACKSPACES_MASK;
    const size_t offset = replacement_offset(reference);
    if (backspaces > word_length || offset >= dictionary->replacements_size)
        return false;

    const uint8_t suffix_length = dictionary->replacements[offset];
    const size_t suffix_offset = offset + 1;
    if (dictionary->replacements_size - suffix_offset < suffix_length)
        return false;

    *match = (ac_match_t){
        .backspaces = backspaces,
        .suffix_length = suffix_length,
        .suffix = dictionary->replacements + suffix_offset,
        .counter = reference[reference_size(reference[0]) - 1],
    };
    return true;
}

bool ac_dictionary_match(const ac_dictionary_t* dictionary, const uint8_t* word, size_t word_length, ac_match_t* match) {
    const uint8_t* const trie = dictionary->trie;
    const size_t trie_size = dictionary->trie_size;
    size_t offset = 0;
    size_t remaining = word_length;

    if (!word_length)
        return false;

    while (offset < trie_size) {
        const uint8_t header = trie[offset++];
        const size_t count = header & NODE_COUNT_MASK;

        if (header & NODE_IS_TERMINAL) {
            if (offset >= trie_size || trie_size - offset < reference_size(trie[offset]))
                return false;
            if (!remaining)
                return read_match(dictionary, trie + offset, word_length, match);
            offset += reference_size(trie[offset]);
        } else if (!remaining) {
            return false;
        }

        if (!count)
            return false;

        if (header & NODE_IS_RUN) {
            if (remaining < count || trie_size - offset < count)
                return false;
            for (size_t i = 0; i < count; ++i)
                if (word[--remaining] != trie[offset++])
                    return false;
        } else {
            if (trie_size - offset < count * CHILD_SIZE)
                return false;
            const uint8_t symbol = word[--remaining];
            bool found = false;
            for (size_t i = 0; i < count; ++i, offset += CHILD_SIZE) {
                const uint32_t child = (uint32_t)trie[offset] | ((uint32_t)trie[offset + 1] << 8) | ((uint32_t)trie[offset + 2] << 16);
                if ((child & CHILD_SYMBOL_MASK) == symbol) {
                    const size_t target = child >> CHILD_SYMBOL_BITS;
                    if (target <= offset || target >= trie_size)
                        return false;
                    offset = target;
                    found = true;
                    break;
                }
            }
            if (!found)
                return false;
        }
    }
    return false;
}
