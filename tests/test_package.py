#!/usr/bin/env python3
"""Packaging checks without installing anything or touching system services."""
import importlib.util
import io
import os
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('package_deb', ROOT / 'tools/package_deb.py')
pkg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pkg)


class ArchiveTests(unittest.TestCase):
    def test_reproducible_archive_and_inventory(self):
        payload = {'usr/share/xqz-iv01/example': (b'hello\n', 0o644),
                   'usr/share/APPLaunch/bin/xqz-display': (b'#!/bin/sh\n', 0o755)}
        controls = pkg.control_files(payload)
        first = pkg.deb_bytes(payload, controls, 1760000000)
        second = pkg.deb_bytes(dict(reversed(list(payload.items()))), controls, 1760000000)
        self.assertEqual(first, second)
        self.assertEqual(first[:8], b'!<arch>\n')
        cursor = 8
        members = {}
        while cursor < len(first):
            header = first[cursor:cursor + 60]
            self.assertEqual(header[-2:], b'`\n')
            size = int(header[48:58])
            name = header[:16].decode().strip().rstrip('/')
            members[name] = first[cursor + 60:cursor + 60 + size]
            cursor += 60 + size + size % 2
        self.assertEqual(list(members), ['debian-binary', 'control.tar.gz', 'data.tar.gz'])
        self.assertEqual(members['debian-binary'], b'2.0\n')
        for name, expected in [('control.tar.gz', controls), ('data.tar.gz', payload)]:
            self.assertEqual(members[name][3], 0)  # gzip contains no filename
            self.assertEqual(struct.unpack_from('<I', members[name], 4)[0], 1760000000)
            with tarfile.open(fileobj=io.BytesIO(members[name]), mode='r:gz') as archive:
                actual = {}
                for entry in archive:
                    self.assertEqual((entry.uid, entry.gid, entry.mtime), (0, 0, 1760000000))
                    self.assertFalse(entry.mode & 0o6000)
                    self.assertTrue(entry.isdir() or entry.isfile())
                    if entry.isfile():
                        actual[entry.name.removeprefix('./')] = (archive.extractfile(entry).read(), entry.mode)
                self.assertEqual(actual, expected)

    def test_control_metadata_and_maintainer_modes(self):
        controls = pkg.control_files({})
        text = controls['control'][0].decode()
        self.assertIn('Package: xqz-iv01\nVersion: 0.1.0\nArchitecture: arm64\n', text)
        self.assertIn('Depends: ' + pkg.DEPENDS + '\n', text)
        for script in ('postinst', 'prerm', 'postrm'):
            self.assertEqual(controls[script][1], 0o755)


class MaintainerTests(unittest.TestCase):
    def execute(self, script, action, matched=True, enabled='enabled', offline=False,
                heartbeat_exec='/usr/bin/python3 /usr/local/bin/xqz-heartbeat.py'):
        with tempfile.TemporaryDirectory(prefix='xqz-package-test-') as directory:
            root = Path(directory)
            log = root / 'log'
            commands = {
                'systemctl': '''printf 'systemctl %s\\n' "$*" >> "$TEST_LOG"
case "$1 $2" in
 'cat xqz-heartbeat.service') [ "$MATCHED" = 1 ] && printf 'ExecStart=%s\\n' "$HEARTBEAT_EXEC" ;;
 'cat xqz-display-settings.service') [ "$MATCHED" = 1 ] && echo 'ExecStart=/usr/bin/python3 /usr/share/APPLaunch/apps/xqz-display/controller.py watch' ;;
 'is-enabled xqz-heartbeat.service') echo "$ENABLED" ;;
esac
exit 0
''',
                'python3': 'printf "python3 %s\\n" "$*" >> "$TEST_LOG"\n/bin/cat >> "$TEST_LOG"\n',
                'udevadm': 'printf "udevadm %s\\n" "$*" >> "$TEST_LOG"\n',
                'getent': 'echo "device:x:1000:1000:Device:/home/device:/bin/sh"\n',
                'timeout': 'printf "timeout %s\\n" "$*" >> "$TEST_LOG"\n[ "$OFFLINE" != 1 ]\n',
            }
            for name, body in commands.items():
                command = root / name
                command.write_text('#!/bin/sh\n' + body)
                command.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'],
                       TEST_LOG=str(log), MATCHED=str(int(matched)), ENABLED=enabled,
                       OFFLINE=str(int(offline)), HEARTBEAT_EXEC=heartbeat_exec)
            result = subprocess.run(['/bin/sh', str(ROOT / 'packaging' / script), action],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return log.read_text() if log.exists() else '', result.stderr

    def test_migration_captures_boot_before_stopping(self):
        log, _ = self.execute('postinst', 'configure', enabled='disabled')
        self.assertLess(log.index('is-enabled'), log.index('stop xqz-heartbeat.service'))
        self.assertIn('disable xqz-display-settings.service', log)
        self.assertIn('ConditionPathExists=!/usr/share/xqz-iv01/heartbeat.py', log)
        self.assertIn('/etc/systemd/system/xqz-heartbeat.service.d/xqz-iv01-migration.conf', log)
        self.assertEqual(log.count('systemctl daemon-reload'), 1)
        self.assertLess(log.index('ConditionPathExists='), log.index('systemctl daemon-reload'))
        self.assertIn('XQZ_BOOT_DEFAULT=0', log)
        self.assertIn('--action=change --subsystem-match=usb --attr-match=idVendor=054c --attr-match=idProduct=0e48', log)
        self.assertNotIn('xqz-desktop', log)

    def test_original_device_unbuffered_python_heartbeat_is_migrated(self):
        log, _ = self.execute('postinst', 'configure', enabled='disabled',
                              heartbeat_exec='/usr/bin/python3 -u /usr/local/bin/xqz-heartbeat.py')
        self.assertLess(log.index('is-enabled'), log.index('stop xqz-heartbeat.service'))
        self.assertIn('disable xqz-heartbeat.service', log)
        self.assertIn('ConditionPathExists=!/usr/share/xqz-iv01/heartbeat.py', log)
        self.assertIn('systemctl daemon-reload', log)
        self.assertIn('XQZ_BOOT_DEFAULT=0', log)

    def test_unrelated_units_are_untouched_and_offline_is_graceful(self):
        log, stderr = self.execute('postinst', 'configure', matched=False, offline=True)
        self.assertNotIn('systemctl stop', log)
        self.assertNotIn('systemctl disable', log)
        self.assertIn('XQZ_BOOT_DEFAULT=1', log)
        self.assertIn('offline', stderr)

    def test_guard_lifecycle_preserves_admin_edits(self):
        with tempfile.TemporaryDirectory(prefix='xqz-guard-test-') as directory:
            guard = Path(directory) / 'legacy.service.d/xqz-iv01-migration.conf'
            original = '/etc/systemd/system/xqz-heartbeat.service.d/xqz-iv01-migration.conf'
            def execute_guard(script):
                text = (ROOT / 'packaging' / script).read_text()
                code = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
                exec(compile(code.replace(original, str(guard)), script, 'exec'), {})
            execute_guard('postinst')
            self.assertEqual(guard.read_text(), '[Unit]\nConditionPathExists=!/usr/share/xqz-iv01/heartbeat.py\n')
            execute_guard('postinst')
            execute_guard('postrm')
            self.assertFalse(guard.exists())
            guard.write_text('# administrator replacement\n')
            execute_guard('postrm')
            self.assertTrue(guard.exists())
            with self.assertRaises(SystemExit):
                execute_guard('postinst')

    def test_upgrade_does_not_stop_user_services(self):
        log, _ = self.execute('prerm', 'upgrade')
        self.assertEqual(log, '')


if __name__ == '__main__':
    unittest.main()
