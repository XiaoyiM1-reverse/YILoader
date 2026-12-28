"""Execute the linked ARM integration against an isolated SD register model."""
import contextlib
import io
import json
import os
import struct
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_paths import SDK_ROOT
from decode_lab2c import decode, main as audit_cli

ROOT = Path(__file__).resolve().parents[1]
SDK = SDK_ROOT
import build_lab as lab
from arm_model import Emu

IMAGE = 0x015da020
REPORT = 0x41500000
CALLBACKS = 0x41400000
PLAN = CALLBACKS+0x100
REFERENCE = CALLBACKS+0x200
TAIL = CALLBACKS+0x400
HOOKS = 0x01300000
HOST = 0x21a00000
DMA = 0x300a9000
SIZE = 4672
SECTOR = bytes((37*i+0x29)&255 for i in range(512))
REPORT_LBA = 1300
RW_SECTORS = 8192


def audit_model_card(before, after, changed_lba=None):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        status = audit_cli([str(after), '--report-lba', str(REPORT_LBA),
                            '--reference-image', str(before), '--lba', '1234', '--audit-card'])
    result = json.loads(output.getvalue())
    assert status == (changed_lba is not None), result
    assert result['passed'] == (changed_lba is None), result
    assert result['card_audit']['first_changed_lba'] == changed_lba, result
    assert result['card_audit']['outside_extent_unchanged'] == (changed_lba is None), result


def build():
    lab.out = ROOT/'out/lab2c_flow_model'
    lab.out.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[key]=str(lab.out)
    return lab.build('model', [ROOT/'src/lab2c_flow.c', ROOT/'src/lab2c_handoff.c', SDK/'bsp/sd/src/m1_sd.c',
                               ROOT/'src/lab2c_f2_timer.c',
                               SDK/'bsp/sd/src/sd_poll.c'],
                     ['-I'+str(SDK/'bsp/include'), '-I'+str(SDK/'bsp/sd/include'),
                      '-Wl,-Ttext=0x015da020,-e,lc_run'])


def run(body, syms, case):
    emu = Emu()
    emu.load(IMAGE, body)
    emu.load(REPORT, bytes([0xa5])*SIZE)
    emu.load(CALLBACKS, struct.pack('<3I', 0, HOOKS, HOOKS+4))
    handoff = case == 'rw_ok'
    if handoff:
        ctx, platform = CALLBACKS+32, CALLBACKS+48
        emu.load(CALLBACKS, struct.pack('<3I', ctx, syms['lc_handoff_step'], syms['lc_handoff_prepare']))
        emu.load(ctx, struct.pack('<4I', platform, 0, 0, 0))
        emu.load(platform, struct.pack('<4I', *(HOOKS+i*4 for i in range(4))))
    stages, commands, targets = [], [], []
    written = {}
    rw = case.startswith('rw_')
    auto = case.startswith('rw_auto')
    middle = RW_SECTORS // 2
    source = middle if auto else 1234
    report_lba = middle+1 if auto else REPORT_LBA
    mbr=bytearray(512)
    mbr[450]=0x0c
    mbr[510:]=b'\x55\xaa'
    struct.pack_into('<II',mbr,454,1,middle if case=='rw_auto_overlap' else 1000)
    if rw:
        target = {'rw_overlap': 1234, 'rw_range': RW_SECTORS - 9}.get(case, REPORT_LBA)
        source = 0 if case=='rw_lba_zero' else 1234
        emu.load(PLAN, struct.pack('<8I', *( (0,0,0) if auto else (RW_SECTORS,source,target)), 160, 12, 16, REFERENCE, TAIL))
        ref = {'rw_mismatch': SECTOR[:-1]+bytes([SECTOR[-1]^1]), 'rw_ref_zero': bytes(512)}
        emu.load(REFERENCE, ref.get(case, SECTOR))
    state = dict(status=0, arg=0, response=0, fifo=0, block=0, accesses=0, prepare=0)
    regs = {0x28:0, 0x2c:0x2007, 0x34:0, 0x38:1}
    gate = [0x19003208]
    timer = [11999990]
    oem = dict(accepting=True, pending=['write', 'sync'], dma=True, irq=True)
    forbidden = case.startswith('deny') or case == 'no_proof'

    def step(e):
        _, stage, obs = e.r[:3]
        assert stage == len(stages)+1 and state['accesses']==0
        stages.append(stage)
        proof = 1 << (stage-1)
        e.w32(obs, 0 if case=='no_proof' else proof)
        e.r[0] = 0x100 if case==f'deny{stage}' else 0
        return True

    def prepare(e):
        assert stages==[1,2,3,4] and not forbidden
        state['prepare'] += 1
        _, io, diag = e.r[:3]
        for i, v in enumerate((io, 15, 24000000, 8)):
            e.r[i]=v
        e.w32(e.r[13], diag)
        e.r[15]=syms['m1_sd_prepare']
        return False

    def read(a, n):
        assert not forbidden and stages[:3]==[1,2,3] and n==4
        state['accesses']+=1
        if a==DMA+12:
            if handoff:
                assert not oem['accepting'] and not oem['pending'] and not oem['dma'] and not oem['irq']
            return 1
        if handoff and a==0x300a3000:
            return gate[-1]
        if handoff and a==0x30000a30:
            return 0x60
        if handoff and a in (0x22810050,0x22810054):
            assert stages==[1,2,3,4] and regs[0x28]==0xf00 and regs[0x2c]==0xc8003
            if a==0x22810050:
                return 0xb71b0050
            timer.append((timer[-1]+12)%12000000)
            return timer[-1]
        off=a-HOST
        if handoff:
            assert gate[-1] & 3 == 3
        if handoff and off in regs:
            return regs[off]
        if handoff and off==0x40:
            return 0x27e63299  # B5 snapshot: 50 MHz base, 25 MHz timeout clock
        if off==0x20:
            i=state['fifo']; assert i<512
            state['fifo']+=4
            if i==508:
                state['status']={'late_crc':0x208002,'late_timeout':0,'rw_read_crc':0x208002}.get(case,2)
            data=state['read_data']
            v=int.from_bytes(data[i:i+4], 'little')
            if case=='rw_auto_readback' and i==0 and state['arg'] in written: v^=1
            return v
        return {0x24:0x30000|(0x100000 if handoff else 0)|(0x80000 if rw and case!='rw_locked' else 0)|
                          (0x800 if state['status']&32 and case!='read_buffer_disabled' else 0)|
                          (0x400 if state['status']&16 else 0),
                0x10:state['response'],0x30:state['status'],0x28:0,
                0x14:(6 if case=='rw_capacity' else 7)<<8,
                0x1c:0 if case=='rw_csd_version' else 1<<22,
                0x2c:0x2007,0x34:0x007f0033 if rw else 0x007f0023,
                0x38:1 if case=='preflight' else 0,0x3c:0}[off]

    def write(a,n,v,pc):
        if not emu.is_io(a):
            return
        assert not forbidden and stages[:3]==[1,2,3] and n==4
        state['accesses']+=1
        if handoff and a==0x300a3000:
            assert stages==[1,2,3]
            assert (gate[-1],v) in ((0x19003208,0x1900320a),(0x1900320a,0x1900320b))
            gate.append(v)
            return
        off=a-HOST
        if handoff:
            assert gate[-1] & 3 == 3
        if handoff and off in regs:
            if off==0x2c:
                v = 0 if v==0x01000000 else v|2
            regs[off]=v
        elif off==0x30:
            assert v in (1,2,16,32)
            state['status'] &= ~v
        elif off==4:
            state['block']=v
        elif off==8:
            state['arg']=v
        elif off==0x20:
            dst=written[targets[-1]]
            assert len(dst)<512 and not state['status']
            dst.extend(v.to_bytes(4,'little'))
            if len(dst)==512:
                state['status']=0x208002 if case=='rw_write_crc' and len(targets)==3 else 2
        else:
            assert off==12
            assert stages==[1,2,3,4]
            cmd=v>>24
            commands.append(cmd)
            state['status']=3 if cmd==7 else 1
            state['response']={8:0 if case=='open' else 0x1aa,55:32,41:0xc0ff8000,
                               3:0xabcd0000,13:0x900}.get(cmd,0)
            if cmd==41 and case=='trace_full' and commands.count(41)<17:
                state['response']=0x40ff8000
            if cmd==9:
                assert v==0x09090000 and state['arg']==0xabcd0000
                if case=='rw_csd_crc':
                    state['status']=0x28000
            if cmd==17:
                assert v==0x113a0010 and state['block']==0x10200
                lba=state['arg']
                ref_lba=middle if auto else 1234
                assert lba==ref_lba or (auto and lba==0) or report_lba<=lba<report_lba+10
                state['fifo']=0
                state['read_data']=(SECTOR if lba==ref_lba else mbr if lba==0 else
                    written.get(lba, bytes([1 if case=='rw_auto_dirty' else 0])*512))
                state['status']|=32
            if cmd==24:
                assert rw and commands.count(17)==(12 if auto else 1) and state['fifo']==512
                assert v==0x183a0000 and state['block']==0x10200
                target=state['arg']
                assert report_lba<=target<report_lba+10 and target not in written
                targets.append(target)
                written[target]=bytearray()
                state['status']|=16

    if handoff:
        def platform_hook(stage):
            def hook(e):
                assert stage==len(stages)+1
                if stage<4:
                    assert not state['accesses']
                    if stage==1:
                        assert oem['accepting'] and oem['pending']
                        oem['accepting']=False
                    elif stage==2:
                        assert not oem['accepting'] and oem['dma'] and oem['irq']
                        assert oem['pending']==['write','sync']
                        oem['pending'].clear()
                    else:
                        assert not oem['accepting'] and not oem['pending']
                        oem['dma']=oem['irq']=False
                else:
                    assert regs[0x28]==0xf00 and regs[0x38]==0 and regs[0x2c]==0xc8003
                stages.append(stage)
                e.r[0]=0
                return True
            return hook
        for i in range(3):
            emu.hooks[HOOKS+i*4]=platform_hook(i+1)
        def settle(e):
            assert stages==[1,2,3]
            stages.append(4)
            e.r[0]=1000
            e.r[15]=syms['lc_f2_wait_us']
            return False
        emu.code_hooks[HOOKS+12]=settle
    else:
        emu.hooks[HOOKS]=step
        emu.code_hooks[HOOKS+4]=prepare
    emu.pc=0
    emu.io_read,emu.log_w=read,write
    if rw:
        emu.call(syms['lc_run_card'], REPORT, CALLBACKS, PLAN, max_insn=500000)
        result=emu.r[0]
    else:
        emu.call(syms['lc_run'], REPORT, CALLBACKS, 9000, 1234, 160, 12, max_insn=100000)
    report=emu.read_bytes(REPORT,SIZE)
    w=struct.unpack('<1168I',report)
    assert sum(w)&0xffffffff==0 and w[:3]==(0x3143324c,2 if rw else 1,SIZE)
    assert not any(report[64+32*w[7]:64+128*32])
    if not w[14]:
        assert not any(report[-512:])
    if rw:
        base=[0,8,55,41,2,3,9,7,13,17]
        expected={'rw_ok':0,'rw_auto_ok':0,'rw_auto_overlap':0x104,'rw_auto_dirty':0x104,
                  'rw_auto_readback':0x105,'rw_write_crc':3,'rw_read_crc':3,'rw_locked':5,
                   'rw_mismatch':0x103,'rw_overlap':0x101,'rw_range':0x101,
                   'rw_lba_zero':0x101,'rw_ref_zero':0x101,
                   'rw_capacity':6,'rw_csd_version':5,'rw_csd_crc':3}[case]
        assert result==expected, (case,result)
        if auto:
            if case in ('rw_auto_ok','rw_auto_readback'):
                assert targets==list(range(report_lba+1,report_lba+10))+[report_lba]
                assert commands==base+[17]*11+[24,13]*10+[17]*(10 if result==0 else 1)
                assert decode(report,SECTOR,middle)['passed']
            else:
                assert not targets and commands==base+[17]*(0 if case=='rw_auto_overlap' else 2)
        elif case in ('rw_overlap','rw_range','rw_lba_zero','rw_ref_zero'):
            assert not stages and not commands and not state['prepare'] and not state['accesses']
        elif case in ('rw_capacity','rw_csd_version','rw_csd_crc'):
            assert commands==base[:7] and not targets
        elif case=='rw_ok':
            assert gate==[0x19003208,0x1900320a,0x1900320b]
            assert len(timer)==1002 and timer[-1]==12002
            assert commands==base+[24,13]*10+[17]*10
            assert targets==list(range(REPORT_LBA+1,REPORT_LBA+10))+[REPORT_LBA]
            blocks=b''.join(written[lba] for lba in sorted(written))
            assert blocks==report.ljust(5120,b'\0')
            image=bytearray(RW_SECTORS*512)
            image[450]=0x0c
            struct.pack_into('<II',image,454,1,1000)
            image[510:512]=image[1022:1024]=b'\x55\xaa'
            image[512]=0xeb
            struct.pack_into('<H',image,523,512)
            struct.pack_into('<HB',image,526,32,2)
            struct.pack_into('<II',image,544,1000,8)
            struct.pack_into('<HH',image,560,1,6)
            image[1234*512:1235*512]=SECTOR
            before=lab.out/'rw_before.img'
            after=lab.out/'rw_card.img'
            before.write_bytes(image)
            image[REPORT_LBA*512:(REPORT_LBA+10)*512]=blocks
            after.write_bytes(image)
            audit_model_card(before, after)
            bad=lab.out/'rw_card_outside_diff.img'
            image[130*512+7]=1
            bad.write_bytes(image)
            audit_model_card(before, bad, changed_lba=130)
            print('card audit: accepted model output; rejected independent change at LBA 130')
        elif case=='rw_write_crc':
            assert commands==base+[24,13]*2+[24]
            assert targets==list(range(REPORT_LBA+1,REPORT_LBA+4))
            assert REPORT_LBA not in written
        else:
            assert commands==base and not targets
    elif forbidden:
        assert not state['accesses'] and not state['prepare'] and not commands
        assert w[3:5]==(int(case[-1]) if case.startswith('deny') else 1,0x100)
    elif case=='preflight':
        assert w[3:5]==(5,7) and not commands
    elif case=='open':
        assert w[3:5]==(6,5) and commands==[0,8]
    elif case=='trace_full':
        assert w[3:5]==(6,0x102) and w[8]==0 and w[7]==126 and commands[-1]==13
        assert commands.count(41)==17 and 17 not in commands and not state['fifo']
    elif case=='read_buffer_disabled':
        # SDH_STATUS reports ready, but PRESENT never enables the data port.
        assert commands==[0,8,55,41,2,3,7,13,17]
        assert w[3:5]==(7,2) and not w[14] and not state['fifo']
        assert not targets and not written
    else:
        assert commands==[0,8,55,41,2,3,7,13,17]
        assert w[3:5]==(7,{'normal':0,'late_crc':3,'late_timeout':2}[case])
        assert w[14]==state['fifo']==512 and report[-512:]==SECTOR
        assert not targets and not written
    (lab.out/f'{case}.bin').write_bytes(report)
    print(f'{case}: stage={w[3]} result={w[4]} commands={commands}')


if __name__=='__main__':
    body,syms=build()
    for case in ('deny1','deny2','deny3','deny4','no_proof','preflight','open','trace_full','normal','read_buffer_disabled',
                 'late_crc','late_timeout',
                 'rw_ok','rw_write_crc','rw_read_crc','rw_locked','rw_mismatch','rw_overlap','rw_range',
                  'rw_capacity','rw_csd_version','rw_csd_crc','rw_lba_zero','rw_ref_zero',
                  'rw_auto_ok','rw_auto_overlap','rw_auto_dirty','rw_auto_readback'):
        run(body,syms,case)
    (lab.out/'reference.bin').write_bytes(SECTOR)
