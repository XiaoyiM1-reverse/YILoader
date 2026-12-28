/* Pure negative evidence classifier, never grants ownership. Low byte:
 * observations; next byte: invalid or off-baseline; high half: missing proof. */
enum {
    B_PENDING=1, B_WORK=2, B_SAVE=4, B_HOST=8, B_DMA=16, B_IRQ=32,
    B_USB=64, B_VIEW=128, I_CPU=256, I_VOLUME=512, I_TORN=1024,
    I_BOX=2048, I_GAP=4096, I_DMA=8192, I_HOST=16384,
    U_FREEZE=1u<<16, U_FLUSH=1u<<17, U_SD=1u<<18, U_DMA=1u<<19,
    U_IRQ=1u<<20, U_USB=1u<<21, U_MEMORY=1u<<22, U_WDT=1u<<23,
    U_WINDOW=1u<<24
};
static U b616_gate(const struct frame *f,U entry,U gap)
{
    U m=U_FREEZE|U_FLUSH|U_SD|U_DMA|U_IRQ|U_USB|U_MEMORY|U_WDT;
    if (f->pending_new || f->pending_old) m|=B_PENDING;
    if (!(f->states&0xff0000) || (f->states&255)==255) m|=I_BOX;
    if ((f->states>>24)!=1 || (f->states&255)!=2) m|=B_WORK;
    if (f->saver!=0xffffffffu) m|=B_SAVE;
    if ((f->first&3) || (f->present&0x307)) m|=B_HOST;
    if (f->remaining || !(f->dma&1)) m|=B_DMA;
    if (f->irq || f->status) m|=B_IRQ;
    if (f->queue) m|=B_USB;
    if ((f->live&65535)!=1) m|=B_VIEW;
    if ((entry&255)!=0x13 || ((f->live>>16)&255)!=0x13) m|=I_CPU;
    if (f->old_box!=1 || (f->event!=2 && f->event!=3)) m|=I_VOLUME;
    if (f->first!=f->last || f->dma!=f->dma_end) m|=I_TORN;
    if (gap>250) m|=I_GAP;
    if (f->mode!=2 || !f->dma || f->dma==0xffffffffu) m|=I_DMA;
    if (!(f->first&1) || !(f->host||f->clock)) m|=U_WINDOW;
    if (f->first==0xffffffffu || f->host==0xffffffffu ||
        f->present==0xffffffffu || f->status==0xffffffffu) m|=I_HOST;
    return m;
}
