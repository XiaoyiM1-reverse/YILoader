#pragma once
#include <stdint.h>
#include <stddef.h>
/* Single foreground owner. Provide 140 bytes, drain response before next input. */
size_t yl_stream_byte(uint8_t byte, uint8_t *out);
void yl_stream_reset(void);
