"""Exercise installer ordering and backups without touching the desktop."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class SetupTest(unittest.TestCase):
    def test_install_update_check_and_failed_preflight(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / 'package with spaces'
            package.mkdir()
            source = Path(__file__).resolve().parent
            # Redirect only this test copy, keeping the real HOME untouched.
            script = (source / 'setup.sh').read_text().replace(
                '$HOME', '$INSTALL_TEST_ROOT').replace('/usr/bin/python3', str(root / 'bin/fake-python'))
            (package / 'setup.sh').write_text(script)
            for name in ('nubert-keepalive.py', 'nubert-keepalive.service'):
                (package / name).write_bytes((source / name).read_bytes())
            mockbin = root / 'bin'
            mockbin.mkdir()
            log = root / 'calls'
            wrapper = '''#!/bin/bash
printf '%s\\n' "${0##*/} $*" >> "$TEST_LOG"
if [[ ${0##*/} == fake-python && ${FAIL_CHECK:-0} == 1 ]]; then exit 1; fi
if [[ ${0##*/} == systemctl && $2 == cat ]]; then exit 1; fi
exit 0
'''
            for name in ('fake-python', 'paplay', 'pw-dump', 'loginctl', 'busctl',
                         'systemctl', 'systemd-analyze'):
                path = mockbin / name
                path.write_text(wrapper)
                path.chmod(0o755)
            env = dict(os.environ, PATH=f'{mockbin}:{os.environ["PATH"]}',
                       INSTALL_TEST_ROOT=str(root / 'user'), TEST_LOG=str(log))
            env.pop('XDG_CONFIG_HOME', None)

            def run(*args, fail=False):
                return subprocess.run(['bash', str(package / 'setup.sh'), *args],
                                      env=dict(env, FAIL_CHECK='1' if fail else '0'),
                                      capture_output=True, text=True)

            self.assertNotEqual(run(fail=True).returncode, 0)
            self.assertFalse((root / 'user').exists())
            self.assertEqual(run('--check').returncode, 0)
            self.assertFalse((root / 'user').exists())
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            installed = root / 'user/.local/bin/nubert-keepalive.py'
            self.assertEqual(installed.read_bytes(), (source / installed.name).read_bytes())
            installed.write_text('old script\n')
            self.assertEqual(run().returncode, 0)
            backups = list((root / 'user/.local/share/nubert/backups').glob('*/nubert-keepalive.py'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(), 'old script\n')
            calls = log.read_text()
            self.assertIn('systemctl --user enable --now nubert-keepalive.service', calls)
            self.assertNotIn('paplay ', calls)


if __name__ == '__main__':
    unittest.main()
