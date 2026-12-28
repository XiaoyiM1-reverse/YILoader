.syntax unified
.arm
.text
.global sdk_enter
.type sdk_enter,%function
/* r0: report, r1: stack top, r2: scratch BSS, r3: data load image */
sdk_enter:
    push {r4-r6,lr}
    mov r4,sp
    mov r5,r0
    str r4,[r5,#16]
    mov sp,r1
    str sp,[r5,#20]
    mov r6,#0
    mov r1,#16
1:  str r6,[r2],#4
    subs r1,r1,#1
    bne 1b
    ldm r3,{r0,r1}
    stm r2,{r0,r1}
    mov r0,r5
    bl main
    mov sp,r4
    str sp,[r5,#24]
    pop {r4-r6,pc}
.size sdk_enter,.-sdk_enter
