"""Decode a B620 fixed-layout raw observation report."""
import struct

MAGIC=0x30323642
HEADER=84
FRAME=28
RUN_SECONDS=300
MAX_SECONDS=RUN_SECONDS

def decode(raw: bytes) -> dict:
    if len(raw)!=84+MAX_SECONDS*FRAME:
        raise ValueError('B620 report length mismatch')
    words=struct.unpack(f'<{len(raw)//4}I',raw)
    if sum(words)&0xffffffff:
        raise ValueError('B620 checksum mismatch')
    h=words[:20]
    if h[0]!=MAGIC or h[1]!=1 or h[9]>MAX_SECONDS:
        raise ValueError('B620 header invalid')
    frames=[]
    pos=20
    for _ in range(MAX_SECONDS):
        frames.append(words[pos:pos+7]); pos+=7
    return {'magic':h[0],'version':h[1],'cpsr':h[2],'task':h[3],
            'deleted':h[4],'status':h[5],'start_ms':h[6],'elapsed_ms':h[7],
            'polls':h[8],'count':h[9],'dropped':h[10], 'max_gap_ms':h[11],
            'read_polls':h[12],'write_polls':h[13],'complete_polls':h[14],
            'wait_save_ms':h[15],'stack':h[16],'trigger_seen':h[17],
            'overflow':h[18],'postcheck_fail':h[19],
        'frames':[x for x in frames[:h[9]]], 'checksum':words[-1],
            'passed':h[4]==1 and h[5]==0 and h[18]==0 and h[19]==0 and h[7]>=RUN_SECONDS*1000 and h[9]==RUN_SECONDS}

if __name__=='__main__':
    import json,sys
    from pathlib import Path
    result=decode(Path(sys.argv[1]).read_bytes())
    print(json.dumps({k:v for k,v in result.items() if k!='frames'},indent=2))
    print('first_frame=',result['frames'][0] if result['frames'] else None)
    print('last_frame=',result['frames'][-1] if result['frames'] else None)
