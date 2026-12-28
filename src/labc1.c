#include <stdint.h>

typedef uint32_t U;
#define ALIAS 0x40000000u
#define BASE 0x415da000u
#define GUARD 0xc15a5a5au
#define DONE 0x454e4f44u
#define REG(addr) (*(volatile U *)(addr))
#define UART3 0x21200300u

struct arena {
    U report[32], scratch[16], init[2], pad[6], low[8], stack[2048], high[8];
};
static struct arena slot __attribute__((section(".yldata.lab"),aligned(32),used))={0};
#define RAM ((volatile struct arena *)((U)&slot+ALIAS))
static const U init[2]={0x1234abcdu,0xc150600du};
extern U sdk_enter(volatile U *,volatile U *,volatile U *,const U *);
extern char __image_end[];

static U cpsr(void)
{
    U v;
    __asm__ volatile("mrs %0,cpsr":"=r"(v));
    return v;
}

int main(void)
{
    volatile struct arena *a=RAM;
    volatile U *r=a->report;
    U sp;
    volatile U stack_probe=0xc1600du;
    __asm__ volatile("mov %0,sp":"=r"(sp));
    r[7]=sp;
    r[8]=cpsr();
    for (U i=0;i<16;i++) r[9]|=a->scratch[i];
    r[10]=a->init[0]; r[11]=a->init[1];
    return (int)stack_probe;
}

#if LABC1_UART
static int tx_idle(void)
{
    for (U i=0;i<4096;i++) {
        U lsr=REG(UART3+0x14u);
        if (lsr==UINT32_MAX || (lsr&0x1fu)) return 0;
        if ((lsr&0x60u)==0x60u) return 1;
    }
    return 0;
}

/* Only inherits a preconfigured idle port. Never changes baud, mux or clocks. */
static U emit(const volatile U *r)
{
    static const char hex[]="0123456789abcdef";
    static const char prefix[]="LC1:";
    if ((REG(UART3+0x0cu)&0xffu)!=3 || REG(UART3+4u)!=0) return 3;
    for (U i=0;i<262;i++) {
        U ch;
        if (i<4) ch=(U)prefix[i];
        else if (i<260) {
            U k=i-4, byte=k/2;
            U shift=(byte%4)*8+(k%2?0:4);
            ch=(U)hex[(r[byte/4]>>shift)&15];
        } else ch=i==260?'\r':'\n';
        if (!tx_idle() || (REG(UART3+0x0cu)&0xffu)!=3) return 4;
        REG(UART3)=ch;
    }
    return tx_idle()?2:4;
}
#endif

U yl_entry(U entry_cpsr)
{
    volatile struct arena *a=RAM;
    volatile U *r=a->report;
    U size=(U)__image_end+ALIAS-BASE, sum=0;
    if ((entry_cpsr&0x3fu)!=0x13 || r[0] || REG(0xc14010d0u)!=1 ||
        REG(0xc146184cu) || REG(0xc1513908u) || REG(0xc14098a0u)) return 0;
    for (U i=0;i<size;i+=4) sum+=REG(BASE+i);
    if (sum || REG(BASE+8u)!=size) return 0;
    r[0]=0x3143424cu; r[1]=1; r[2]=entry_cpsr; r[3]=size;
    for (U i=0;i<8;i++) a->low[i]=a->high[i]=GUARD;
    for (U i=0;i<16;i++) a->scratch[i]=UINT32_MAX;
    r[12]=(U)a->stack; r[13]=sdk_enter(r,a->high,a->scratch,init);
    r[14]=cpsr(); r[15]=GUARD;
    for (U i=0;i<8;i++) if (a->low[i]!=GUARD || a->high[i]!=GUARD) r[15]=0;
    r[16]=(r[4]==r[6] && r[5]==(U)a->high && r[7]>=r[12] && r[7]<r[5] &&
           !(r[7]&7) && !r[9] && r[10]==init[0] && r[11]==init[1] &&
           r[13]==0xc1600d && !((r[2]^r[8])&255) && !((r[2]^r[14])&255) && r[15]);
    r[17]=LABC1_UART;
    for (U i=0;i<30;i++) sum+=r[i];
    r[31]=0u-sum-DONE;
    r[30]=DONE;
    /* Report is immutable from here; adjacent pad[0] records final transport status. */
#if LABC1_UART
    a->pad[0]=emit(r);
#else
    a->pad[0]=1;
#endif
    return r[16];
}
