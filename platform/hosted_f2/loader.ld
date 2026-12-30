ENTRY(_start)
SECTIONS {
  . = 0x015da020;
  .text : { KEEP(*(.yiloader_boot02_entry)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(32); }
  .yldata : { KEEP(*(.yldata .yldata.*)) . = ALIGN(32); }
  . = . + 0x40000000;
  .rw : AT(ADDR(.rw)-0x40000000) {
    LONG(0) . = ALIGN(32); *(.data .data.*) *(.bss .bss.* COMMON) . = ALIGN(32);
  }
  ASSERT(. <= 0x415e3fe0, "host overlaps guest guard")
  .slot 0x415e3fe0 : AT(0x015e3fe0) {
    LONG(0) . = ALIGN(32); guest = .; . += 0x10000; LONG(0) . = ALIGN(32);
  }
  __image_end = . - 0x40000000;
  ASSERT(__image_end <= 0x015ff000, "f2 range")
  /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .note* .ARM.attributes) }
}
