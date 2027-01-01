#pragma once
#include "dictionary.h"

#define AC_STATISTICS_COUNTER_COUNT 74

static const ac_dictionary_metadata_t ac_dictionary_metadata = {
    .dictionary_id = 0xbc864b78,
    .rule_count = 35,
    .seed_rule_count = 10,
    .dictionary_size = 610,
    .description = "Sample PL/EN",
    .json = "{\"dictionary_id\":\"0xbc864b78\",\"rule_count\":35,\"seed_rule_count\":10,\"dictionary_size\":610,\"description\":\"Sample PL/EN\",\"layout\":{\"seed_files\":[\"seed_pl.tsv\",\"seed_en.tsv\"],\"seed_kinds\":[\"extend\",\"miss\",\"shift\",\"swap\"],\"ranked_kinds\":[\"drop\",\"extend\",\"miss\",\"strip\",\"swap\"],\"slice_size\":2,\"slice_count\":13}}",
};
