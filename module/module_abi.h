#pragma once
#include <stdint.h>
#define YL_ABI 1u
#define YL_LOG 1u
#define YL_TIME 2u
struct yl_api {
    uint32_t version, size, caps;
    void (*write)(const char *, uint32_t);
    uint32_t (*now)(void);
};
typedef int32_t (*yl_entry_fn)(const struct yl_api *);
