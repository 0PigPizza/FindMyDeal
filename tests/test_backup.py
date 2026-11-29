import importlib.util
import io
import pathlib
import sqlite3
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('backup_script', pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'backup.py')
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)

class BackupTest(unittest.TestCase):
    def test_archive_contains_database_settings_and_consistent_profile(self):
        with tempfile.TemporaryDirectory(prefix='backup test ') as temp:
            data = pathlib.Path(temp) / '.data'
            data.mkdir()
            (data / 'ai-settings.json').write_text('{"model":"test"}')
            (data / 'backup-settings.json').write_text('{"password":"secret"}')
            profile = data / 'profiles' / 'marketplace'
            profile.mkdir(parents=True)
            db = sqlite3.connect(profile / 'cookies.sqlite')
            db.execute('create table cookies (value text)')
            db.execute("insert into cookies values ('cookie')")
            db.commit()
            def fake_run(command, **kwargs):
                if command[0] == 'mariadb-dump':
                    kwargs['stdout'].write(b'CREATE TABLE example (id INT);')
                    return None
                self.assertEqual(command[0], 'smbclient')
                self.assertNotIn('secret', str(command))
                self.assertIn('"' + str(data), command[-1])
                archive = next(data.glob('backup-*/backup.tar.gz'))
                with tarfile.open(archive) as tar:
                    names = tar.getnames()
                    self.assertIn('database.sql', names)
                    self.assertIn('data/ai-settings.json', names)
                    self.assertIn('data/profiles/marketplace/cookies.sqlite', names)
                    self.assertNotIn('data/backup-settings.json', names)
                    self.assertEqual(tar.extractfile('database.sql').read(), b'CREATE TABLE example (id INT);')
                class Result:
                    stdout = b'attributes: A'
                    stderr = b''
                return Result()
            with patch.object(backup, 'DATA', data), patch.object(backup, 'run', side_effect=fake_run):
                name = backup.backup({'share': '//server/share', 'username': 'user', 'password': 'secret'})
            self.assertTrue(name.endswith('.tar.gz'))
            self.assertEqual(list(data.glob('backup-*')), [data / 'backup-settings.json'])
            db.close()
