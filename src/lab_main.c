#include <stdint.h>

/* Single position-independent leaf, no runtime or peripheral dependencies. */
uint32_t lab_main(uint32_t challenge)
{
    return ((challenge << 8) | (challenge >> 24)) ^ 0x59494d31u;
}
