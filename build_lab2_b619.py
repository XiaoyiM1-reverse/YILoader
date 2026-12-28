from project_paths import SDK_ROOT
import hashlib, struct, zipfile
import build_lab as lab

b=lab.b
out=b.ROOT/'out/lab2_b619'
sdk=SDK_ROOT
src=b.ROOT/'src'

def main():
    out.mkdir(parents=True,exist_ok=True)
    lab.out=out
    for key in ('TEMP','TMP','TMPDIR'):
        lab.os.environ[key]=str(out)
    body,s=lab.build('b619',[src/'boot02_entry.S',src/'b619_entry.S',src/'lab2_b619.c',
                             sdk/'bsp/timer/m1_timer.c'],
                     ['-I'+str(sdk/'bsp/include'),'-I'+str(sdk/'bsp/sd/include'),
                      '-I'+str(sdk/'core/include'),'-T',str(b.LINKER_SCRIPT)])
    size=len(body)+32
    if not (s['_start']==b.ENTRY and all(b.ENTRY<s[n]<s['slot'] for n in
            ('main','sdk_enter','yl_entry','m1_timer_wait')) and s['slot']%32==0 and
            s['slot']+8480==s['__image_end']==b.BASE+size<=b.SAFE_BODY_END+1 and
            size<=min(77488,b.PLUSMAX) and body[-8480:]==bytes(8480)):
        raise ValueError('invalid B619 image layout')
    h=[b.MAGIC,1,size,b.CACHED_BASE,b.CACHED_ENTRY,0,b.FOR_F2,0]
    h[5]=(-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body)))&0xffffffff
    data=struct.pack('<8I',*h)+body
    (out/'M1PLUS.BIN').write_bytes(data)
    path=out/'YILoader-Lab2-B619.zip'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'),b'')
        z.writestr(zipfile.ZipInfo('M1PLUS.BIN'),data)
    print(size,hex(s['slot']),hashlib.sha256(path.read_bytes()).hexdigest())

if __name__=='__main__': main()
