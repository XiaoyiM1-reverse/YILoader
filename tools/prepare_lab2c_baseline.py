"""Arm a new offline image of a dedicated test card without touching a device."""
import argparse
import json
import os
from pathlib import Path
import shutil

from check_lab2c_layout import check_layout, read_layout
from lab2c_reference import local_path


def prepare(image, output, source_lba, report_lba):
    image, output = local_path(image), local_path(output)
    if image.is_symlink():
        raise ValueError('input must be a regular offline image, not a symlink')
    read_layout(image, source_lba, report_lba, unarmed=True)
    magic = b'LAB2C-REFERENCE\0'
    reference = magic + os.urandom(512 - len(magic))
    with image.open('rb') as src, output.open('xb') as dest:
        shutil.copyfileobj(src, dest, 1024 * 1024)
        dest.seek(source_lba * 512)
        dest.write(reference)
    return check_layout(output, source_lba, report_lba)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path, help='unarmed whole-card image')
    parser.add_argument('output', type=Path, help='new prepared baseline image')
    parser.add_argument('--source-lba', type=lambda n: int(n, 0), required=True)
    parser.add_argument('--report-lba', type=lambda n: int(n, 0), required=True)
    args = parser.parse_args()
    try:
        layout = prepare(args.image, args.output, args.source_lba, args.report_lba)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(layout, indent=2))


if __name__ == '__main__':
    main()
