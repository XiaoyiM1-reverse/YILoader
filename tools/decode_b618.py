"""Y618 v1. Two queue markers bound an observation, not an exclusive lease."""
import struct
import decode_b616


def decode(data):
    d = decode_b616.decode(data, magic=b'Y618', per_sec=9, trailer=20)
    keys = ('request1 ack1 request2 ack2 torn_count torn_ms sys0 sys1 dma0 dma1 '
            'baseline slot_union slot_changes start end polls veto post_veto irq_hits owner').split()
    m = dict(zip(keys, struct.unpack_from('<20I', data, 64+540*108)))
    if (m['owner'] != 0x4d454f or m['polls'] > d['polls'] or
            (m['veto'] | m['post_veto']) & ~0x1ffff or
            m['baseline'] & ~m['slot_union'] or m['slot_union'] >> 30):
        raise ValueError('invalid ownership or window fields')
    seq = [m[k] for k in ('request1','ack1','start','request2','ack2','end')]
    for a,b in zip(seq,seq[1:]):
        if b and (not a or b<a):
            raise ValueError('invalid marker order')
    if m['request2'] and m['request2']-m['start']<10000:
        raise ValueError('short observation')
    if m['end'] and (not m['polls'] or m['end']>=60000):
        raise ValueError('invalid observation end')
    for key in ('veto','post_veto'):
        m[key+'_names']=decode_b616.names(m[key]&65535)+(['file_slot'] if m[key]&65536 else [])
    d.update(window=m, window_complete=bool(m['end']),
             sampled_quiet=bool(m['end'] and not m['veto'] and d['clean_observation']),
             owner='OEM')
    return d


if __name__ == '__main__':
    decode_b616.base.main(decode)
