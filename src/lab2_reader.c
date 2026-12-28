#include "yiloader/lab2_reader.h"

/* LBA 1 is specific to the two-sector simulation fixture. */
int yl_lab2_verify(struct sd_card *card, const uint8_t *expected, uint32_t budget)
{
    uint8_t sector[512];
    if (!expected) return SD_INVALID;
    int rc = sd_read_sector(card, 1, sector, budget);
    if (rc) return rc;
    for (unsigned i = 0; i < sizeof sector; ++i)
        if (sector[i] != expected[i]) return YL_MISMATCH;
    return SD_OK;
}
