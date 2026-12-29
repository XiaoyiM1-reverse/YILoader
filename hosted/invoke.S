/* Model only. AAPCS guest call on a separate, checked stack. */
.syntax unified
.arm
.section .text.yl_hosted_model_invoke,"ax",%progbits
.global yl_hosted_model_invoke
.type yl_hosted_model_invoke,%function
yl_hosted_model_invoke:
    push {r4-r11, ip, lr}
    mov r4, sp
    mov ip, r0
    mov r0, r1
    mov sp, r2
    blx ip
    mov sp, r4
    pop {r4-r11, ip, pc}
.size yl_hosted_model_invoke, .-yl_hosted_model_invoke
