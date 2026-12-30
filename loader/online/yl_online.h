#ifndef YL_ONLINE_H
#define YL_ONLINE_H

#include <stddef.h>
#include <stdint.h>

/* YL_SINGLE_SLOT=1 trades RAM rollback for capacity. An accepted RAM
 * BEGIN invalidates the old file until a complete, verified FINISH.
 * SD transactions and rejected BEGIN requests leave RAM untouched. */
#ifndef YL_SINGLE_SLOT
#define YL_SINGLE_SLOT 0
#endif
#ifndef YL_RAM_MAX
#if YL_SINGLE_SLOT
#define YL_RAM_MAX 8192u
#elif defined(__arm__) || defined(__thumb__) || defined(_M_ARM)
#define YL_RAM_MAX 4096u
#else
#define YL_RAM_MAX (1024u * 1024u)
#endif
#endif
#define YL_SD_MAX (1024u * 1024u)
#define YL_DATA_MAX 124u

enum {
    YL_OK = 0, YL_ARG = 1, YL_STATE = 2, YL_RANGE = 3,
    YL_HASH = 4, YL_IO = 5, YL_UNSUPPORTED = 6
};

/* All callbacks synchronous, zero on success. begin/write only affect the
 * temporary file. read(staged=1) must see those writes before commit;
 * read(0) sees the last published file. Only EOF permits a short read.
 * commit publishes; errors must preserve the old file. abort is idempotent
 * and safe even after failed begin. The backend owns media recovery. */
typedef struct {
    void *ctx;
    int (*begin)(void *ctx, uint32_t size);
    int (*write)(void *ctx, uint32_t off, const uint8_t *src, uint32_t n);
    int (*read)(void *ctx, int staged, uint32_t off, uint8_t *dst,
                uint32_t n, uint32_t *got);
    int (*commit)(void *ctx);
    void (*abort)(void *ctx);
} yl_sd_ops;

/* Single main-loop owner, never call from ISR or reenter from a callback.
 * Bind after mount; table and ctx must live until unbound with NULL. */
void yl_set_sd(const yl_sd_ops *ops);
void yl_disconnect(void);
/* out holds at least YL_DATA_MAX bytes; *out_n is output only, excludes
 * status. Transport must discard buffered frames on disconnect as well. */
int yl_request(uint8_t type, const uint8_t *payload, size_t n,
               uint8_t *out, size_t *out_n);

#endif
