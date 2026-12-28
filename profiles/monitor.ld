/* Offline L0 Monitor layout. The external 32-byte PLUS header is NOT emitted.
 * Every reservation is file-backed; never infer a zero-init pass by f2. */
OUTPUT_ARCH(arm)
ENTRY(_start)
PHDRS {
  code PT_LOAD FLAGS(5);
  state PT_LOAD FLAGS(6);
  stack_lo PT_LOAD FLAGS(6);
  stack PT_LOAD FLAGS(6);
  stack_hi PT_LOAD FLAGS(6);
  slot_lo PT_LOAD FLAGS(6);
  slot PT_LOAD FLAGS(6);
  slot_hi PT_LOAD FLAGS(6);
}
__plus = 0x015da000;
__uncached = 0x40000000;
__slot_p = 0x015e2000;
SECTIONS {
  . = __plus + 32;
  .text : {
    KEEP(*(.monitor.entry)) *(.text .text.*) *(.rodata .rodata.*)
    . = ALIGN(32);
  } :code
  ASSERT(_start == __plus + 32, "entry must follow header")
  . = . + __uncached;
  .rw : AT(ADDR(.rw) - __uncached) {
    LONG(0) . = ALIGN(32);
    *(.data .data.*) *(.bss .bss.* COMMON)
    __state_end = .;
    /* Charge unused space up to fixed stack and slot addresses. */
    . = ABSOLUTE(__slot_p + __uncached - 8192 - 3 * 32);
  } :state
  .stack_lo : AT(ADDR(.stack_lo) - __uncached) {
    LONG(0xa5a5a5a5) . += 28;
  } :stack_lo =0xa5a5a5a5
  .stack : AT(ADDR(.stack) - __uncached) {
    __stack_start = .; LONG(0) . += 8192 - 4; __stack_end = .;
  } :stack
  .stack_hi : AT(ADDR(.stack_hi) - __uncached) {
    LONG(0xa5a5a5a5) . += 28;
  } :stack_hi =0xa5a5a5a5
  .slot_lo : AT(ADDR(.slot_lo) - __uncached) {
    LONG(0xa5a5a5a5) . += 28;
  } :slot_lo =0xa5a5a5a5
  .slot : AT(ADDR(.slot) - __uncached) {
    __isolated_start = .; LONG(0) . += 20480 - 4; __isolated_end = .;
  } :slot
  .slot_hi : AT(ADDR(.slot_hi) - __uncached) {
    LONG(0xa5a5a5a5) . += 28;
  } :slot_hi =0xa5a5a5a5
  __image_end = . - __uncached;
  ASSERT(__isolated_start == __slot_p + __uncached, "slot moved")
  ASSERT(__image_end <= __plus + 77488, "L0 package too large")
  /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .note* .ARM.attributes) }
}
