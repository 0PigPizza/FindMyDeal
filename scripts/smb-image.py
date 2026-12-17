#!/usr/bin/env python3
"""Read or write an image on an SMB share, keeping credentials off argv."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid


def main(request):
    settings = request['settings']
    with tempfile.TemporaryDirectory(prefix='fmd-smb-') as temp:
        if settings.get('username'):
            auth = os.path.join(temp, 'auth')
            with open(auth, 'w', encoding='utf-8') as stream:
                os.chmod(auth, 0o600)
                stream.write('username = ' + settings['username'] + '\npassword = ' + settings['password'] + '\n')
                if settings.get('domain'):
                    stream.write('domain = ' + settings['domain'] + '\n')
            authentication = ['-A', auth]
        else:
            authentication = ['-N']
        def call(command, data=None):
            result = subprocess.run(['smbclient', settings['share'], *authentication, '-q', '-c', command], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            if result.returncode or b'NT_STATUS_' in result.stderr or result.stdout.startswith(b'NT_STATUS_'):
                raise RuntimeError('Could not access the SMB share.')
            return result.stdout
        if request['operation'] == 'check':
            call('pwd')
            return {}
        key = request['key']
        if not re.fullmatch('[a-f0-9]{64}', key):
            raise ValueError('Invalid image key.')
        remote = 'findmydeal-image-' + key + '.jpg'
        if request['operation'] == 'delete':
            # A previous attempt may have deleted the file before its database update.
            try:
                call('get ' + remote + ' -')
            except RuntimeError:
                # Only ignore a missing file, not a disconnected or inaccessible share.
                result = subprocess.run(['smbclient', settings['share'], *authentication, '-q', '-c', 'ls ' + remote], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                if b'NT_STATUS_NO_SUCH_FILE' in result.stdout + result.stderr or b'NT_STATUS_OBJECT_NAME_NOT_FOUND' in result.stdout + result.stderr:
                    return {}
                raise
            call('del ' + remote)
            return {}
        if request['operation'] == 'put':
            data = base64.b64decode(request['data'], validate=True)
            if hashlib.sha256(data).hexdigest() != key:
                raise ValueError('Image checksum mismatch.')
            try:
                existing = call('get ' + remote + ' -')
                if hashlib.sha256(existing).hexdigest() == key:
                    return {}
            except RuntimeError:
                pass
            # Never overwrite an existing content-addressed image. A failed transfer
            # must not damage another listing already using the same image.
            temporary = remote + '.' + uuid.uuid4().hex + '.partial'
            try:
                call('put - ' + temporary, data)
                uploaded = call('get ' + temporary + ' -')
                if hashlib.sha256(uploaded).hexdigest() != key:
                    raise RuntimeError('The SMB image failed upload verification.')
                try:
                    call('rename ' + temporary + ' ' + remote)
                except RuntimeError:
                    # Another transfer may have created the same immutable key.
                    pass
                final = call('get ' + remote + ' -')
                if hashlib.sha256(final).hexdigest() != key:
                    raise RuntimeError('The SMB image failed final verification.')
            finally:
                try:
                    call('del ' + temporary)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
            return {}
        if request['operation'] != 'get':
            raise ValueError('Invalid storage operation.')
        data = call('get ' + remote + ' -')
        if hashlib.sha256(data).hexdigest() != key:
            raise RuntimeError('The SMB image is missing or failed verification.')
        return {'data': base64.b64encode(data).decode('ascii')} if request['operation'] == 'get' else {}


if __name__ == '__main__':
    try:
        print(json.dumps(main(json.load(sys.stdin))))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
