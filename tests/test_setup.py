import contextlib
import importlib.util
import io
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gateway_setup', ROOT / 'setup.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / '.env.example').write_bytes((ROOT / '.env.example').read_bytes())
        self.path = self.root / '.env'

    def run_setup(self, answers):
        output = io.StringIO()
        with patch.object(setup, 'ROOT', self.root), \
                patch('builtins.input', side_effect=answers), \
                contextlib.redirect_stdout(output):
            setup.main()
        return output.getvalue()

    def configured(self):
        self.run_setup(['gateway.example.org', '', '', ''])
        return setup.read_settings(self.path.read_text())[0]

    def test_first_run_creates_private_config_and_prints_credentials(self):
        output = self.run_setup(['gateway.example.org', '', '', ''])
        values, _, _ = setup.read_settings(self.path.read_text())
        self.assertEqual(values['CLOUDSERVER_HOSTNAME'], 'gateway.example.org')
        self.assertEqual(values['CLOUDSERVER_SSH_PORT'], '2000')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        for key in ('CLOUDSERVER_SSH_USERNAME', 'CLOUDSERVER_ADMIN_PASSWORD'):
            self.assertRegex(values[key], r'^[A-Za-z][A-Za-z0-9]{31}$')
            self.assertIn(values[key], output)
            self.assertNotIn(values[key], setup.EXAMPLES)
        self.assertIn('docker compose build --pull --no-cache', output)
        self.assertIn('docker compose up -d', output)

    def test_repeat_run_leaves_file_and_credentials_unchanged(self):
        values = self.configured()
        before = self.path.read_bytes()
        before_stat = self.path.stat()
        output = self.run_setup(['', '', '', ''])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.path.stat().st_mtime_ns, before_stat.st_mtime_ns)
        self.assertEqual(self.path.stat().st_ino, before_stat.st_ino)
        self.assertIn('Configuration unchanged.', output)
        self.assertIn(values['CLOUDSERVER_SSH_USERNAME'], output)
        self.assertIn(values['CLOUDSERVER_ADMIN_PASSWORD'], output)

    def test_changes_preserve_comments_unrelated_settings_and_other_secret(self):
        before = self.configured()
        text = self.path.read_text().replace(
            'CLOUDSERVER_SSH_PORT="2000"',
            'CLOUDSERVER_SSH_PORT="2000"  # tunnel port',
        ) + '# Custom setting\nCUSTOM=${HOST_VALUE}\n'
        self.path.write_text(text)
        self.run_setup(['other.example.org', '2222', 'yes', 'no'])
        text = self.path.read_text()
        after, _, _ = setup.read_settings(text)
        self.assertEqual(after['CLOUDSERVER_HOSTNAME'], 'other.example.org')
        self.assertEqual(after['CLOUDSERVER_SSH_PORT'], '2222')
        self.assertNotEqual(after['CLOUDSERVER_SSH_USERNAME'], before['CLOUDSERVER_SSH_USERNAME'])
        self.assertEqual(after['CLOUDSERVER_ADMIN_PASSWORD'], before['CLOUDSERVER_ADMIN_PASSWORD'])
        self.assertIn('  # tunnel port', text)
        self.assertIn('# Custom setting\nCUSTOM=${HOST_VALUE}\n', text)

    def test_only_password_rotates_when_requested(self):
        before = self.configured()
        self.run_setup(['', '', 'n', 'y'])
        after, _, _ = setup.read_settings(self.path.read_text())
        self.assertEqual(after['CLOUDSERVER_SSH_USERNAME'], before['CLOUDSERVER_SSH_USERNAME'])
        self.assertNotEqual(after['CLOUDSERVER_ADMIN_PASSWORD'], before['CLOUDSERVER_ADMIN_PASSWORD'])

    def test_manual_secrets_round_trip_with_compose_escaping(self):
        password = 'manual $dollar "quotes" \\backslash and apostrophe\''
        with patch.object(setup.getpass, 'getpass', side_effect=[
            'custom_user', 'custom_user', password, password,
        ]):
            self.run_setup(['gateway.example.org', '', 'n', 'n'])
        values, _, _ = setup.read_settings(self.path.read_text())
        self.assertEqual(values['CLOUDSERVER_ADMIN_PASSWORD'], password)
        before = self.path.read_bytes()
        self.run_setup(['', '', '', ''])
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_values_are_reprompted(self):
        self.run_setup([
            'https://bad.example/', 'bad..example', 'good.example',
            '0', '65536', 'not-a-port', '2022', 'maybe', 'yes', 'yes',
        ])
        values, _, _ = setup.read_settings(self.path.read_text())
        self.assertEqual(values['CLOUDSERVER_HOSTNAME'], 'good.example')
        self.assertEqual(values['CLOUDSERVER_SSH_PORT'], '2022')

    def test_cancellation_keeps_config_unchanged(self):
        self.configured()
        before = self.path.read_bytes()
        with self.assertRaises(EOFError):
            self.run_setup(['changed.example', EOFError()])
        self.assertEqual(self.path.read_bytes(), before)

    def test_unsafe_existing_config_is_not_overwritten(self):
        for text in (
            'CLOUDSERVER_HOSTNAME="${HOST}"\n',
            'CLOUDSERVER_HOSTNAME=a\nCLOUDSERVER_HOSTNAME=b\n',
            'export CLOUDSERVER_HOSTNAME=a\n',
            'CLOUDSERVER_ADMIN_PASSWORD="unterminated\n',
        ):
            self.path.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.run_setup([])
            self.assertEqual(self.path.read_text(), text)

    def test_symlink_is_not_followed(self):
        target = self.root / 'config.env'
        target.write_text('keep this')
        self.path.symlink_to(target)
        with self.assertRaises(ValueError):
            self.run_setup([])
        self.assertEqual(target.read_text(), 'keep this')
        self.assertTrue(self.path.is_symlink())

    def test_failed_atomic_replace_keeps_original_and_cleans_temp_file(self):
        self.configured()
        before = self.path.read_bytes()
        with patch.object(setup.os, 'replace', side_effect=OSError('test failure')):
            with self.assertRaises(OSError):
                self.run_setup(['changed.example', '', '', ''])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.glob('.gateway-env-*')), [])


if __name__ == '__main__':
    unittest.main()
