#include "bsp/blockdev.h"
#include "fatfs_diskio.h"
#include "ff.h"
#include "yl_online.h"
#include <string.h>
#if !FF_FS_READONLY || FF_USE_LFN || FF_FS_EXFAT || defined(D_WRITE)
#error snapshot requires read-only short-name FAT32
#endif
extern uint32_t d_host_count(void);
extern int d_host_read(uint32_t,uint32_t,uint8_t *);
static FATFS fs;
static FIL file;
static uint8_t bytes[8192];
static uint32_t length;
int snapshot_matches(const unsigned char *ref,uint32_t n) {
    return length==n && !memcmp(bytes,ref,n);
}
static int status(void *p) {
    uint32_t *r=p;
    return r[3] || r[10] ? BLOCKDEV_IO : 0;
}
static int sector(void *p,uint32_t lba,uint8_t *dst) {
    uint32_t *r=p;
    if(status(p)||r[30]>=1024) return BLOCKDEV_IO;
    ++r[30];
    return d_host_read(lba,1,dst);
}
static int deny(void *p,uint32_t l,const uint8_t *s) {
    (void)p;(void)l;(void)s;return BLOCKDEV_READONLY;
}
static int fetch(void *p,int staged,uint32_t off,uint8_t *dst,uint32_t n,uint32_t *got) {
    (void)p;
    if(staged || !length || off>length) return 1;
    if(n>length-off) n=length-off;
    memcpy(dst,bytes+off,n);*got=n;return 0;
}
static int reject(void *p,uint32_t n){(void)p;(void)n;return 1;}
static int reject_chunk(void *p,uint32_t l,const uint8_t *b,uint32_t n){(void)n;return deny(p,l,b);}
static int reject_end(void *p){return reject(p,0);}
static void abort_tx(void *p){(void)p;}
void snapshot_read(uint32_t *r) {
    static const blockdev_ops_t ops={sector,deny,status,status};
    static const yl_sd_ops sd={NULL,reject,reject_chunk,fetch,reject_end,abort_tx};
    blockdev_t dev;
    UINT got=0;
    length=0;
    yl_set_sd(&sd);
    if(blockdev_init(&dev,&ops,r,d_host_count())) return;
    fatfs_diskio_bind(&dev);
    if(f_mount(&fs,"0:",1)==FR_OK && fs.fs_type==FS_FAT32 &&
       f_open(&file,"0:/BETTERM1/TEST.ELF",FA_READ)==FR_OK) {
        uint32_t size=f_size(&file);
        if(size && size<=sizeof bytes && f_read(&file,bytes,size,&got)==FR_OK && got==size)
            length=size;
        if(f_close(&file)!=FR_OK) length=0;
    }
    if(f_mount(NULL,"0:",0)!=FR_OK || status(r)) length=0;
    fatfs_diskio_bind(NULL);
}
