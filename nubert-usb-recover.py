#!/usr/bin/env python3
"""Inspect Nubert USB; explicitly recover a missing audio node without daemon restarts."""
import argparse
import json
import os
from pathlib import Path
import pwd
import signal
import subprocess
import sys
import time

TARGET = 'alsa_output.usb-A-125_Pro_A-125_Pro_A-125_Pro-00.analog-stereo'
USB = Path('/sys/bus/usb/devices')
ALSA = Path('/proc/asound')


def read(path):
    return path.read_text().strip()


def desktop_uid():
    uid = int(os.environ.get('SUDO_UID', '0')) if os.geteuid() == 0 else os.getuid()
    if uid < 1000:
        raise ValueError('Run from the desktop terminal; use sudo only with --recover.')
    pwd.getpwuid(uid)
    return uid


def desktop_run(uid, command):
    account = pwd.getpwuid(uid)
    kwargs = {}
    if os.geteuid() == 0:
        # Connect to the user's graph as that user, not to a root audio session.
        kwargs = dict(user=uid, group=account.pw_gid, extra_groups=[])
    result = subprocess.run(command, env={
        'PATH': '/usr/bin:/bin', 'XDG_RUNTIME_DIR': f'/run/user/{uid}',
        'DBUS_SESSION_BUS_ADDRESS': f'unix:path=/run/user/{uid}/bus',
    }, check=True, capture_output=True, text=True, timeout=15, **kwargs)
    return result.stdout


def inspect(uid):
    matches = [d for d in USB.iterdir() if (d / 'idVendor').exists()
               and read(d / 'idVendor').lower() == '2fc6'
               and read(d / 'idProduct').lower() == 'f801']
    if len(matches) != 1:
        raise ValueError(f'Expected one connected 2fc6:f801 device; found {len(matches)}. No action.')
    device = matches[0].resolve()
    cards = list(device.glob('*/sound/card[0-9]*'))
    if len(cards) != 1:
        raise ValueError('Cannot uniquely identify Nubert ALSA card; no action.')
    card = cards[0].name
    graph = json.loads(desktop_run(uid, ['/usr/bin/pw-dump']))
    devices = [o for o in graph if o.get('type') == 'PipeWire:Interface:Device'
               and str(o.get('info', {}).get('props', {}).get('api.alsa.card')) == card[4:]]
    if len(devices) != 1:
        raise ValueError('Cannot uniquely verify Nubert device in PipeWire; no action.')
    props = devices[0]['info']['props']
    if (props.get('device.bus') != 'usb'
            or int(str(props.get('device.vendor.id', '0')), 0) != 0x2fc6
            or int(str(props.get('device.product.id', '0')), 0) != 0xf801):
        raise ValueError('ALSA/PipeWire hardware mapping disagrees; no action.')
    profile = devices[0].get('info', {}).get('params', {}).get('Profile', [])
    if len(profile) != 1 or profile[0].get('name') != 'output:analog-stereo':
        raise ValueError('Nubert profile is off or different from the verified profile; no action.')
    nodes = [o for o in graph if o.get('type') == 'PipeWire:Interface:Node'
             and str(o.get('info', {}).get('props', {}).get('device.id')) == str(devices[0]['id'])]
    pcm = list((ALSA / card).glob('pcm*/sub*/status'))
    if not pcm:
        raise ValueError('Cannot inspect Nubert PCM status; no action.')
    statuses = {str(p): read(p) for p in pcm}
    return dict(device=str(device), bus=read(device / 'busnum'), number=read(device / 'devnum'),
                card=card, authorized=read(device / 'authorized'),
                control=read(device / 'power/control'), runtime=read(device / 'power/runtime_status'),
                nodes=[{'name': n['info']['props'].get('node.name'),
                        'state': n['info'].get('state')} for n in nodes], pcm=statuses)


def require_recoverable(state):
    if state['authorized'] != '1':
        raise ValueError('USB is not currently authorized; refusing to override that policy.')
    if state['nodes']:
        raise ValueError('Nubert still has a PipeWire node; refusing to disturb it.')
    if any(value != 'closed' for value in state['pcm'].values()):
        raise ValueError('Nubert playback/capture PCM is busy or unreadable; refusing recovery.')


def recover(uid):
    check = ['/usr/bin/python3', str(Path(__file__).with_name('nubert-keepalive.py').resolve()),
             '--target', TARGET, '--watch-session', '--check']
    desktop_run(uid, check)
    first = inspect(uid)
    require_recoverable(first)
    time.sleep(3)
    state = inspect(uid)
    require_recoverable(state)
    if any(first[key] != state[key] for key in ('device', 'bus', 'number', 'card')):
        raise ValueError('USB identity changed during checks; no action.')
    desktop_run(uid, check)
    device = Path(state['device'])
    if (read(device / 'idVendor') != '2fc6' or read(device / 'idProduct') != 'f801'
            or read(device / 'busnum') != state['bus']
            or read(device / 'devnum') != state['number']):
        raise ValueError('USB identity changed before recovery; no action.')
    # This is logical USB deauthorization/authorization, not a VBUS power cycle.
    # Checks reduce races but cannot atomically exclude another app opening ALSA.
    try:
        (device / 'authorized').write_text('0\n')
        time.sleep(1)
    finally:
        (device / 'authorized').write_text('1\n')
    for _ in range(10):
        time.sleep(1)
        try:
            after = inspect(uid)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if any(n['name'] == TARGET and n['state'] != 'error' for n in after['nodes']):
            print('Nubert output recreated. The session keepalive can now resolve it again.')
            return
    raise ValueError('USB reauthorized, but Nubert output did not return within 10 s; no further reset.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recover', action='store_true',
                        help='explicitly reauthorize only idle Nubert USB when all its audio nodes are missing')
    args = parser.parse_args()
    try:
        uid = desktop_uid()
        if args.recover:
            if os.geteuid() != 0:
                raise ValueError('Recovery needs root: sudo python3 nubert-usb-recover.py --recover')
            recover(uid)
        else:
            print(json.dumps(inspect(uid), indent=2))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'nubert-usb: {exc}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(main())
