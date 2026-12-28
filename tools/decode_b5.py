"""Decode the B5 read-window experiment, preserving all raw samples."""
import argparse
import json
import struct
from collections import Counter
from pathlib import Path

FIELDS='phase first src dma present host clock caps last'.split()
STATUS=['ok','open failed','wrong size','create failed','start failed','not ready',
        'read failed','join timeout','delete failed']

def frame(words):
    f=dict(zip(FIELDS,words))
    if f['phase']>4:
        raise ValueError('invalid phase')
    if 0xffffffff in words:
        kind='suspect'
    elif (f['first']^f['last'])&3:
        kind='transition'
    elif f['first']&3!=3:
        kind='outside'
    elif not any(words[4:8]):
        kind='window_zero'
    else:
        kind='window_nonzero'
    result=dict(kind=kind,phase=f['phase'],raw={k:f'{v:08X}' for k,v in f.items() if k!='phase'})
    if kind=='window_nonzero' and f['phase'] and f['first']==f['last']:
        host=f['host']; clock=f['clock']; caps=f['caps']
        src={0:200,32:100,96:50,240:24}.get(f['src']&0xf1)
        cap=caps>>8&255
        d=clock>>8&255
        result.update(width=8 if host&32 else 4 if host&2 else 1,high_speed=bool(host&4),
                      power_code=host>>8&15,voltage_caps=caps>>24&7,source_MHz=src,
                      divider_code=d,estimated_Hz=src*1000000/(2*d or 1)
                      if src and cap in (0,src) and clock&0x070000e7==7 else None)
    return result

def decode(data):
    if len(data)!=3564: raise ValueError('expected 3564 bytes')
    w=struct.unpack('<891I',data)
    magic,version,cpsr,status,rounds,count,task,deleted=w[:8]
    if (magic!=0x35534259 or version!=1 or sum(w)&0xffffffff or status>=len(STATUS)
            or count>96 or rounds>4 or task>500 or deleted>1 or w[8] or w[17]
            or any(w[26+count*9:-1]) or (not status and (rounds!=4 or not task or not deleted))):
        raise ValueError('invalid B5 report')
    samples=[frame(w[i:i+9]) for i in range(26,26+9*count,9)]
    counts=Counter(s['kind'] if s['phase'] else 'phase_changed' for s in samples)
    outcome=('experiment_failed' if status else 'window_nonzero' if counts['window_nonzero']
             else 'window_zero' if counts['window_zero'] else 'not_captured')
    return dict(cpsr=f'{cpsr:08X}',status=STATUS[status],rounds=rounds,task=task,deleted=deleted,
                counts=dict(counts),outcome=outcome,before=frame(w[8:17]),after=frame(w[17:26]),samples=samples)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('report',type=Path)
    args=p.parse_args()
    try: print(json.dumps(decode(args.report.read_bytes()),indent=2))
    except (ValueError,OSError) as e: p.error(str(e))
