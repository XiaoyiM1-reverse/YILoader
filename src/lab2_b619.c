/* B619: one file-backed arena. All mutable accesses use the uncached alias. */
#include "bsp/m1_mmio.h"
#include "bsp/m1_sd_config.h"
#include "bsp/m1_timer.h"
#include "core/m1_cpu.h"
typedef uint32_t U;
#define REG(x) (*(volatile const U *)(x))
#define GUARD 0x619a5a5au
struct area {
    U report[32], bss[16], data[2], pad[6], low[8], stack[2048], high[8];
};
static struct area slot __attribute__((section(".yldata.lab"),aligned(32),used))={0};
#define RAM ((volatile struct area *)((U)&slot+0x40000000u))
static const U init[2]={0x6190cafeu,0x1234abcdu};
extern U sdk_enter(volatile U *,volatile U *,volatile U *,const U *);
extern char __image_end[];

/* SDK segment: no file calls, scheduler calls, or peripheral stores. */
static uint32_t tick(void *p) { return (*(U *)p)++; }
static int pending(void *p) { (void)p; return 0; }
int main(void)
{
    volatile struct area *a=RAM;
    volatile U *r=a->report;
    U sp;
    __asm__ volatile("mov %0,sp":"=r"(sp));
    r[7]=sp;
    r[8]=m1_cpu_read_cpsr();
    for (U i=0;i<16;i++) r[9]|=a->bss[i];
    r[10]=a->data[0]; r[11]=a->data[1];
    r[12]=m1_mmio_read32((void *)M1_SD_SYS_REG,0);
    U clock=0xfffffffeu,samples=0;
    struct m1_timer timer;
    if (m1_timer_init(&timer,tick,&clock)) return 1;
    r[13]=m1_timer_elapsed(0xfffffffeu,1u);
    r[14]=m1_timer_wait(&timer,pending,0,3,8,&samples);
    r[15]=samples;
    r[16]=m1_cpu_mode(r[8]);
    return (sp>=(U)a->stack && sp<(U)a->high && !(sp&7) && !r[9] &&
            r[10]==init[0] && r[11]==init[1] && r[12] && r[12]!=UINT32_MAX &&
            r[13]==3 && r[14]==(U)M1_TIMER_TIMEOUT && samples==3 &&
            r[16]==M1_CPU_MODE_SVC) ? 0x619600du : 2;
}

static int ready(void)
{
    return REG(0xc14010d0u)==1 && !REG(0xc146184cu) && !REG(0xc1513908u) &&
           !REG(0xc14098a0u) && !(REG(M1_SD_SYS_REG)&3u);
}
U yl_entry(U cpsr)
{
    volatile struct area *a=RAM;
    volatile U *r=a->report;
    U size=(U)__image_end-0x015da000u,sum=0;
    if ((cpsr&0x3f)!=0x13 || r[0] || !ready()) return 0;
    for (U i=0;i<size;i+=4) sum+=REG(0x415da000u+i);
    if (sum || REG(0x415da008u)!=size) return 0;
    r[0]=0x39313659u; r[1]=1; r[2]=cpsr; r[3]=size;
    for (U i=0;i<8;i++) a->low[i]=a->high[i]=GUARD;
    for (U i=0;i<16;i++) a->bss[i]=UINT32_MAX;
    r[17]=(U)a->stack;
    r[18]=sdk_enter(r,a->high,a->bss,init);
    r[19]=m1_cpu_read_cpsr();
    for (U i=0;i<8;i++) if (a->low[i]!=GUARD || a->high[i]!=GUARD) return 0;
    r[20]=GUARD;
    r[21]=(r[4]==r[6] && r[5]==(U)a->high && r[18]==0x619600du &&
           !((r[2]^r[19])&255) && !((r[2]^r[8])&255));
    for (U i=0;i<31;i++) sum+=r[i];
    r[31]=0u-sum;
    if (!ready()) return 0;
    U saved=((U (*)(const char *,const volatile void *,U))0x290d0)("\\YILOG\\YLB619.BIN",r,128);
    U ok=saved==1 && r[21];
    ((void (*)(U))0x14ebb4)(ok?2:4);
    return ok;
}
