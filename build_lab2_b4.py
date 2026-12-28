"""Standalone Lab2-B4 package; no modifications to Lab1 outputs."""
from project_paths import SDK_ROOT
import hashlib
import os
import struct
import zipfile
import build_lab as lab

b = lab.b
out = b.ROOT/'out/lab2_b4'

def main():
    out.mkdir(parents=True, exist_ok=True)
    lab.out = out
    for key in ('TEMP','TMP','TMPDIR'):
        os.environ[key] = str(out)
    src = b.ROOT/'src'
    body,s = lab.build('b4',[src/'boot02_entry.S',src/'lab2_b4.c'],
                       ['-I'+str(SDK_ROOT/'bsp/include'),
                        '-I'+str(SDK_ROOT/'bsp/sd/include'),
                        '-T',str(b.LINKER_SCRIPT)])
    size = len(body)+32
    if not (s['_start']==b.ENTRY <= s['yl_entry'] < s['slot'] and s['slot']%32==0
            and s['slot']+116==s['__image_end']==b.BASE+size<=b.SAFE_BODY_END+1
            and size<=b.PLUSMAX and body[-116:]==bytes(116)):
        raise ValueError('B4 image layout')
    h = [b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5] = (-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body))) & 0xffffffff
    data = struct.pack('<8I',*h)+body
    (out/'M1PLUS.BIN').write_bytes(data)
    with zipfile.ZipFile(out/'YILoader-Lab2-B4.zip','w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'),b'')
        z.writestr(zipfile.ZipInfo('M1PLUS.BIN'),data)
    print('M1PLUS.BIN',size,hashlib.sha256(data).hexdigest())

if __name__=='__main__':
    main()
