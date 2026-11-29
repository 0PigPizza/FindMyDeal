#!/usr/bin/env python3
"""Create a consistent database dump and upload app data to an SMB share."""
import datetime
from contextlib import closing
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / '.data'


def run(command, **kwargs):
    result = subprocess.run(command, stdout=kwargs.pop('stdout', subprocess.PIPE), stderr=subprocess.PIPE, **kwargs)
    if result.returncode:
        raise RuntimeError('Backup command failed: ' + pathlib.Path(command[0]).name)
    return result


def backup(settings):
    DATA.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='backup-', dir=DATA) as temp:
        tmp = pathlib.Path(temp)
        sql = tmp / 'database.sql'
        args = ['mariadb-dump', '--single-transaction', '--quick', '--hex-blob', '--skip-lock-tables', '--default-character-set=utf8mb4', '--user=' + os.environ.get('DB_USER', 'findmydeal')]
        if os.environ.get('DB_SOCKET'):
            args += ['--protocol=socket', '--socket=' + os.environ['DB_SOCKET']]
        else:
            args += ['--protocol=tcp', '--host=' + os.environ.get('DB_HOST', '127.0.0.1'), '--port=' + os.environ.get('DB_PORT', '3306')]
        args += [os.environ.get('DB_NAME', 'findmydeal')]
        with sql.open('wb') as output:
            run(args, stdout=output, env={**os.environ, 'MYSQL_PWD': os.environ.get('DB_PASSWORD', '')})
        profiles = DATA / 'profiles'
        snapshot = tmp / 'profiles'
        if profiles.exists():
            for directory, dirs, files in os.walk(profiles, followlinks=False):
                dirs[:] = [name for name in dirs if name not in ('cache2', 'startupCache', 'thumbnails') and not (pathlib.Path(directory) / name).is_symlink()]
                for name in files:
                    source = pathlib.Path(directory) / name
                    if source.is_symlink() or name in ('lock', '.parentlock', 'parent.lock') or name.endswith(('-wal', '-shm', '-journal')):
                        continue
                    target = snapshot / source.relative_to(profiles)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if name.endswith('.sqlite'):
                        try:
                            with closing(sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=15)) as src, closing(sqlite3.connect(target)) as dst:
                                src.backup(dst)
                        except sqlite3.Error as exc:
                            raise RuntimeError('Could not snapshot a browser profile database.') from exc
                    else:
                        shutil.copy2(source, target)
        archive = tmp / 'backup.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            tar.add(sql, arcname='database.sql')
            for entry in sorted(DATA.glob('*.json')):
                if entry.name not in ('backup-settings.json', 'update-pending.json') and not entry.is_symlink():
                    tar.add(entry, arcname='data/' + entry.name)
            if snapshot.exists():
                tar.add(snapshot, arcname='data/profiles')
        auth = tmp / 'smb-auth'
        auth.write_text('username = ' + settings['username'] + '\npassword = ' + settings['password'] + '\n' + ('domain = ' + settings['domain'] + '\n' if settings.get('domain') else ''))
        os.chmod(auth, 0o600)
        name = 'findmydeal-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8] + '.tar.gz'
        def quote(value):
            if '\n' in value or '\r' in value:
                raise RuntimeError('Invalid local backup path.')
            return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
        command = 'put ' + quote(str(archive)) + ' ' + name + '.partial; rename ' + name + '.partial ' + name + '; allinfo ' + name
        result = run(['smbclient', settings['share'], '-A', str(auth), '-c', command], timeout=3600)
        output = (result.stdout + result.stderr).decode('utf8', 'replace')
        if 'NT_STATUS_' in output or 'Error ' in output or 'altname:' not in output.lower() and 'attributes:' not in output.lower():
            raise RuntimeError('SMB upload could not be confirmed.')
        return name


if __name__ == '__main__':
    try:
        print(json.dumps({'filename': backup(json.load(sys.stdin))}))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
