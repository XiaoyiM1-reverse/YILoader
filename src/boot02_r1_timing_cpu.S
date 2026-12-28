/* R1D: read-only CPSR access, one fixed-address stack-backed busy loop. */
.syntax unified
.arch armv5te
.arm
.section .text.yl_timing_read_cpsr, "ax", %progbits
.align 2
.global yl_timing_read_cpsr
.type yl_timing_read_cpsr, %function
yl_timing_read_cpsr:
    mrs r0, cpsr
    bx lr
.size yl_timing_read_cpsr, . - yl_timing_read_cpsr
.section .text.yl_timing_busy, "ax", %progbits
.align 2
.global yl_timing_busy
.type yl_timing_busy, %function
yl_timing_busy:
    sub sp, sp, #8
    mov r1, #0
    str r1, [sp]
1:
    ldr r1, [sp]
    cmp r1, r0
    bhs 2f
    add r1, r1, #1
    str r1, [sp]
    b 1b
2:
    add sp, sp, #8
    bx lr
.size yl_timing_busy, . - yl_timing_busy
.section .note.GNU-stack, "", %progbits
