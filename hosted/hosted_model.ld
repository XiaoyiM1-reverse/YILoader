/* Emulator address map only. This is neither a boot image nor a camera layout. */
ENTRY(yl_hosted_model_run)
PHDRS {
  text PT_LOAD FLAGS(5);
  data PT_LOAD FLAGS(6);
}
SECTIONS {
  . = 0x00100000;
  .text : { KEEP(*(.text.yl_hosted_model_run)) *(.text*) *(.rodata*) } :text
  . = ALIGN(0x1000);
  .data : { *(.data*) } :data
  .bss (NOLOAD) : { *(.bss*) *(COMMON) } :data
  ASSERT(. <= 0x00110000, "loader exceeds model's 64 KiB address window")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
