import decode_b611 as base
from collections import Counter

def decode(data):
    d=base.decode(data,magic=b'Y13C')
    pairs=Counter()
    edges=[]
    for f in d['frames']:
        a,b,n=(f.pop(k) for k in ('old_box','event','sem'))
        f.update(v1964=a,v5c4=b,dcf_count=n)
        pairs[f'{a:X}/{b:X}']+=1
        if not edges or edges[-1][1:]!=[a,b,n]: edges.append([f['ms'],a,b,n])
    d.update(volume_pairs=dict(pairs),volume_edges=edges)
    return d

if __name__=='__main__': base.main(decode)
