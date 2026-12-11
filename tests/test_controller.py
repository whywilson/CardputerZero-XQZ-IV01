import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('xqz_controller', Path(__file__).parents[1] / 'controller.py')
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


class UserServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / 'home'
        self.data = Path(self.temp.name) / 'data'
        self.home.mkdir()
        (self.data / 'systemd/user').mkdir(parents=True)
        for unit in c.USER_UNITS:
            (self.data / 'systemd/user' / unit).write_text('[Service]\nExecStart=/usr/bin/true\n')
        self.calls = []
        self.patches = [patch.object(c, 'DATA', self.data),
                        patch.object(c, 'CONFIG', self.home / '.config/xqz-display/settings.json'),
                        patch.object(c.Path, 'home', return_value=self.home),
                        patch.object(c, 'userctl', side_effect=self.record)]
        for p in self.patches:
            p.start()

    def record(self, *args, **kwargs):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, '', '')

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_disabled_boot_preference_survives_setup_and_status_retries(self):
        with patch.dict(os.environ, {'XQZ_BOOT_DEFAULT': '0'}):
            c.setup_services()
        self.assertNotIn(('enable', '--now', c.SERVICE), self.calls)
        self.assertIn(('enable', '--now', c.SETTINGS_SERVICE), self.calls)
        for unit in c.USER_UNITS:
            self.assertEqual((self.home / '.config/systemd/user' / unit).resolve(),
                             (self.data / 'systemd/user' / unit).resolve())
        self.calls.clear()
        with patch.dict(os.environ, {'XQZ_BOOT_DEFAULT': '1'}):
            c.setup_services()
        self.assertEqual(self.calls, [])

    def test_setup_preserves_unrelated_existing_unit(self):
        folder = self.home / '.config/systemd/user'
        folder.mkdir(parents=True)
        target = folder / c.SERVICE
        target.write_text('administrator configuration')
        with self.assertRaisesRegex(RuntimeError, 'different source'):
            c.setup_services()
        self.assertEqual(target.read_text(), 'administrator configuration')

    def test_teardown_removes_only_own_unit_links(self):
        c.setup_services()
        folder = self.home / '.config/systemd/user'
        (folder / c.SETTINGS_SERVICE).unlink()
        admin = self.home / 'admin.service'
        admin.write_text('custom')
        (folder / c.SETTINGS_SERVICE).symlink_to(admin)
        c.teardown_services()
        self.assertFalse((folder / c.SERVICE).is_symlink())
        self.assertTrue((folder / c.SETTINGS_SERVICE).is_symlink())
        self.assertEqual(admin.read_text(), 'custom')


class DisplayTests(unittest.TestCase):
    def test_unsupported_or_injected_mode_has_no_display_side_effect(self):
        output = {'name': 'HDMI-A-1', 'modes': [{'width': 1280, 'height': 720, 'refresh': 60000}]}
        with patch.object(c, 'output', return_value=output), patch.object(c, 'display_command') as command:
            for mode in ['9999x9999@60', '1280x720@60; touch /tmp/unwanted']:
                with self.assertRaisesRegex(RuntimeError, 'not advertised'):
                    c.apply({'mode': mode})
            command.assert_not_called()

    def test_fractional_edid_refresh_matches_mode_selection(self):
        text = json.dumps([{'name': 'HDMI-A-1', 'enabled': True,
                            'modes': [{'width': 640, 'height': 480, 'refresh': 59.939999, 'current': True}]}])
        with patch.object(c, 'session_env', return_value={}), patch.object(c, 'run', return_value=subprocess.CompletedProcess([], 0, text, '')):
            output = c.outputs()[0]
        self.assertEqual(c.mode_name(output['current_mode']), '640x480@59.94')

    def test_runtime_service_commands_always_use_user_manager(self):
        with patch.object(c, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            c.power('start')
            args = run.call_args.args[0]
            self.assertEqual(args, ['systemctl', '--user', 'start', c.SERVICE])
            self.assertTrue(run.call_args.kwargs['env']['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=/run/user/'))

    def test_disabling_keeps_last_compositor_output_configured(self):
        with patch.object(c, 'load', return_value={}), patch.object(c, 'power') as power, patch.object(c, 'display_command') as display:
            c.action('disable')
        power.assert_called_once_with('stop')
        display.assert_not_called()


if __name__ == '__main__':
    unittest.main()
