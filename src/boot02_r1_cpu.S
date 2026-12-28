/*
 * BOOT-02 R1 CPU-state primitives.  These are the only instructions that
 * change CPSR.  They are compiled into the self-contained R1 payload and are
 * also called after interrupts are masked; none of them calls the firmware.
 */

        .syntax unified
        .arch   armv5te
        .arm

        .section .text.yl_r1_cpu, "ax", %progbits
        .align  2

        .global yl_r1_read_cpsr
        .type   yl_r1_read_cpsr, %function
yl_r1_read_cpsr:
        mrs     r0, cpsr
        bx      lr
        .size   yl_r1_read_cpsr, . - yl_r1_read_cpsr

        .global yl_r1_mask_irq_fiq
        .type   yl_r1_mask_irq_fiq, %function
/*
 * Return the complete CPSR seen immediately before the write.  Touch only the
 * control byte, preserving the mode while setting both I and F.
 */
yl_r1_mask_irq_fiq:
        mrs     r0, cpsr
        orr     r1, r0, #0xC0
        msr     cpsr_c, r1
        bx      lr
        .size   yl_r1_mask_irq_fiq, . - yl_r1_mask_irq_fiq

        .global yl_r1_restore_cpsr
        .type   yl_r1_restore_cpsr, %function
yl_r1_restore_cpsr:
        msr     cpsr_c, r0
        bx      lr
        .size   yl_r1_restore_cpsr, . - yl_r1_restore_cpsr
