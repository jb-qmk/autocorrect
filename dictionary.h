#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The data is made by tools/compile_dictionary.py, which also describes its format.
typedef struct {
    const uint8_t* trie;
    size_t trie_size;
    const uint8_t* replacements;
    size_t replacements_size;
} ac_dictionary_t;

typedef struct {
    uint32_t dictionary_id;
    uint32_t rule_count;
    uint32_t seed_rule_count;
    uint32_t dictionary_size;
    const char* description;
    const char* json; // all of the above and the layout of the statistics counters
} ac_dictionary_metadata_t;

typedef struct {
    uint8_t backspaces;
    uint8_t suffix_length;
    const uint8_t* suffix;
    uint8_t counter; // the statistics counter of the rule
} ac_match_t;

bool ac_dictionary_match(const ac_dictionary_t* dictionary, const uint8_t* word, size_t word_length, ac_match_t* match);
