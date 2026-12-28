#ifndef YL_LAB2_READER_H
#define YL_LAB2_READER_H
#include "bsp/sd_poll.h"
enum { YL_MISMATCH = 100 };
int yl_lab2_verify(struct sd_card *card, const uint8_t *expected, uint32_t budget);
#endif
