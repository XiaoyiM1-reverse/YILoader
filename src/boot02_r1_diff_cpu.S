.syntax unified
.cpu arm926ej-s
.arm
.text
.align 2
.global yl_diff_read_cpsr
.type yl_diff_read_cpsr, %function
yl_diff_read_cpsr:
    mrs r0, cpsr
    bx lr
.size yl_diff_read_cpsr, .-yl_diff_read_cpsr

.align 2
.global yl_diff_busy
.type yl_diff_busy, %function
yl_diff_busy:
    stmdb sp!, {r4, lr}
    mov r1, #0
1:
    cmp r1, r0
    bcs 2f
    add r1, r1, #1
    str r1, [sp]
    ldr r1, [sp]
    b 1b
2:
    ldmia sp!, {r4, pc}
.size yl_diff_busy, .-yl_diff_busy
