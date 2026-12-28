from project_paths import SDK_ROOT
import hashlib, os, struct, zipfile
import build_lab as lab

b=lab.b
out=b.ROOT/'out/lab2_b611'

def main(version='b611'):
    if version not in ('b611','b612','b612l','b613c','b616','b617','b618'): raise ValueError(version)
    out=b.ROOT/('out/lab2_'+version)
    out.mkdir(parents=True,exist_ok=True)
    lab.out=out
    for key in ('TEMP','TMP','TMPDIR'):
        os.environ[key]=str(out)
    src=b.ROOT/'src'
    flags=['-DLAB_B612'] if version.startswith('b612') else []
    if version=='b612l': flags.append('-DLAB_B612L')
    if version=='b613c': flags.append('-DLAB_B613C')
    if version in ('b616','b617'): flags.extend(['-DLAB_B613C','-DLAB_B616'])
    if version=='b617': flags.append('-DLAB_B617')
    if version=='b618': flags.extend(['-DLAB_B613C','-DLAB_B616','-DLAB_B617','-DLAB_B618'])
    body,s=lab.build(version,[src/'boot02_entry.S',src/'lab2_b611.c'],
        flags+['-I'+str(SDK_ROOT/'bsp/include'),
               '-I'+str(SDK_ROOT/'bsp/sd/include'),
               '-T',str(b.LINKER_SCRIPT)])
    size=len(body)+32
    area=66752 if version=='b618' else 73152
    if not (s['_start']==b.ENTRY<=s['yl_entry']<s['slot'] and s['slot']%32==0
            and s['slot']+area==s['__image_end']==b.BASE+size<=b.SAFE_BODY_END+1
            and size<=min(77488,b.PLUSMAX) and body[-area:]==bytes(area)):
        raise ValueError('B611 layout exceeds B68 envelope')
    h=[b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5]=(-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body)))&0xffffffff
    data=struct.pack('<8I',*h)+body
    binary=out/'M1PLUS.BIN'
    binary.write_bytes(data)
    package=out/f'YILoader-Lab2-{version.upper()}.zip'
    with zipfile.ZipFile(package,'w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'),b'')
        z.writestr(zipfile.ZipInfo(binary.name),data)
    for path in (binary,package):
        print(path.name,path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())

if __name__=='__main__': main()
