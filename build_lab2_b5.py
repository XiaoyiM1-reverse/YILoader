from project_paths import SDK_ROOT
import hashlib
import os
import struct
import zipfile
import build_lab as lab

b=lab.b
out=b.ROOT/'out/lab2_b5'

def main(b68=False):
    out=b.ROOT/('out/lab2_b68' if b68 else 'out/lab2_b5')
    tag='B68' if b68 else 'B5'
    out.mkdir(parents=True,exist_ok=True)
    lab.out=out
    for key in ('TEMP','TMP','TMPDIR'):
        os.environ[key]=str(out)
    src=b.ROOT/'src'
    flags=['-DYL_B68'] if b68 else []
    body,s=lab.build(tag.lower(),[src/'boot02_entry.S',src/'lab2_b5.c'],
                     flags+['-I'+str(SDK_ROOT/'bsp/include'),
                            '-I'+str(SDK_ROOT/'bsp/sd/include'),
                            '-T',str(b.LINKER_SCRIPT)])
    size=len(body)+32
    area=65536+4096+12+(6564 if b68 else 3564)
    if not (s['_start']==b.ENTRY <= s['yl_entry'] < s['slot'] and s['slot']%32==0
            and s['slot']+area==s['__image_end']==b.BASE+size<=b.SAFE_BODY_END+1
            and size<=b.PLUSMAX and body[-area:]==bytes(area)):
        raise ValueError(tag+' image layout')
    h=[b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5]=(-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body)))&0xffffffff
    files={'M1PLUS.BIN':struct.pack('<8I',*h)+body,'YLREAD.BIN':bytes(range(256))*1024}
    with zipfile.ZipFile(out/f'YILoader-Lab2-{tag}.zip','w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'),b'')
        for name,data in files.items():
            (out/name).write_bytes(data)
            z.writestr(zipfile.ZipInfo(name),data)
            print(name,len(data),hashlib.sha256(data).hexdigest())

if __name__=='__main__':
    main()
