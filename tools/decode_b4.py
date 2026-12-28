"""Decode YBS4 little-endian snapshots; no device access."""
import argparse
import json
import struct
from pathlib import Path

FIELDS = dict(zip(('desc0','desc1','mux','pad','group','src','sys','dma',
                   'present','host','clock','caps'),
                  (0xc09d92b0,0xc09d92b4,0x300a0000,0x300807b0,0x300807c0,
                   0x30000a30,0x300a3000,0x300a900c,0x21a00024,0x21a00028,
                   0x21a0002c,0x21a00040)))

def interpret(f):
    src = {0:200,32:100,96:50,240:24}.get(f['src'] & 0xf1)
    cap = f['caps'] >> 8 & 255
    d = f['clock'] >> 8 & 255
    warnings = []
    if src is None or cap not in (0,src):
        warnings.append('unknown source or CAPS mismatch')
    zero_host = not any(f[k] for k in ('present','host','clock','caps'))
    if zero_host:
        warnings.append('SDHCI quartet all zero: check SYS_B bit0 and host visibility; card and power unknown')
    elif f['clock'] & 0x070000e7 != 7:
        warnings.append('clock off, reset, extended or programmable divider')
    if any(v==0xffffffff for v in f.values()) or not any(f.values()):
        warnings.append('suspect bus read')
    hz = None if warnings else src*1000000 / (2*d or 1)
    return dict(source_MHz=src, sys_bit0=f['sys']&1, zero_host=zero_host,
                caps_MHz=None if zero_host else cap, divider_code=None if zero_host else d,
                estimated_Hz=hz, timeout_code=None if zero_host else f['clock']>>16&15,
                power_code=None if zero_host else f['host']>>8&15,
                dma_bit0=f['dma']&1, card_bits=None if zero_host else f['present']>>16&3,
                mux_mask_candidate='0x9F' if (f['desc0'],f['desc1'])==(0,0x10003) else '0xDF',
                warnings=warnings)

def decode(data):
    if len(data)!=116:
        raise ValueError('expected 116 bytes')
    w=struct.unpack('<29I',data)
    if w[:2]!=(0x34534259,1) or w[3]!=12 or sum(w)&0xffffffff:
        raise ValueError('invalid B4 header or checksum')
    a,b=[dict(zip(FIELDS,w[i:i+12])) for i in (4,16)]
    return dict(cpsr=f'0x{w[2]:08X}',changed=[k for k in a if a[k]!=b[k]],
                raw={k:[f'0x{v:08X}' for v in (addr,a[k],b[k])] for k,addr in FIELDS.items()},
                frames=[interpret(a),interpret(b)])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('report',type=Path)
    args=p.parse_args()
    try:
        print(json.dumps(decode(args.report.read_bytes()),indent=2))
    except (OSError,ValueError) as e:
        p.error(str(e))
