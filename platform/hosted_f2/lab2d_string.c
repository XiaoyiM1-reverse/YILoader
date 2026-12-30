#include <string.h>
void *memset(void *p,int v,size_t n) {
    unsigned char *s=p; while(n--) *s++=(unsigned char)v; return p;
}
void *memcpy(void *p,const void *q,size_t n) {
    unsigned char *d=p; const unsigned char *s=q; while(n--) *d++=*s++; return p;
}
int memcmp(const void *p,const void *q,size_t n) {
    const unsigned char *a=p,*b=q;
    while(n--) { if (*a!=*b) return *a-*b; ++a; ++b; } return 0;
}
char *strchr(const char *s,int c) {
    do { if (*s==(char)c) return (char *)s; } while(*s++); return NULL;
}
