#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Both arrays are made by tools/compile_dictionary.py, which also describes their format.
typedef struct {
    const uint8_t* trie;
    size_t trie_size;
    const uint8_t* replacements;
    size_t replacements_size;
} ac_dictionary_t;

typedef struct {
    uint8_t backspaces;
    uint8_t suffix_length;
    const uint8_t* suffix;
} ac_match_t;

bool ac_dictionary_match(const ac_dictionary_t* dictionary, const uint8_t* word, size_t word_length, ac_match_t* match);
