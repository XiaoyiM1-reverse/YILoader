"""Execute a built Lab2-C RTOS task in a synthetic SDHC/OEM ARM model."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

from arm_model import Emu, STACK, STOP, UC_ARM_REG_CPSR, UC_HOOK_CODE
from decode_lab2c_rtos import decode, REF_LBA, LOG_LBA, REF_SHA256, SECTORS

BASE, SYS, HOST = 0x015da000, 0x300a3000, 0x21a00000
SYS_INITIAL, RCA = 0x19003208, 0x12340000
TRAMPOLINE = 0x00198000
OEM = (0x26c8c, 0x290d0, 0x1967ec, 0x198ecc, 0x198d44, 0x5118, 0x515c, 0x5e4c, 0x32a0)


def run(body, symbols, ref, tag, case, stage=None, revision=1):
    rw4 = stage in ('rw4','rw5')
    read2 = rw4 or stage=='read' and revision in (2,3)
    read3 = rw4 or stage=='read' and revision==3
    timer_mask = int(case[-1]) if case.startswith('timer') else None
    m = Emu()
    for address in (BASE, BASE+0x40000000):
        m.load(address, body)
    values = {0xc14010d0:1, 0xc146184c:0, 0xc1513908:0, 0xc14098a0:0,
              0xc1594ca3:0, 0xc1574808:0, 0xc15747d4:0, 0xc09d929c:3,
              0xc1594c4c:SECTORS, 0xc1594cb5:1, 0xc1594cb8:SECTORS,
              0xc1594c48:0, 0xc1594cd0:RCA>>16}
    for address, value in values.items():
        m.load(address, struct.pack('<I', value))
    m.load(0x415ca5b4, struct.pack('<I', 100))
    sys_gate = SYS_INITIAL
    saved = {4:0x10000, 8:0x778899aa, 0x34:0x101, 0x38:0x201}
    regs = {**saved, 0x28:0x100, 0x2c:7}
    locked = dispatch = stopped = False
    present, status, ticks, fifo_at, response = 0x1b0000, 0, 0, 0, 0x900
    if rw4:
        present = 0x1ff0000 if case!='protected' else 0x1f70000
        saved.update({0x34:0xc0,0x38:0x40,0x2c:0xc0007 if case=='already_on' else 0xc0003})
        regs.update(saved)
        regs[0x28]=0xf06
    source = None
    sw_tick = 0xffffffff if case == 'wrap' else 100
    if case == 'wrap': ticks = 12000000-24
    fifo = bytearray()
    original_log = (b'occupied'+bytes(504)) if case == 'dirty' else bytes(512)
    sectors = {REF_LBA:ref, LOG_LBA:original_log}
    commands, writes, logs, oem_events, returns = [], [], {}, [], []

    def io_read(address, size):
        nonlocal ticks, status, fifo_at, sw_tick
        assert size == 4
        if address == SYS:
            return sys_gate
        if address == 0x300a900c:
            return 1
        if address == 0x22810050:
            if stage: return 0 if case=='bad_control' else 0xb71b0010
            return 0 if timer_mask is not None and locked and timer_mask&1 else 0xb71b0050
        if address == 0x22810054:
            if case != 'count_stop': ticks = (ticks+12)%12000000
            if stage and dispatch and case != 'tick_stop' and (ticks%48==0 or case=='count_stop'):
                sw_tick = (sw_tick+1)&0xffffffff
                m.w32(0x415ca5b4,sw_tick)
            return 12000000 if timer_mask is not None and locked and timer_mask&2 else ticks
        assert sys_gate == SYS_INITIAL|3 and locked and dispatch, (hex(address), hex(sys_gate))
        off = address-HOST
        if off == 0x24:
            return present | (0x800 if status&32 else 0) | (0x400 if status&16 else 0)
        if off == 0x30:
            return status
        if off == 0x10:
            return response
        if off == 0x20:
            assert source is not None and fifo_at < 512
            word, = struct.unpack_from('<I', source, fifo_at)
            fifo_at += 4
            if fifo_at == 512:
                status |= 2
            return word
        return regs[off]

    def io_write(address, size, value, pc):
        nonlocal sys_gate, status, source, fifo_at
        assert size == 4 and locked and dispatch
        assert m.cpu.reg_read(UC_ARM_REG_CPSR) & 0xff == 0x13
        writes.append((address,value))
        if address == SYS:
            assert (sys_gate, value) in [(SYS_INITIAL|x,SYS_INITIAL|y) for x,y in ((0,2),(2,3),(3,2),(2,0))]
            sys_gate = value
            return
        assert sys_gate == SYS_INITIAL|3
        off = address-HOST
        if off == 0x2c:
            assert rw4 and value in (0xc0003,0xc0007) and not regs[0x38]
            if case!='clock_stuck': regs[off]=value
        elif off == 0x30:
            assert not value & ~status
            status &= ~value
        elif off == 0x20:
            assert commands[-1] == (24,LOG_LBA) and len(fifo) < 512
            fifo.extend(struct.pack('<I',value))
            if len(fifo) == 512:
                sectors[LOG_LBA] = bytes(fifo)
                status |= 2
        elif off == 12:
            assert not status and not regs[0x38]
            if rw4: assert regs[0x2c]==0xc0007
            cmd, arg = value>>24, regs[8]
            commands.append((cmd,arg))
            status = 1
            source = None
            if cmd == 17:
                assert regs[4] == 0x10200 and value == 0x113a0010
                if case != 'read_timeout':
                    source = bytes(512) if case=='mismatch' else sectors[arg]
                    if case=='bad_back' and fifo: source=bytes(512)
                    fifo_at = 0
                    status |= 32
            elif cmd == 24:
                assert not fifo and arg == LOG_LBA and sectors[arg] == bytes(512)
                assert regs[4] == 0x10200 and value == 0x183a0000
                status |= 16
            else:
                assert cmd == 13 and arg == RCA and value == 0x0d1a0000
        else:
            assert off in saved, (hex(address), hex(value))  # no reset/clock/power mutation
            if off==0x34 and rw4:
                value &= ~0x8000
                if case=='lost_enable': value &= ~0x10
            if off==0x38 and case=='signal_stuck': value=0x40
            regs[off] = value

    def hook(cpu, address, size, _):
        nonlocal locked, dispatch, stopped
        lr = m.r[14]
        args = m.r[:3]
        assert cpu.reg_read(UC_ARM_REG_CPSR) & 0xff == 0x13
        value = 0
        if address == 0x26c8c:  # model immediate Worker callback completion
            if read3: assert oem_events and oem_events[0][0]=='take' and not logs
            assert not locked and not dispatch and args[2] == 4
            returns.append(lr)
            m.r[0], m.r[14], m.pc = args[1], TRAMPOLINE, args[0]
            return
        if address == TRAMPOLINE:
            lr = returns.pop()
        elif address == 0x290d0:
            assert not locked and not dispatch and args[2] == 512
            name = m.read_bytes(args[0],14).split(b'\0')[0].decode('ascii')
            assert name not in logs
            logs[name] = m.read_bytes(args[1],512)
            oem_events.append(('save',name))
            value = 1
        elif address == 0x198ecc:
            assert not locked and not dispatch and args == [3,1,0]
            locked = case != 'deny_lock'
            value = 0 if locked else 1
            oem_events.append(('take',value))
        elif address == 0x1967ec:
            assert timer_mask is not None and not locked and not dispatch and args[0] == 20
            m.w32(0x415ca5b4,120)
        elif address == 0x198d44:
            assert locked and args[:2] == [3,1] and sys_gate == SYS_INITIAL
            assert all(regs[k] == saved[k] for k in saved)
            locked = False
            oem_events.append(('give',0))
        elif address == 0x5118:
            assert locked and not dispatch
            dispatch = True
            oem_events.append(('dispatch_off',0))
        elif address == 0x515c:
            assert dispatch and not locked
            dispatch = False
            oem_events.append(('dispatch_on',0))
        elif address == 0x5e4c:
            assert args[0] in (45,53,43)
        elif address == 0x32a0:
            assert not locked and not dispatch
            stopped = True
            cpu.emu_stop()
            return
        else:
            raise AssertionError(f'unexpected OEM hook {address:#x}')
        m.r[0], m.pc = value, lr

    m.io_read, m.log_w = io_read, io_write
    for address in (*OEM,TRAMPOLINE):
        m.load(address, bytes(4))
        m.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
    m.r[13], m.r[14] = STACK-0x20, STOP
    # At 12 counts/sample the 1,200,000-count deadline takes 100k polls.
    m.cpu.emu_start(symbols['task'],STOP,count=20000000 if read2 and case=='read_timeout' else 4000000)
    assert stopped and not returns and not status and sys_gate == SYS_INITIAL
    assert sectors[REF_LBA] == ref
    if rw4:
        name=rf'\LC2RW{revision}.BIN'
        assert list(logs)==[name]
        post=decode(logs[name],tag=tag,kind='post')
        if revision==4 and case=='normal':
            assert post['result']==0x106 and post['restored'] and not commands
            print('RW4 masked bit15 reproduces 0x106'); return
        if case in ('lost_enable','signal_stuck'):
            assert post['result']==(0x113 if case=='lost_enable' else 0x112) and not commands
        ok=case in ('normal','wrap','tick_stop','already_on')
        assert post['passed']==ok and post['revision']==revision, post
        if ok or case=='bad_back':
            assert commands==[(13,RCA),(17,REF_LBA),(17,LOG_LBA),(13,RCA),(24,LOG_LBA),(13,RCA),(17,LOG_LBA),(13,RCA)],commands
            assert len(fifo)==512 and fifo_at==512
            assert decode(ref+sectors[LOG_LBA],tag=tag)['verdict']=='raw_write_evidence'
            assert post['restored'] and post['result']==(0 if ok else 0x10b)
        else:
            assert not fifo and sectors[LOG_LBA]==original_log and all(cmd!=24 for cmd,arg in commands)
            if case in ('clock_stuck','count_stop','bad_control','deny_lock'): assert not commands
        print(case,hex(post['result']),[c for c,a in commands],post['clock_final'])
        return
    if stage:
        names = {'window':('LC2WPRE','LC2WIN'),'probe':('LC2HPRE','LC2HOST'),'read':('LC2RPRE','LC2READ')}
        if read2: names['read']=('LC2R2PRE','LC2RD2')
        pre_name, post_name = ('\\'+s+'.BIN' for s in names[stage])
        if read3:
            post_name = r'\LC2RD3.BIN'
            assert list(logs)==[post_name] and oem_events[-1]==('save',post_name)
            assert decode(logs[post_name],tag=tag)['revision']==3
        else:
            assert list(logs)==[pre_name,post_name]
            assert decode(logs[pre_name],tag=tag)['phase']==1
        post = decode(logs[post_name],tag=tag,kind='post')
        success = case in ('normal','wrap') or (read2 and case=='tick_stop')
        assert post['stage']==stage and post['passed']==success, post
        if read2 and case=='tick_stop': assert post['held_tick_delta']==0
        assert sectors[LOG_LBA]==original_log
        if case in ('count_stop','bad_control','deny_lock') or (case=='tick_stop' and not read2) or stage=='window':
            assert not writes and not commands
        elif stage=='probe':
            assert [a for a,v in writes]==[SYS]*4 and not commands
        else:
            assert commands==[(13,RCA),(17,REF_LBA),(13,RCA)]
            assert post['reference_matched']==success and post['restored']
            if success: assert fifo_at==512
        print(f'{stage}/{case}: {post["verdict"]}, result=0x{post["result"]:x}, commands={commands}; OEM exit')
        return
    if timer_mask is not None:
        assert not commands and not writes and sectors[LOG_LBA] == original_log
        assert list(logs) == [r'\LC2TPRE.BIN',r'\LC2TMR.BIN']
        assert decode(logs[r'\LC2TPRE.BIN'],tag=tag)['phase'] == 1
        post = decode(logs[r'\LC2TMR.BIN'],tag=tag,kind='post')
        t = post['timer']
        assert t['oem_tick_delta'] == 20 and t['wait_result'] == 0
        assert t['control_mismatch'] == bool(timer_mask&1) and t['count_out_of_range'] == bool(timer_mask&2)
        assert post['result'] == (0x107 if timer_mask else 0) and not post['passed']
        print(f'{case}: zero MMIO writes and SD commands, diagnostic and OEM exit verified')
        return
    assert oem_events[0] == ('save',r'\LC2PRE.BIN')
    pre = decode(logs[r'\LC2PRE.BIN'],tag=tag)
    assert pre['phase'] == 1 and pre['flags'] == '0x00000000'
    assert oem_events[-1] == ('save',r'\LC2POST.BIN')
    post = decode(logs[r'\LC2POST.BIN'],tag=tag,kind='post')
    prefix = [(13,RCA),(17,REF_LBA),(17,LOG_LBA)]
    if case == 'normal':
        assert commands == prefix+[(24,LOG_LBA),(13,RCA),(17,LOG_LBA),(13,RCA)], commands
        assert decode(ref+sectors[LOG_LBA],tag=tag)['verdict'] == 'raw_write_evidence'
        assert post['passed']
    elif case == 'dirty':
        assert commands == prefix+[(13,RCA)] and not fifo
        assert post['phase'] == 7 and post['result'] == 0x10a and post['flags'] == '0x00000009'
        assert sectors[LOG_LBA] == original_log
    else:
        assert not commands and not writes and post['phase'] == 2 and post['result'] == 0x102
    print(f'{case}: commands={commands} phase={post["phase"]} result={post["result"]:#x} '
          f'flags={post["flags"]}, OEM task exit reached')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('image', type=Path, help='built M1PLUS.BIN')
    p.add_argument('reference', type=Path, help='verified 512-byte host reference copy')
    p.add_argument('--package', type=Path, help='optional legacy ZIP; default: adjacent MANIFEST.json')
    args = p.parse_args()
    from zipfile import ZipFile
    body, ref = args.image.read_bytes(), args.reference.read_bytes()
    assert len(ref) == 512 and hashlib.sha256(ref).hexdigest() == REF_SHA256
    if args.package:
        with ZipFile(args.package) as z:
            manifest = json.loads(z.read('MANIFEST.json'))
            assert z.read('M1PLUS.BIN') == body
    else:
        manifest = json.loads(args.image.with_name('MANIFEST.json').read_text(encoding='utf8'))
    assert len(body) == manifest['image_bytes'] and hashlib.sha256(body).hexdigest() == manifest['image_sha256']
    assert not sum(struct.unpack(f'<{len(body)//4}I',body)) & 0xffffffff
    elf = args.image.with_name('lab2c_rtos.elf')
    syms = subprocess.check_output(['arm-none-eabi-nm','-n',str(elf)],text=True)
    symbols = {name:int(addr,16) for addr,name in re.findall(r'^([\da-f]+) \w (\S+)$',syms,re.M)}
    assert BASE+32 <= symbols['task'] < symbols['__image_end'] == BASE+len(body)
    assert args.image.with_name('lab2c_rtos.bin').read_bytes() == body[32:]
    mode = manifest.get('mode')
    stage = mode if mode in ('window','probe','read','rw4','rw5') else None
    cases = ('timer0','timer1','timer2','timer3') if mode == 'timer-diagnostic' else ('normal','deny_lock','dirty')
    if stage:
        cases = ('normal','wrap','tick_stop','count_stop','bad_control','deny_lock')
        if stage=='read': cases += ('mismatch','read_timeout')
        if stage=='rw4': cases=('normal',)
        if stage=='rw5': cases += ('mismatch','read_timeout','dirty','protected','clock_stuck','already_on','bad_back','lost_enable','signal_stuck')
    for case in cases:
        run(body,symbols,ref,int(manifest['tag'],0),case,stage,manifest.get('revision',1))


if __name__ == '__main__':
    main()
