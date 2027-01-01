#pragma once

#include <stdbool.h>
#include <stdint.h>

// To be called from raw_hid_receive(). Returns true for reports addressed to this module.
bool ac_statistics_raw_hid_receive(uint8_t* data, uint8_t length);
