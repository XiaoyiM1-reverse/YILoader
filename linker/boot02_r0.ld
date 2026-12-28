/*
 * BOOT-02 R0 uses the same conservative RAM envelope as the validated route1
 * smoke test. The 32-byte M1PLUS header is prepended by the build script and
 * occupies 0x015DA000..0x015DA01F.
 */
ENTRY(_start)

SECTIONS
{
    . = 0x015DA020;

    .text : {
        KEEP(*(.yiloader_boot02_entry))
        *(.text .text.*)
        *(.rodata .rodata.*)
        . = ALIGN(4);
    }

    /*
     * File-backed writable payload. plus_load copies every byte in the body,
     * so this is also the snapshot's own reserved RAM.
     */
    .yldata : {
        KEEP(*(.yldata .yldata.*))
        . = ALIGN(4);
    }

    __image_end = .;

    ASSERT(__image_end > 0x015DA020, "BOOT-02 R0 body is empty")
    ASSERT((__image_end & 3) == 0, "BOOT-02 R0 body is not word aligned")
    ASSERT(__image_end <= 0x015FEFFF, "BOOT-02 R0 overlaps the next reserved area")

    /DISCARD/ : {
        *(.ARM.exidx*)
        *(.ARM.extab*)
        *(.comment)
        *(.note*)
        *(.ARM.attributes)
    }
}
