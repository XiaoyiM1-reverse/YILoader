#ifndef LAB2C_DIAG_H
#define LAB2C_DIAG_H
#include <stdint.h>
enum { D_ARM=1, D_WORKER, D_HANDOFF, D_PREPARE, D_OPEN, D_MBR, D_REF,
       D_ZERO, D_WRITE, D_READBACK, D_FINISH, D_TONE_DONE, D_WAIT_IDLE };
#ifdef LC_DIAG
void lc_diag(uint32_t stage, uint32_t index, uint32_t result);
#else
static inline void lc_diag(uint32_t stage, uint32_t index, uint32_t result)
{ (void)stage; (void)index; (void)result; }
#endif
#endif
