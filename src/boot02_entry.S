/*
 * BOOT-02 R0 entry for the existing 3.2-f2 M1PLUS loader.
 *
 * plus_load has already copied the file to 0x415DA000, dropped/cleaned the
 * relevant data cache and flushed the instruction cache. It calls the cached
 * high alias in header word 4. We:
 *   1. save our CPSR before calling anything (r0 carries it to C);
 *   2. drop stale low-alias data-cache lines through the route1-validated
 *      official routine;
 *   3. tail-branch to C in the low view (valid for instruction fetch), with
 *      LR still the return address to plus_load. C must not write data via
 *      that view; the probe uses the 0x4 uncached alias for its snapshot.
 *
 * The borrowed dcache_drop call is host-entry glue, not YILoader policy.
 * YILoader will own its cache operations when it takes over.
 */

        .syntax unified
        .arch   armv5te
        .arm

        .equ    LOW_IMAGE,   0x015DA000
        .equ    DCACHE_DROP, 0x00002CE8

        .section .yiloader_boot02_entry, "ax", %progbits
        .align  2
        .global _start
        .type   _start, %function

_start:
        push    {r4, lr}
        mrs     r4, cpsr
        ldr     r0, =LOW_IMAGE
        ldr     r1, =__image_end - 1
        ldr     r3, =DCACHE_DROP
        blx     r3
        mov     r0, r4
        pop     {r4, lr}
        ldr     r2, =yl_entry
        bx      r2
        .ltorg

        .size   _start, . - _start
