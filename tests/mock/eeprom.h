#pragma once
#include <stddef.h>
#define TOTAL_EEPROM_BYTE_COUNT 2048
void eeprom_read_block(void* data, const void* address, size_t length);
void eeprom_write_block(const void* data, void* address, size_t length);
