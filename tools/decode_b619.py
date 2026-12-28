import struct,sys
from pathlib import Path

def decode(data):
    if len(data)!=128: raise ValueError('expected 128 bytes')
    w=struct.unpack('<32I',data)
    if w[:2]!=(0x39313659,1) or sum(w)&0xffffffff or any(w[22:31]):
        raise ValueError('header, reserved fields or checksum')
    top=0x415da000+w[3]-32
    checks=dict(image=8480<w[3]<=77488 and top%32==0,
        stack=w[17]==top-8192 and w[5]==top and w[17]<=w[7]<top and not w[7]%8,
        restored=w[4]==w[6]!=0 and not (w[17]<=w[4]<top),
        cpu=w[16]==19 and (w[2]&63)==19 and len({w[i]&255 for i in (2,8,19)})==1,
        init=w[9:12]==(0,0x6190cafe,0x1234abcd),mmio=w[12] not in (0,0xffffffff),
        timer=w[13:16]==(3,0xfffffffe,3),returned=w[18]==0x619600d and w[20:22]==(0x619a5a5a,1))
    return dict(passed=all(checks.values()),checks=checks,words=[hex(v) for v in w])

if __name__=='__main__': print(decode(Path(sys.argv[1]).read_bytes()))
