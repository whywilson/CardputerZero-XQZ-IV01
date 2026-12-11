#!/usr/bin/env python3
"""XQZ-IV01 controls for CardputerZero's Sway/Labwc desktop via wlr-randr."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

CONFIG = Path.home() / '.config/xqz-display/settings.json'
DATA = Path('/usr/share/xqz-iv01')
SERVICE = 'xqz-iv01-heartbeat.service'
SETTINGS_SERVICE = 'xqz-iv01-settings.service'
USER_UNITS = (SERVICE, SETTINGS_SERVICE)
TRANSFORMS = ('normal', '90', '180', '270', 'flipped', 'flipped-90', 'flipped-180', 'flipped-270')
SCALES = (1.0, 1.25, 1.5, 2.0)


def run(args, check=True, timeout=8, env=None):
    p = subprocess.run(args, text=True, capture_output=True, timeout=timeout, env=env)
    if check and p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip() or f'{args[0]} failed ({p.returncode})')
    return p


def session_env():
    env = dict(os.environ)
    runtime = Path(f'/run/user/{os.getuid()}')
    env['XDG_RUNTIME_DIR'] = str(runtime)
    sockets = sorted(runtime.glob('wayland-*'))
    for sock in sockets:
        if not sock.is_socket():
            continue
        candidate = dict(env, WAYLAND_DISPLAY=sock.name)
        probe = run(['wlr-randr', '--json'], False, env=candidate)
        if probe.returncode == 0:
            data = json.loads(probe.stdout)
            if any(o.get('name') == 'HDMI-A-1' for o in data):
                return candidate
    raise RuntimeError('Desktop is not running. Select Open desktop first.')


def outputs():
    data = json.loads(run(['wlr-randr', '--json'], env=session_env()).stdout)
    for o in data:
        o['active'] = o.get('enabled', False)
        for mode in o.get('modes', []):
            mode['refresh'] = round(mode['refresh'] * 1000)
            if mode.get('current'):
                o['current_mode'] = mode
    return data


def output():
    # CardputerZero has one external HDMI connector; never select its SPI LCD.
    return next((o for o in outputs() if o['name'] == 'HDMI-A-1'), None)


def display_command(arguments):
    run(['wlr-randr', '--output', 'HDMI-A-1'] + arguments, env=session_env())


def load():
    try:
        cfg = json.loads(CONFIG.read_text())
        if not isinstance(cfg, dict):
            raise ValueError('settings must be an object')
        return cfg
    except FileNotFoundError:
        return {}


def save(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG.with_suffix('.tmp')
    temp.write_text(json.dumps(cfg, indent=2) + '\n')
    os.replace(temp, CONFIG)


def userctl(*arguments, check=True):
    runtime = f'/run/user/{os.getuid()}'
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime,
               DBUS_SESSION_BUS_ADDRESS=f'unix:path={runtime}/bus')
    return run(['systemctl', '--user', *arguments], check, timeout=12, env=env)


def setup_services():
    """Register package-owned user units without privileged runtime operations."""
    source = DATA / 'systemd/user'
    if not source.is_dir():
        raise RuntimeError('Install the XQZ-IV01 Debian package before opening the app.')
    destination = Path.home() / '.config/systemd/user'
    destination.mkdir(parents=True, exist_ok=True)
    changed = False
    for unit in USER_UNITS:
        target = destination / unit
        expected = source / unit
        if target.is_symlink() and target.resolve() == expected.resolve():
            continue
        if target.exists() or target.is_symlink():
            raise RuntimeError(f'User unit {unit} already exists with a different source.')
        target.symlink_to(expected)
        changed = True
    if changed:
        userctl('daemon-reload')
    marker = CONFIG.parent / 'services-v1'
    if not marker.exists():
        if os.environ.get('XQZ_BOOT_DEFAULT', '1') == '1':
            userctl('enable', '--now', SERVICE)
        userctl('enable', '--now', SETTINGS_SERVICE)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text('XQZ-IV01 user services configured\n')
    elif changed:
        userctl('restart', SETTINGS_SERVICE)


def teardown_services():
    userctl('disable', '--now', *USER_UNITS, check=False)
    destination = Path.home() / '.config/systemd/user'
    for unit in USER_UNITS:
        target = destination / unit
        expected = DATA / 'systemd/user' / unit
        if target.is_symlink() and target.resolve() == expected.resolve():
            target.unlink()
    marker = CONFIG.parent / 'services-v1'
    if marker.exists():
        marker.unlink()
    userctl('daemon-reload', check=False)


def service_active():
    return userctl('is-active', SERVICE, check=False).stdout.strip() == 'active'


def boot_enabled():
    return userctl('is-enabled', SERVICE, check=False).stdout.strip() == 'enabled'


def power(action):
    commands = {'start': ('start', SERVICE), 'stop': ('stop', SERVICE),
                'restart': ('restart', SERVICE),
                'boot-on': ('enable', SERVICE), 'boot-off': ('disable', SERVICE)}
    userctl(*commands[action])


def mode_name(mode):
    return f"{mode['width']}x{mode['height']}@{mode['refresh']/1000:g}"


def modes(o):
    return list(dict.fromkeys(mode_name(m) for m in o.get('modes', [])))


def apply(cfg):
    o = output()
    if not o:
        raise RuntimeError('HDMI-A-1 is not available; check the video cable.')
    mode = cfg.get('mode')
    if mode and mode not in modes(o):
        raise RuntimeError(f'Saved mode {mode} is not advertised by the connected adapter.')
    scale = float(cfg.get('scale', o.get('scale', 1)))
    transform = cfg.get('transform', o.get('transform', 'normal'))
    if scale not in SCALES or transform not in TRANSFORMS:
        raise RuntimeError('Invalid saved scale or orientation')
    arguments = ['--on']
    if mode:
        arguments += ['--mode', mode + 'Hz']
    arguments += ['--scale', f'{scale:g}', '--transform', transform]
    display_command(arguments)


def status():
    active = service_active()
    usb = any(p.read_text().strip().lower() == '054c' and
              (p.parent / 'idProduct').read_text().strip().lower() == '0e48'
              for p in Path('/sys/bus/usb/devices').glob('*/idVendor'))
    try:
        o = output() or {}
        error = ''
    except (RuntimeError, OSError, ValueError) as exc:
        o, error = {}, str(exc)
    mode = o.get('current_mode')
    return {'enabled': int(active), 'usb': int(usb), 'mode': mode_name(mode) if mode else 'No video',
            'scale': f"{o.get('scale', 1):g}", 'transform': o.get('transform', 'normal'),
            'autostart': int(boot_enabled()),
            'message': error or ('USB connected | HDMI desktop' if usb and active else
                                'Waiting for Sony USB' if active else 'External display off')}


def action(name):
    cfg = load()
    if name in ('enable', 'toggle') and (name == 'enable' or not service_active()):
        power('start')
        # The running desktop may require a moment to discover a newly awake sink.
        for attempt in range(12):
            try:
                apply(cfg)
                return 'External display enabled'
            except RuntimeError:
                if attempt == 11:
                    raise
                time.sleep(.25)
    elif name in ('disable', 'toggle'):
        # The Sony watchdog powers the panel down when its USB heartbeat stops.
        # Keep the compositor output configured so Labwc retains its last output.
        power('stop')
        return 'External display disabled'
    elif name in ('autostart-toggle', 'autostart-on', 'autostart-off'):
        enable = not boot_enabled() if name == 'autostart-toggle' else name == 'autostart-on'
        power('boot-on' if enable else 'boot-off')
        return 'Start at boot ' + ('enabled' if enable else 'disabled')
    elif name == 'desktop':
        if not service_active():
            power('start')
        try:
            session_env()
        except RuntimeError:
            if not Path('/usr/bin/gh0st-desktop').exists():
                raise RuntimeError('Start the system desktop from the device login screen first.')
            run(['systemd-run', '--user', '--unit=xqz-iv01-desktop', '--collect',
                 '/usr/bin/gh0st-desktop', 'session'])
            for attempt in range(20):
                try:
                    session_env()
                    break
                except RuntimeError:
                    if attempt == 19:
                        raise
                    time.sleep(.25)
        apply(cfg)
        return 'System desktop enabled on HDMI'
    elif name == 'reconnect':
        power('restart')
        for _ in range(12):
            try:
                apply(cfg)
                return 'Display reconnected'
            except RuntimeError:
                time.sleep(.25)
        raise RuntimeError('USB restarted; desktop output is not ready')
    else:
        o = output()
        if not o:
            raise RuntimeError('HDMI output is not available')
        # Preserve the current settings when changing a single field.
        cfg.setdefault('mode', mode_name(o['current_mode']) if o.get('current_mode') else modes(o)[0])
        cfg.setdefault('scale', o.get('scale', 1))
        cfg.setdefault('transform', o.get('transform', 'normal'))
        if name == 'mode-next':
            available = modes(o)
            current = mode_name(o['current_mode']) if o.get('current_mode') else ''
            cfg['mode'] = available[(available.index(current) + 1) % len(available)] if current in available else available[0]
        elif name == 'scale-next':
            current = float(o.get('scale', 1))
            cfg['scale'] = SCALES[(SCALES.index(current) + 1) % len(SCALES)] if current in SCALES else 1
        elif name == 'transform-next':
            current = o.get('transform', 'normal')
            cfg['transform'] = TRANSFORMS[(TRANSFORMS.index(current) + 1) % len(TRANSFORMS)]
        elif name == 'apply':
            cfg = load()
        elif name.startswith('mode='):
            cfg['mode'] = name[5:]
        elif name.startswith('scale='):
            cfg['scale'] = float(name[6:])
        elif name.startswith('transform='):
            cfg['transform'] = name[10:]
        else:
            raise RuntimeError('Unknown action')
        apply(cfg)
        save(cfg)
        return 'Display settings applied'


def watch():
    previous = None
    while True:
        try:
            env = session_env()
            active = service_active()
            o = output()
            sock = Path(env['XDG_RUNTIME_DIR']) / env['WAYLAND_DISPLAY']
            signature = (sock.stat().st_ino, active, bool(o and o.get('active')))
            if active and o and signature != previous:
                apply(load())
            previous = signature
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            print(str(exc), flush=True)
            previous = None
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='status')
    parser.add_argument('--ui', action='store_true')
    args = parser.parse_args()
    if args.action == 'teardown':
        teardown_services()
        return
    if args.action != 'watch':
        setup_services()
    if args.action == 'setup':
        print('XQZ-IV01 user services configured')
        return
    if args.action == 'watch':
        watch()
        return
    if args.action == 'status':
        data = status()
        print('\n'.join(f'{k}={v}' for k, v in data.items()) if args.ui else json.dumps(data, indent=2))
        return
    # Serialize UI, CLI and startup application of settings.
    lock_path = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')) / 'xqz-display-control.lock'
    with lock_path.open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(action(args.action))


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
