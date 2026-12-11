#!/usr/bin/env python3
"""Build the XQZ-IV01 arm64 Debian 2.0 package using Python's standard library.

Run after ./build.sh. SOURCE_DATE_EPOCH defaults to 1760000000. No staging
privileges or host dpkg tools are required; all archive owners are root.
"""
import gzip
import hashlib
import io
import math
import os
from pathlib import Path
import struct
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'xqz-iv01'
VERSION = '0.1.0'
ARCH = 'arm64'
MAINTAINER = 'Wilson <15230131+whywilson@users.noreply.github.com>'
HOMEPAGE = 'https://github.com/whywilson/CardputerZero-XQZ-IV01'
BASE = 'usr/share/APPLaunch'
APP = BASE + '/apps/xqz-display'
DATA = 'usr/share/xqz-iv01'
OUTPUT_NAME = f'{PACKAGE}_{VERSION}_{ARCH}.deb'
DEPENDS = ('libc6 (>= 2.38), libstdc++6, libgcc-s1, libfreetype6, '
           'libpng16-16t64 | libpng16-16, zlib1g, python3 (>= 3.9), '
           'python3-usb, libusb-1.0-0, wlr-randr, systemd, udev')
UDEV_RULE = ('SUBSYSTEM=="usb", ATTR{idVendor}=="054c", ATTR{idProduct}=="0e48", '
             'MODE="0660", GROUP="plugdev", TAG+="uaccess"\n')


def read_input(root, name):
    path = root / name
    if (not path.is_file() or path.is_symlink() or
            root.resolve() not in path.resolve().parents):
        raise ValueError('Expected a regular project input: ' + name)
    return path.read_bytes()


def payload_files(root=ROOT):
    entries = [
        ('dist/xqz-display', APP + '/xqz-display', 0o755),
        ('controller.py', APP + '/controller.py', 0o644),
        ('run-xqz-display', BASE + '/bin/xqz-display', 0o755),
        ('applications/xqz-display.desktop', BASE + '/applications/xqz-display.desktop', 0o644),
        ('share/images/xqz-display.png', BASE + '/share/images/xqz-display.png', 0o644),
        ('LICENSE', 'usr/share/doc/' + PACKAGE + '/copyright', 0o644),
        ('heartbeat.py', DATA + '/heartbeat.py', 0o644),
    ]
    for unit in ('xqz-iv01-heartbeat.service', 'xqz-iv01-settings.service'):
        entries.append(('packaging/systemd/user/' + unit, DATA + '/systemd/user/' + unit, 0o644))
    notices = root / 'share/licenses'
    if not notices.is_dir() or notices.is_symlink():
        raise ValueError('Missing third-party license notices: share/licenses')
    found = sorted(notices.rglob('*'))
    if not any(p.is_file() for p in found):
        raise ValueError('Third-party license notices are empty: share/licenses')
    for notice in found:
        if notice.is_symlink() or not (notice.is_dir() or notice.is_file()):
            raise ValueError('Expected a regular license notice: ' + str(notice))
        if notice.is_file():
            entries.append((notice.relative_to(root).as_posix(),
                            'usr/share/doc/' + PACKAGE + '/licenses/' +
                            notice.relative_to(notices).as_posix(), 0o644))
    payload = {target: (read_input(root, source), mode) for source, target, mode in entries}
    binary = payload[APP + '/xqz-display'][0]
    if (len(binary) < 20 or binary[:6] != b'\x7fELF\x02\x01' or
            struct.unpack_from('<H', binary, 18)[0] != 183):
        raise ValueError('dist/xqz-display must be a little-endian ELF64 AArch64 binary')
    desktop = payload[BASE + '/applications/xqz-display.desktop'][0].decode('utf-8').splitlines()
    if 'Exec=bin/xqz-display' not in desktop or 'Icon=share/images/xqz-display.png' not in desktop:
        raise ValueError('Desktop entry must reference bin/xqz-display and share/images/xqz-display.png')
    icon = payload[BASE + '/share/images/xqz-display.png'][0]
    if len(icon) < 24 or icon[:8] != b'\x89PNG\r\n\x1a\n' or icon[12:16] != b'IHDR':
        raise ValueError('App icon must be a PNG')
    payload['usr/lib/udev/rules.d/70-xqz-iv01.rules'] = (UDEV_RULE.encode(), 0o644)
    return payload


def control_files(payload, root=ROOT):
    size = math.ceil(sum(len(data) for data, _ in payload.values()) / 1024)
    control = f'''Package: {PACKAGE}
Version: {VERSION}
Architecture: {ARCH}
Maintainer: {MAINTAINER}
Section: utils
Priority: optional
Homepage: {HOMEPAGE}
Depends: {DEPENDS}
Installed-Size: {size}
Description: Sony XQZ-IV01 external display controls for CardputerZero
 Configure HDMI display modes, scaling and orientation and manage the Sony
 USB heartbeat with services running in the desktop user's systemd manager.
'''
    result = {'control': (control.encode(), 0o644)}
    result['md5sums'] = (''.join(hashlib.md5(data).hexdigest() + '  ' + name + '\n'
                               for name, (data, _) in sorted(payload.items())).encode(), 0o644)
    for script in ('postinst', 'prerm', 'postrm'):
        data = read_input(root, 'packaging/' + script)
        if not data.startswith(b'#!/bin/sh\n'):
            raise ValueError('Maintainer script must use /bin/sh: ' + script)
        result[script] = (data, 0o755)
    return result


def tar_gzip(files, epoch):
    raw = io.BytesIO()
    directories = {'.'}
    for name in files:
        directories.update(str(p) for p in Path(name).parents if str(p) != '.')
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name in sorted(directories | files.keys()):
            directory = name in directories
            entry = tarfile.TarInfo('./' if name == '.' else './' + name)
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = 'root'
            entry.mtime = epoch
            entry.mode = 0o755 if directory else files[name][1]
            if directory:
                entry.type = tarfile.DIRTYPE
                archive.addfile(entry)
            else:
                data = files[name][0]
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
    compressed = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=compressed,
                       compresslevel=9, mtime=epoch) as stream:
        stream.write(raw.getvalue())
    return compressed.getvalue()


def deb_bytes(payload, controls, epoch):
    result = bytearray(b'!<arch>\n')
    members = [('debian-binary', b'2.0\n'), ('control.tar.gz', tar_gzip(controls, epoch)),
               ('data.tar.gz', tar_gzip(payload, epoch))]
    for name, data in members:
        header = (f'{name + "/":<16}{epoch:<12}{0:<6}{0:<6}'
                  f'{"100644":<8}{len(data):<10}`\n').encode('ascii')
        if len(header) != 60:
            raise ValueError('Archive header exceeds the Debian ar field limits')
        result.extend(header)
        result.extend(data)
        if len(data) % 2:
            result.extend(b'\n')
    return bytes(result)


def main():
    epoch_text = os.environ.get('SOURCE_DATE_EPOCH', '1760000000')
    if not epoch_text.isdigit() or not 0 <= int(epoch_text) <= 0xffffffff:
        raise ValueError('SOURCE_DATE_EPOCH must fit the gzip unsigned 32-bit timestamp')
    payload = payload_files()
    archive = deb_bytes(payload, control_files(payload), int(epoch_text))
    destination = ROOT / 'dist' / OUTPUT_NAME
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.resolve() != ROOT / 'dist' / OUTPUT_NAME:
        raise ValueError('Unexpected package output path')
    destination.write_bytes(archive)
    destination.chmod(0o644)
    print(f'Built {destination}')
    print(f'{len(payload)} payload files; uid/gid 0; SOURCE_DATE_EPOCH={epoch_text}')
    print('SHA256: ' + hashlib.sha256(archive).hexdigest())


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, tarfile.TarError) as error:
        print('Packaging failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
