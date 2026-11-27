"""Guard USB recovery using temporary sysfs files; never access real USB devices."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('usb_recover', Path(__file__).with_name('nubert-usb-recover.py'))
usb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usb)


class USBRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.devices = self.root / 'usb'
        self.device = self.devices / '1-4.4'
        self.alsa = self.root / 'asound'
        files = {'idVendor': '2fc6', 'idProduct': 'f801', 'busnum': '1', 'devnum': '11',
                 'authorized': '1', 'power/control': 'on', 'power/runtime_status': 'active'}
        for name, value in files.items():
            path = self.device / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value)
        (self.device / '1-4.4:1.0/sound/card0').mkdir(parents=True)
        self.pcm = self.alsa / 'card0/pcm0p/sub0/status'
        self.pcm.parent.mkdir(parents=True)
        self.pcm.write_text('closed\n')
        self.graph = [{'id': 43, 'type': 'PipeWire:Interface:Device', 'info': {
            'props': {'api.alsa.card': 0, 'device.bus': 'usb', 'device.vendor.id': '0x2fc6',
                      'device.product.id': '0xf801'},
            'params': {'Profile': [{'name': 'output:analog-stereo'}]}}}]
        self.patches = [patch.object(usb, 'USB', self.devices), patch.object(usb, 'ALSA', self.alsa)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def inspect(self):
        with patch.object(usb, 'desktop_run', return_value=json.dumps(self.graph)):
            return usb.inspect(1000)

    def test_absent_duplicate_and_profile_off_refuse(self):
        self.device.joinpath('idVendor').write_text('0000')
        with self.assertRaisesRegex(ValueError, 'found 0'):
            self.inspect()
        self.device.joinpath('idVendor').write_text('2fc6')
        duplicate = self.devices / '1-5'
        duplicate.mkdir()
        (duplicate / 'idVendor').write_text('2fc6')
        (duplicate / 'idProduct').write_text('f801')
        with self.assertRaisesRegex(ValueError, 'found 2'):
            self.inspect()
        (duplicate / 'idVendor').unlink()
        self.graph[0]['info']['params']['Profile'][0]['name'] = 'off'
        with self.assertRaisesRegex(ValueError, 'profile'):
            self.inspect()

    def test_healthy_busy_and_unauthorized_refuse(self):
        state = self.inspect()
        usb.require_recoverable(state)
        for key, value in (('nodes', [{'name': usb.TARGET, 'state': 'suspended'}]),
                           ('pcm', {'capture': 'state: RUNNING'}), ('authorized', '0')):
            with self.assertRaises(ValueError):
                usb.require_recoverable(dict(state, **{key: value}))

    def test_recovery_restores_authorization_on_interrupt(self):
        state = self.inspect()
        def sleep(seconds):
            if seconds == 1:
                self.assertEqual((self.device / 'authorized').read_text().strip(), '0')
                raise KeyboardInterrupt
        with patch.object(usb, 'desktop_run'), patch.object(usb, 'inspect', return_value=state), \
                patch.object(usb.time, 'sleep', side_effect=sleep):
            with self.assertRaises(KeyboardInterrupt):
                usb.recover(1000)
        self.assertEqual((self.device / 'authorized').read_text().strip(), '1')

    def test_session_failure_and_identity_change_never_write(self):
        state = self.inspect()
        with patch.object(usb, 'desktop_run', side_effect=ValueError('locked')):
            with self.assertRaises(ValueError):
                usb.recover(1000)
        with patch.object(usb, 'desktop_run'), patch.object(usb.time, 'sleep'), \
                patch.object(usb, 'inspect', side_effect=[state, dict(state, number='12')]):
            with self.assertRaisesRegex(ValueError, 'identity'):
                usb.recover(1000)
        self.assertEqual((self.device / 'authorized').read_text(), '1')

    def test_recovery_waits_for_verified_output(self):
        state = self.inspect()
        returned = dict(state, nodes=[{'name': usb.TARGET, 'state': 'suspended'}])
        with patch.object(usb, 'desktop_run'), patch.object(usb.time, 'sleep'), \
                patch.object(usb, 'inspect', side_effect=[state, state, returned]):
            usb.recover(1000)
        self.assertEqual((self.device / 'authorized').read_text().strip(), '1')


if __name__ == '__main__':
    unittest.main()
