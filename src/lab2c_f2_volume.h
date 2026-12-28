#ifndef LAB2C_F2_VOLUME_H
#define LAB2C_F2_VOLUME_H

#include <stdint.h>

enum { LC_F2_VOLUME_OPEN = -100 };

/* Caller has already fenced new clients. Checks normal file objects and
 * synchronizes two volume cache groups under the original FAT semaphore.
 * Success does not prove SD ownership or that other producers are fenced. */
int32_t lc_f2_sync_volume_cache(void);

#endif
