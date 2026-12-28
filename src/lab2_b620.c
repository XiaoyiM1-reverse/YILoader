/* B620 is a bounded, read-only SD handoff observer for 3.2-f2. */
#include <stdint.h>
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "bsp/sdhci.h"
typedef uint32_t U;
#define REG(a) (*(volatile const U *)(uintptr_t)(a))
#define BYTE(a) (*(volatile const uint8_t *)(uintptr_t)(a))
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *),const U *,U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)
#define CARD REG(0xc14010d0u)
#define NEW REG(0xc1513908u)
#define OLD REG(0xc14098a0u)
#define GUARD 0xb6205aa5u
enum { STACK=8192, SECONDS=300, PER_SEC=1, MAGIC=0x30323642u };
struct report {
 U magic,version,cpsr,task,deleted,status,start_ms,elapsed_ms;
 U polls,count,dropped,max_gap_ms,read_polls,write_polls,complete_polls,wait_save_ms;
 U stack,trigger_seen,overflow,postcheck_fail;
 U frames[SECONDS*PER_SEC][7];
 U checksum;
};
struct area { U low[8],stack[STACK/4],mid[8]; struct report log; U high[7]; };

static struct area slot __attribute__((section(".yldata.b620"),aligned(32),used))={0};
#define RAM ((volatile struct area *)((uintptr_t)&slot+0x40000000u))
static int intact(void)
{
 for(U i=0;i<8;i++) if(RAM->low[i]!=GUARD || RAM->mid[i]!=GUARD || (i<7 && RAM->high[i]!=GUARD)) return 0;
 return 1;
}
static int ready(void)
{
 return CARD==1 && !NEW && !OLD && !REG(0xc146184cu) && !(REG(M1_SD_SYS_REG)&3u);
}
static void finish(U *arg)
{
 volatile struct report *r=&RAM->log; U id=*arg;
 if(!intact() || id!=r->task || !id || id>500) return;
 U tcb=0xc15bc2b0u+0x74u*id;
 for(U i=0;i<30 && BYTE(tcb+0x23)!=8;i++) if(WAIT(1)) return;
 if(BYTE(tcb+0x23)!=8 || !intact()) return;
  r->deleted=DELETE(id)==0;
  r->postcheck_fail=(U)!ready();
  if(!r->deleted || r->postcheck_fail || r->status) { BEEP(4); return; }
 U sum=0; for(U i=0;i<sizeof(*r)/4-1;i++) sum+=((volatile U *)r)[i]; r->checksum=0u-sum;
 U saved=((U (*)(const char *,const void *,U))0x290d0)("\\YILOG\\YLB620.BIN",(const void *)r,sizeof(*r));
 BEEP(saved==1 ? 2:4);
}
U main(void)
{
 volatile struct report *r=&RAM->log; U start=NOW(),prev=0,boundary=0,used=0;
 r->start_ms=start;
 for(;;) {
  U t=NOW()-start; if(t-prev>r->max_gap_ms) r->max_gap_ms=t-prev;
  r->elapsed_ms=t; if(t>=SECONDS*1000u) break;
  if(!intact() || CARD!=1) { r->status=1; break; }
  if(r->polls>=90000 || t<prev) { r->status=2; break; }
   while(t>=boundary+1000u) { boundary+=1000u; used=0; }
   U f[7];
   f[0]=t; f[1]=REG(M1_SD_SYS_REG); f[2]=REG(M1_SD_BASE+SDH_PRESENT);
   f[3]=REG(M1_SD_BASE+SDH_HOST); f[4]=REG(M1_SD_BASE+SDH_STATUS);
   f[5]=NEW; f[6]=OLD; prev=t; r->polls++;
  if((f[1]&1u) && f[3]) {
   if(f[2]&0x200u) r->read_polls++;
   if(f[2]&0x100u) r->write_polls++;
   if(f[4]&2u) r->complete_polls++;
  }
  U n=r->count;
  if(n>SECONDS*PER_SEC) { r->overflow=1; r->status=3; break; }
  volatile U *last=&r->frames[n?n-1:0][0];
   if(!used || f[1]!=last[1] || f[2]!=last[2] || f[3]!=last[3] || f[4]!=last[4] || f[5]!=last[5] || f[6]!=last[6]) {
    if(f[2]&0x100u) r->trigger_seen=1;
    if(used==PER_SEC && n) {
     r->dropped++;
     for(U j=0;j<7;j++) last[j]=f[j];
     goto sampled;
    }
    used++;
    if(n>=SECONDS*PER_SEC) { r->overflow=1; r->status=3; break; }
   volatile U *d=&r->frames[n][0];
   for(U j=0;j<7;j++) d[j]=f[j];
   r->count=n+1;
   }
sampled:
  if(WAIT(1)) { r->status=4; break; }
 }
 U end=NOW(),quiet=end;
 for(U i=0;i<600;i++) {
  U now=NOW(); if(!intact() || CARD!=1 || now-end>5000) { r->status=5; break; }
  if(!ready()) quiet=now;
  else if(now-quiet>=250) { U id=r->task; r->wait_save_ms=now-end; POST(finish,&id,sizeof(id)); goto quit; }
  if(WAIT(10)) { r->status=6; break; }
 }
  r->status=r->status?r->status:5; BEEP(4);
quit:
  ((void (*)(void))0x32a0)();
  for(;;) WAIT(100);
}
U yl_entry(U cpsr)
{
 volatile struct area *a=RAM; volatile struct report *r=&a->log;
 if((cpsr&0x3fu)!=0x13u || r->magic || !ready()) return 0;
 r->magic=MAGIC; r->version=1; r->cpsr=cpsr;
 for(U i=0;i<8;i++) { a->low[i]=a->mid[i]=GUARD; if(i<7)a->high[i]=GUARD; }
 U pk[8]={0,0x21,(U)main,0x13,STACK,0,0,(U)a->stack};
 int id=((int (*)(U *))0x2eac)(pk);
 if(id<=0 || id>500) return 0;
 r->task=(U)id; r->stack=(U)a->stack;
 if(((int (*)(U,U))0x312c)((U)id,0)) { DELETE((U)id); r->deleted=1; return 0; }
 return 1;
}
