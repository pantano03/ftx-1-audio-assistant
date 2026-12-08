"""Fixed user-service worker. Survives stopping/replacing the voice application."""
import argparse
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    from .core import allowed, atomic, config, prepare, read_version, save, verified_cached, version
except ImportError:
    from core import allowed, atomic, config, prepare, read_version, save, verified_cached, version

UNIT = 'ftx-assistant.service'

class RuntimeMismatch(ValueError):
    pass


def control(*args):
    return subprocess.run(['/usr/bin/systemctl', '--user', *args, UNIT],
                          capture_output=True, text=True, timeout=20, check=True).stdout.strip()


def http(path, *, post=False):
    request = Request('http://127.0.0.1:8080'+path, data=b'' if post else None)
    with urlopen(request, timeout=3) as response:
        data = response.read(1024*1024)
    return json.loads(data) if data else None


def runtime(manifest, root):
    for name, expected in manifest.get('packages', {}).items():
        if importlib.metadata.version(name) != expected:
            raise RuntimeMismatch('Release needs a different Python runtime: '+name)
    for name, digest in manifest.get('runtime_files', {}).items():
        # These are compatibility checks, never writable payload destinations.
        if name.startswith('/') or '..' in Path(name).parts:
            raise ValueError('Invalid runtime compatibility path')
        path = root/name
        hasher = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''): hasher.update(chunk)
        if hasher.hexdigest() != digest: raise RuntimeMismatch('Release needs different runtime assets: '+name)


def result(settings, outcome, release, identity):
    save(Path(settings['state'])/'result.json', dict(outcome=outcome, version=release,
                                                   id=identity, time=time.time()))


def rollback(settings, journal):
    root, state = Path(settings['root']), Path(settings['state'])
    validate_journal(settings, journal)
    control('stop')
    backup = Path(journal['backup'])
    for name, existed in journal['originals'].items():
        if existed: atomic(root/name, (backup/name).read_bytes(), (backup/name).stat().st_mode & 0o777)
        else: (root/name).unlink(missing_ok=True)
    result(settings, 'rolled_back', journal['version'], journal['id'])
    save(state/'failed-release.json', {'id': journal['id'], 'version': journal['version']})
    save(state/'status.json', {'status':'rolled_back', 'version':journal['version']})
    (state/'transaction.json').unlink(missing_ok=True)
    # A broken entry point may exhaust systemd's restart limit before the
    # health deadline. Clear that limit before starting the restored files.
    control('reset-failed')
    control('start', '--no-block')


def validate_journal(settings, journal):
    import re
    if not re.fullmatch('[a-f0-9]{64}', journal.get('id','')):
        raise ValueError('Invalid recovery journal identity')
    version(journal['version'])
    expected = Path(settings['state'])/'backups'/journal['id']
    if Path(journal['backup']) != expected or journal.get('phase') not in ('prepared','applying','verifying'):
        raise ValueError('Invalid recovery journal')
    if not journal.get('originals') or any(not allowed(name) or type(existed) is not bool
                                         for name,existed in journal['originals'].items()):
        raise ValueError('Invalid recovery paths')


def healthy(settings, journal):
    if not Path('/proc/asound/P10S').exists():
        # Leave the recovery journal until audio can be tested. The health
        # timer resumes verification after the speakerphone is connected.
        return None
    try:
        status = http('/status')
        return (status.get('assistant_version') == journal['version'] and
                status.get('speech_detector') == 'silero-vad-v6.3' and
                status.get('controls') == 'connected')
    except (OSError, ValueError, URLError):
        return False


def finish(settings, journal):
    state = Path(settings['state'])
    deadline = time.monotonic()+45
    while time.monotonic() < deadline:
        ready = healthy(settings, journal)
        if ready is None:
            save(state/'status.json', {'status':'waiting_for_speakerphone', 'version':journal['version']})
            return
        if ready:
            result(settings, 'installed', journal['version'], journal['id'])
            (state/'transaction.json').unlink(missing_ok=True)
            save(state/'status.json', {'status':'installed', 'version':journal['version']})
            try: http('/updates/notice', post=True)
            except (OSError, URLError): pass
            return
        time.sleep(.5)
    rollback(settings, journal)


def install(settings, identity):
    root, state = Path(settings['root']), Path(settings['state'])
    manifest, files = verified_cached(settings, identity)
    if version(manifest['version']) <= version(read_version(root)):
        raise ValueError('Refusing an older or already-installed release')
    runtime(manifest, root)
    if shutil.disk_usage(root).free < manifest['bytes']*3 + 10*1024*1024:
        raise ValueError('Insufficient storage for a safe update')
    # Atomically acquire the application's idle lock after spoken confirmation.
    # Retry until the confirmation prompt/receiver-audio cleanup has finished.
    acquired = False
    for _ in range(60):
        try:
            http('/maintenance/update-acquire', post=True)
            acquired = True
            break
        except HTTPError as error:
            if error.code != 409: raise
        except URLError:
            active = control('show', '-p', 'SubState', '--value')
            if active == 'start-pre' and not Path('/proc/asound/P10S').exists():
                acquired = True
                break
        time.sleep(.5)
    if not acquired: raise ValueError('Assistant is still in use')
    backup = state/'backups'/identity
    backup.mkdir(parents=True, exist_ok=True)
    journal = dict(id=identity, version=manifest['version'], backup=str(backup),
                   originals={}, phase='prepared')
    try:
        for name in manifest['files']:
            target = root/name
            journal['originals'][name] = target.exists()
            if target.exists(): atomic(backup/name, target.read_bytes(), target.stat().st_mode & 0o777)
        # A durable journal precedes every application write. A power loss in
        # the applying phase is rolled back by the worker on the next boot.
        save(state/'transaction.json', journal)
        control('stop')
        journal['phase'] = 'applying'
        save(state/'transaction.json', journal)
        for name in manifest['files']:
            atomic(root/name, (files/name).read_bytes(), 0o644)
            if name.endswith('.py'):
                for cache in (root/'__pycache__').glob(Path(name).stem+'.*.pyc'): cache.unlink()
        journal['phase'] = 'verifying'
        save(state/'transaction.json', journal)
        control('start', '--no-block')
        finish(settings, journal)
    except BaseException:
        if (state/'transaction.json').exists(): rollback(settings, journal)
        else:
            try: http('/maintenance/release', post=True)
            except Exception: pass
        raise


def run(settings):
    state = Path(settings['state'])
    pending = state/'transaction.json'
    if pending.exists():
        journal = json.loads(pending.read_text())
        validate_journal(settings, journal)
        if journal['phase'] != 'verifying': rollback(settings, journal)
        else: finish(settings, journal)
        return
    request = state/'request.json'
    if not request.exists(): return
    job = json.loads(request.read_text())
    request.unlink()
    try:
        save(state/'status.json', {'status':'installing', 'id':job['id']})
        install(settings, job['id'])
    except Exception as error:
        save(state/'status.json', {'status':'failed', 'detail':str(error)[:300]})
        # A failed preflight has not changed the app, but still needs an audible
        # result once its listening/confirmation sequence has returned to idle.
        if not (state/'result.json').exists() or json.loads((state/'result.json').read_text()).get('id') != job['id']:
            result(settings, 'failed', job.get('version',''), job['id'])
        try: http('/updates/notice', post=True)
        except Exception: pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check','queue','run'])
    parser.add_argument('--id')
    args = parser.parse_args()
    settings = config()
    state = Path(settings['state']);state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state/'worker.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'check':
            if (state/'transaction.json').exists(): raise ValueError('An update is awaiting startup verification')
            answer = prepare(settings)
            if answer['status'] == 'available':
                manifest, files = verified_cached(settings, answer['id'])
                runtime(manifest, Path(settings['root']))
            save(state/'last-check.json', dict(answer, time=time.time()))
            print(json.dumps(answer))
        elif args.action == 'queue':
            manifest, files = verified_cached(settings, args.id)
            save(state/'request.json', {'id':args.id, 'version':manifest['version']})
        else: run(settings)


if __name__ == '__main__':
    import sys
    try:
        main()
    except Exception as error:
        code=('runtime' if isinstance(error,RuntimeMismatch) else
              'network' if isinstance(error,(URLError,TimeoutError,ConnectionError)) else 'verification')
        print(json.dumps({'status':'error','code':code}))
        print(str(error),file=sys.stderr)
        raise SystemExit(2)
