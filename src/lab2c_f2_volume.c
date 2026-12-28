#include "lab2c_f2_volume.h"

enum { SD_VOLUME = 0x0b, FILE_SLOTS = 11, OBJECT_SIZE = 0x448 };

static int sd_file_open(void)
{
    /* 3.2-f2 0x3f27bc maps slots 1..11 into this table. The volume
       field at +8 is set on open and cleared to -1 by final close. */
    for (uint32_t slot = 1; slot <= FILE_SLOTS; ++slot) {
        uintptr_t volume = 0xc14b8778u + slot * OBJECT_SIZE + 8;
        if (*(volatile const uint32_t *)volume == SD_VOLUME) return 1;
    }
    return 0;
}

/* 3.2-f2, SD volume 0x0b. This runs only after the caller has stopped
 * external producers and waited for old file handles and requests to finish.
 * Operation 4 writes back the two volume cache groups; it is not an unmount. */
int32_t lc_f2_sync_volume_cache(void)
{
    typedef int32_t (*take_fn)(uint32_t, uint32_t, uint32_t);
    typedef int32_t (*give_fn)(uint32_t, uint32_t);
    typedef int32_t (*volume_op_fn)(uint32_t, uint32_t, const uint32_t *);
    const uint32_t lock = *(volatile const uint32_t *)0xc140e35cu;
    if (!lock || lock == UINT32_MAX) return -1;
    const int32_t taken = ((take_fn)0x198eccu)(lock, 1, 5000);
    if (taken) return taken;
    const uint32_t enable_writeback = 1;
    const int32_t sync = sd_file_open() ? LC_F2_VOLUME_OPEN :
        ((volume_op_fn)0x3ede88u)(SD_VOLUME, 4, &enable_writeback);
    const int32_t released = ((give_fn)0x198d44u)(lock, 1);
    return sync ? sync : released;
}
