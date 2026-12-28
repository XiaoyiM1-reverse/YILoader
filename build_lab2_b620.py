#!/usr/bin/env python3
"""Build the bounded B620 read-only observation module for 3.2-f2."""
from project_paths import SDK_ROOT
import hashlib, struct, zipfile
import build_lab as lab

b=lab.b
out=b.ROOT/'out/lab2_b620'
src=b.ROOT/'src'

def main():
    out.mkdir(parents=True,exist_ok=True)
    lab.out=out
    for key in ('TEMP','TMP','TMPDIR'):
        lab.os.environ[key]=str(out)
    body,s=lab.build('b620',[src/'boot02_entry.S',src/'b620_entry.S',src/'lab2_b620.c'],
                     ['-I'+str(SDK_ROOT/'bsp'/'include'),
                      '-I'+str(SDK_ROOT/'bsp'/'sd'/'include'),
                      '-I'+str(SDK_ROOT/'core'/'include'),
                      '-T',str(b.LINKER_SCRIPT)])
    size=len(body)+32
    if s['_start']!=b.ENTRY or not (b.ENTRY<s['main']<s['slot'] and
        b.ENTRY<s['yl_entry']<s['slot'] and
        s['slot']%32==0 and b.ENTRY+len(body)==s['__image_end'] and
        size<=min(77488,b.PLUSMAX) and s['__image_end']<=b.SAFE_BODY_END+1):
        raise ValueError('invalid B620 image layout')
    h=[b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5]=(-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body)))&0xffffffff
    data=struct.pack('<8I',*h)+body
    (out/'M1PLUS.BIN').write_bytes(data)
    path=out/'YILoader-Lab2-B620.zip'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('YILOG/',b'')
        z.writestr('M1PLUS.BIN',data)
    print(f'image={size} slot=0x{s["slot"]:08x} sha256={hashlib.sha256(path.read_bytes()).hexdigest()}')

if __name__=='__main__': main()
