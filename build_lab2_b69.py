from project_paths import SDK_ROOT
import hashlib, os, struct, zipfile
import build_lab as lab

b=lab.b
out=b.ROOT/'out/lab2_b69'

def main():
    out.mkdir(parents=True,exist_ok=True)
    lab.out=out
    for key in ('TEMP','TMP','TMPDIR'):
        os.environ[key]=str(out)
    src=b.ROOT/'src'
    body,s=lab.build('b69',[src/'boot02_entry.S',src/'lab2_b69.c'],
        ['-I'+str(SDK_ROOT/'bsp/include'),
         '-I'+str(SDK_ROOT/'bsp/sd/include'),
         '-T',str(b.LINKER_SCRIPT)])
    size=len(body)+32
    if not (s['_start']==b.ENTRY<=s['yl_entry']<s['slot'] and s['slot']%32==0
            and s['slot']+73152==s['__image_end']==b.BASE+size<=b.SAFE_BODY_END+1
            and size<=min(77488,b.PLUSMAX) and body[-73152:]==bytes(73152)):
        raise ValueError('B69 layout exceeds B68 envelope')
    h=[b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5]=(-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body)))&0xffffffff
    data=struct.pack('<8I',*h)+body
    binary=out/'M1PLUS.BIN'
    binary.write_bytes(data)
    package=out/'YILoader-Lab2-B69.zip'
    with zipfile.ZipFile(package,'w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'),b'')
        z.writestr(zipfile.ZipInfo(binary.name),data)
    for path in (binary,package):
        print(path.name,path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())

if __name__=='__main__': main()
