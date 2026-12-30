"""Compare hosted reservations; no inferred memory is usable by hardware."""
import argparse
import json
from pathlib import Path
import check_p1a as m


def projection(kib, growth):
    m.need(kib > 0 and growth >= 0, 'invalid budget')
    aligned = (growth + m.LINE - 1) // m.LINE * m.LINE
    end = m.SLOT + aligned + kib * 1024 + m.LINE
    return dict(slot_kib=kib, package=end-m.BASE, margin=m.F2_END-end,
                extra_before_slot=aligned, fits_linker=end <= m.F2_END,
                hardware_verified=False)


def budget(loader, module):
    host = m.check_loader(loader)
    guest = m.check_module(module)
    payload = sum(s['end'] - s['start'] for s in guest['loads'])
    # Deliberately conservative: keep guest's stack separate from the host's.
    growth = max(0, payload + m.STACK - host['host_free'])
    return dict(host_free=host['host_free'], rx_free=guest['rx_free'],
                rw_free=guest['rw_free'], baseline=[projection(k, 0) for k in (64, 96, 108, 128, 256)],
                copy_without_dedup=[projection(k, growth) for k in (64, 96, 128, 256)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('loader', type=Path)
    parser.add_argument('module', type=Path)
    args = parser.parse_args()
    print(json.dumps(budget(args.loader.read_bytes(), args.module.read_bytes()), indent=2))
