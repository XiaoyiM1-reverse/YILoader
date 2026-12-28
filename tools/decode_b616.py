"""Y616 v1: observations and vetoes, never an ownership grant."""
from collections import Counter
import decode_b611 as base

BITS = ('pending worker saver host dma irq usb view cpu volume torn mailbox gap '
        'dma_config host_invalid reserved freeze flush sd_complete dma_fence '
        'irq_fence usb_excluded memory_cache watchdog outside_window').split()


def names(mask):
    return [name for i, name in enumerate(BITS) if mask & (1 << i)]


def decode(data, *, magic=b'Y616', per_sec=10, trailer=0):
    d = base.decode(data, magic=magic, per_sec=per_sec, trailer=trailer)
    pairs, edges, seen = Counter(), [], 0
    if not d['frames'] or d['polls'] > 90000:
        raise ValueError('invalid observation length')
    for f in d['frames']:
        a, b, n = (f.pop(k) for k in ('old_box', 'event', 'sem'))
        pairs[f'{a:X}/{b:X}'] += 1
        if not edges or edges[-1][1:] != [a,b,n]:
            edges.append([f['ms'],a,b,n])
        mask, sticky = f.pop('new_box'), f.pop('shadow')
        if ((mask | sticky) & 0xfe008000 or mask & 0xff0000 != 0xff0000
                or (seen | mask) & ~sticky):
            raise ValueError('invalid or regressed veto mask')
        seen = sticky
        f.update(v1964=a, v5c4=b, dcf_count=n, usb_mode=f.pop('queue'),
                 usb_selector=f['live'] >> 24, cpsr_low=f['live'] >> 16 & 255,
                 irq_signalled=f['signal'] & f['status'], blocked=mask & 255,
                 invalid=mask & 0xff00, unknown=mask & 0xffff0000,
                 mask=mask, sticky=sticky)
        f['live'] &= 65535
    d.update(volume_pairs=dict(pairs), volume_edges=edges, observed=names(seen),
             decision='KEEP_OEM', handoff_allowed=False,
             clean_observation=bool(d['deleted'] and not d['status'] and
                 not d['missing_seconds'] and 60000 <= d['elapsed_ms'] < 61000
                 and d['max_gap_ms'] <= 250 and not seen & 0xff00),
             note='Clean observation describes capture quality only. Unknown evidence vetoes handoff.')
    return d


if __name__ == '__main__':
    base.main(decode)
