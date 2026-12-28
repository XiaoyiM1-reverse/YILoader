#ifndef LAB2C_F2_TIMER_H
#define LAB2C_F2_TIMER_H

#include <stdint.h>

/* Short, read-only delay using the running 3.2-f2 channel 5 counter. */
uint32_t lc_f2_wait_us(uint32_t us);

#endif
