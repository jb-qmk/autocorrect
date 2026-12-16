#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t backspaces;
    uint8_t suffix_length;
    const uint8_t *suffix;
} ac_match_t;

bool ac_dictionary_match(const uint8_t *dictionary, size_t dictionary_size,
                         const uint8_t *word, size_t word_length, ac_match_t *match);
