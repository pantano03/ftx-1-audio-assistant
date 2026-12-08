"""Signed, application-only releases. Never downloads credentials or runs installers."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from urllib.parse import urlparse
from urllib.request import Request, urlopen

PLATFORM = 'orangepi5max-jammy-arm64-v1'
PROTOCOL = 1
OPENSSL = '/usr/bin/openssl'
MAX_PAYLOAD = 20 * 1024 * 1024
FIXED_FILES = {'version.json', 'model-manifest.json', 'requirements.txt'}


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', value):
        raise ValueError('Invalid release version')
    return tuple(map(int, value.split('.')))


def allowed(name):
    return (isinstance(name, str) and (name in FIXED_FILES or
            re.fullmatch(r'[a-z][a-z0-9_]*\.py', name) is not None or
            re.fullmatch(r'licenses/[a-zA-Z0-9_.-]+\.txt', name) is not None))


def atomic(path, data, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name+'.new')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(mode)
    temporary.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)


def save(path, value):
    atomic(path, (json.dumps(value, sort_keys=True, indent=2)+'\n').encode())


def read_version(root):
    path = Path(root)/'version.json'
    if not path.exists(): return '0.0.0'
    value = json.loads(path.read_text())['version']
    version(value)
    return value


def trusted_file(path):
    info = Path(path).stat()
    if info.st_uid != 0 or info.st_mode & 0o022:
        raise ValueError('Update trust configuration must be root-owned and read-only')


def config(path='/etc/ftx-assistant-updates/config.json', *, require_root=True):
    if require_root: trusted_file(path)
    value = json.loads(Path(path).read_text())
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', value['repository']):
        raise ValueError('Invalid release repository')
    if require_root: trusted_file(value['public_key'])
    if value.get('platform') != PLATFORM: raise ValueError('Update platform mismatch')
    return value


def verify_signature(manifest, signature, public_key):
    subprocess.run([OPENSSL, 'pkeyutl', '-verify', '-pubin', '-inkey', str(public_key),
                    '-rawin', '-in', str(manifest), '-sigfile', str(signature)],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True)


def validate_manifest(value):
    if value.get('schema') != 1 or value.get('platform') != PLATFORM or value.get('updater_protocol') != PROTOCOL:
        raise ValueError('Release requires a different runtime or updater')
    version(value['version'])
    if value.get('asset') != 'ftx-assistant-'+value['version']+'.tar.gz':
        raise ValueError('Unexpected release asset')
    if not isinstance(value.get('bytes'), int) or not 0 < value['bytes'] <= MAX_PAYLOAD:
        raise ValueError('Invalid payload size')
    if not re.fullmatch('[a-f0-9]{64}', value.get('sha256', '')):
        raise ValueError('Invalid release digest')
    files = value.get('files')
    if not isinstance(files, dict) or not 1 <= len(files) <= 100 or not {'app.py', 'assistant_updates.py', 'version.json'} <= files.keys():
        raise ValueError('Incomplete release')
    total = 0
    for name, item in files.items():
        if not allowed(name): raise ValueError('Forbidden update path: '+str(name))
        if not isinstance(item.get('bytes'), int) or not 0 <= item['bytes'] <= 2*1024*1024:
            raise ValueError('Invalid file size')
        if not re.fullmatch('[a-f0-9]{64}', item.get('sha256', '')):
            raise ValueError('Invalid file digest')
        total += item['bytes']
    if total > MAX_PAYLOAD: raise ValueError('Release expands beyond its limit')
    return value


def unpack(payload, manifest, destination):
    payload, destination = Path(payload), Path(destination)
    if payload.stat().st_size != manifest['bytes'] or hashlib.sha256(payload.read_bytes()).hexdigest() != manifest['sha256']:
        raise ValueError('Release download failed verification')
    destination.mkdir(parents=True, exist_ok=True)
    seen = set()
    with tarfile.open(payload, 'r:gz') as archive:
        for member in archive:
            name = member.name
            if not member.isfile() or name in seen or name not in manifest['files'] or not allowed(name):
                raise ValueError('Unsafe or unexpected archive member')
            item = manifest['files'][name]
            if member.size != item['bytes']: raise ValueError('Archive size mismatch')
            data = archive.extractfile(member).read(item['bytes']+1)
            if len(data) != item['bytes'] or hashlib.sha256(data).hexdigest() != item['sha256']:
                raise ValueError('Archive digest mismatch')
            if name.endswith('.py'): ast.parse(data, filename=name)
            atomic(destination/name, data, 0o644)
            seen.add(name)
    if seen != manifest['files'].keys(): raise ValueError('Archive is missing release files')
    if json.loads((destination/'version.json').read_text()).get('version') != manifest['version']:
        raise ValueError('Release version mismatch')


def fetch(url, limit, *, transport=urlopen):
    if urlparse(url).scheme != 'https': raise ValueError('Updates require HTTPS')
    request = Request(url, headers={'User-Agent':'FTX-1-Audio-Assistant/1', 'Accept':'application/vnd.github+json'})
    with transport(request, timeout=15) as response:
        if urlparse(response.geturl()).scheme != 'https': raise ValueError('Insecure update redirect')
        data = response.read(limit+1)
    if len(data) > limit: raise ValueError('Update response exceeds its limit')
    return data


def prepare(settings, *, fetcher=fetch):
    root, state = Path(settings['root']), Path(settings['state'])
    state.mkdir(parents=True, exist_ok=True)
    repository = settings['repository']
    release = json.loads(fetcher('https://api.github.com/repos/'+repository+'/releases/latest', 1024*1024))
    if release.get('draft') or release.get('prerelease'): raise ValueError('Not a stable release')
    assets = {item['name']:item['browser_download_url'] for item in release.get('assets', [])}
    tag = release['tag_name']
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag): raise ValueError('Invalid release tag')
    prefix = 'https://github.com/'+repository+'/releases/download/'+tag+'/'
    def asset(name, limit):
        if assets.get(name) != prefix+name: raise ValueError('Release asset is outside the configured repository')
        return fetcher(assets[name], limit)
    data, signature = asset('assistant-release.json', 128*1024), asset('assistant-release.sig', 1024)
    identity = hashlib.sha256(data).hexdigest()
    folder = state/'downloads'/identity
    folder.mkdir(parents=True, exist_ok=True)
    atomic(folder/'assistant-release.json', data)
    atomic(folder/'assistant-release.sig', signature)
    verify_signature(folder/'assistant-release.json', folder/'assistant-release.sig', settings['public_key'])
    manifest = validate_manifest(json.loads(data))
    if tag != 'v'+manifest['version']: raise ValueError('Release tag mismatch')
    current = read_version(root)
    if version(manifest['version']) <= version(current):
        return dict(status='current', current=current)
    bad = state/'failed-release.json'
    if bad.exists() and json.loads(bad.read_text()).get('id') == identity:
        raise ValueError('This release previously failed; waiting for a corrected release')
    # Download and verify everything before asking the operator to confirm.
    atomic(folder/manifest['asset'], asset(manifest['asset'], manifest['bytes']))
    unpack(folder/manifest['asset'], manifest, folder/'files')
    return dict(status='available', current=current, version=manifest['version'], id=identity)


def verified_cached(settings, identity):
    if not re.fullmatch('[a-f0-9]{64}', identity): raise ValueError('Invalid update request')
    folder = Path(settings['state'])/'downloads'/identity
    data = (folder/'assistant-release.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != identity: raise ValueError('Cached manifest changed')
    verify_signature(folder/'assistant-release.json', folder/'assistant-release.sig', settings['public_key'])
    manifest = validate_manifest(json.loads(data))
    # Re-extract rather than trusting an earlier writable staging directory.
    unpack(folder/manifest['asset'], manifest, folder/'verified')
    return manifest, folder/'verified'
