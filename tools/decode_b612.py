"""Y612: dual mailbox snapshots and cumulative poll counts."""
import decode_b611 as base

COUNTERS = ('dual_polls', 'dual_read_polls', 'dual_write_polls', 'saver_unknown_polls')

def decode(data, *, magic=b'Y612'):
    d = base.decode(data, magic=magic)
    prev = (0,)*4
    hits = []
    for f in d['frames']:
        flags = f['states'] >> 26
        valid = bool(flags & 1)
        if flags and not (valid and 1 <= f['saver'] <= 500 and 1 <= f['new_box'] <= 150):
            raise ValueError('invalid saver snapshot')
        f['saver_registered'] = bool(flags & 2) if valid else None
        f['saver_head'] = bool(flags & 4) if valid else None
        values = tuple(f.pop(k) for k in ('mode','remaining','shadow','irq'))
        both, rd, wr, unknown = values
        if (any(a>b for a,b in zip(prev,values)) or both+unknown>d['polls']
                or rd>min(both,d['read_polls']) or wr>min(both,d['write_polls'])):
            raise ValueError('invalid dual poll counters')
        f.update(zip(COUNTERS,values))
        prev = values
        if (flags==3 and f['registered'] and not f['head_present'] and
                f['states'] & 65535 == 0x202 and not (f['pending_new'] or f['pending_old'])
                and (f['read'] or f['write'])):
            hits.append(f['ms'])
    d.update(zip(COUNTERS,prev))
    d['snapshot_io_ms'] = hits
    d['note'] = 'Sequential samples, not proof of quiescence. Last counters cover all polls including unretained tail.'
    return d

if __name__ == '__main__':
    base.main(decode)
