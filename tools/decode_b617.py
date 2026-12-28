"""Y617 v1: a Worker marker is not a storage ownership transfer."""
import struct
import decode_b616


def decode(data):
    d = decode_b616.decode(data, magic=b'Y617', per_sec=9, trailer=10)
    keys = 'request ack returned again torn_count torn_ms sys0 sys1 dma0 dma1'.split()
    m = dict(zip(keys, struct.unpack_from('<10I', data, 64+540*108)))
    req, ack, ret, again = (m[k] for k in keys[:4])
    if ((ack and not 0 < req <= ack) or (ret and not 0 < ack <= ret-250)
            or (again and not 0 < ret <= again) or max(req,ret,again)>=60000):
        raise ValueError('invalid marker sequence')
    if (bool(m['torn_count']) != bool(d['frames'][-1]['sticky'] & 1024)
            or m['torn_count'] > d['polls'] or (m['torn_count'] and
                m['sys0']==m['sys1'] and m['dma0']==m['dma1'])):
        raise ValueError('inconsistent torn snapshot')
    d.update(marker=m, marker_and_new_pending=bool(again),
             ack_delay_ms=ack-req if ack else None)
    return d


if __name__ == '__main__':
    decode_b616.base.main(decode)
