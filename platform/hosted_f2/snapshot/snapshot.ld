OUTPUT_ARCH(arm)
ENTRY(_start)
__stack_top = 0x415f4000;
__stack_guard = __stack_top - 8224;
SECTIONS {
 .host 0x015da020 : {
  KEEP(*(.yiloader_boot02_entry)) *(.host_call)
  *lab2d_storage*(.text* .rodata*) *snapshot.o(.text* .rodata*)
  *-ff.o(.text* .rodata*) *sd_poll*(.text* .rodata*)
  *blockdev*(.text* .rodata*) *diskio*(.text* .rodata*)
  . = ALIGN(32); *(.yldata.*) . = ALIGN(32);
 }
 . = . + 0x40000000;
 .sd : AT(ADDR(.sd)-0x40000000) {
  *snapshot.o(.data* .bss*) *-ff.o(.data* .bss*) *diskio*(.data* .bss*)
  LONG(0) . = ALIGN(32);
 }
 ASSERT(. <= 0x415e3fe0, "SD overlaps debug")
 .text 0x015e4000 : AT(0x015e4000) { *(.text .text.* .rodata .rodata.*) . = ALIGN(4); }
 ASSERT(. <= 0x015ee000, "RX overflow")
 .data 0x415ee000 : AT(0x015ee000) { *(.data .data.*) . = ALIGN(4); }
 .bss (NOLOAD) : { __bss_start__ = .; *(.bss .bss.* COMMON) . = ALIGN(4); __bss_end__ = .; }
 ASSERT(. <= __stack_guard, "RW overflow")
 .tail __stack_top : AT(0x015f4000) { LONG(0) . = ALIGN(32); }
 __image_end = . - 0x40000000;
 /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .note* .ARM.attributes) }
}
