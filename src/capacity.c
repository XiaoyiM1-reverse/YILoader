#include "yl_capacity.h"

int yl_fits(uint32_t resident, uint32_t slot, uint32_t file)
{
    return resident >= 32u && resident <= YL_PACKAGE_BYTES &&
           slot && slot <= YL_SLOT_BYTES && slot <= YL_PACKAGE_BYTES - resident &&
           ((slot | resident) & 3u) == 0u && file && file <= YL_FILE_BYTES;
}
