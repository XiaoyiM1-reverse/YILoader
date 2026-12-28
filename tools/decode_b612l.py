import decode_b612 as base

def decode(data):
    d=base.decode(data,magic=b'Y12L')
    cal=None
    quiet=[]; dual=[]; edges=[]
    for f in d['frames']:
        a,b,k=(f.pop(key) for key in ('old_box','event','sem'))
        if (a|b)>>30 or k not in (1,3,*range(50,80)) or cal not in (None,k):
            raise ValueError('invalid slot calibration or mask')
        cal=k
        f.update(slots_first=a,slots_last=b)
        if a!=b: edges.append(f['ms'])
        elif a and not (f['pending_new'] or f['pending_old'] or f['first']&3 or f['last']&3):
            quiet.append(f['ms'])
            if f['states']>>24==13 and f['states']&65535==0x202: dual.append(f['ms'])
    d.update(calibration=cal,calibrated=cal is not None and cal>=50,
             slot_edges_ms=edges,quiet_slot_ms=quiet,dual_quiet_slot_ms=dual)
    return d

if __name__=='__main__': base.base.main(decode)
