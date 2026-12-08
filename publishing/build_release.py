"""Build/sign an application release on the development unit. Keys stay there."""
import argparse
import gzip
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if Path('/usr/local/lib/ftx-assistant-updater/core.py').exists():
    sys.path.insert(0, '/usr/local/lib/ftx-assistant-updater')
    from core import PLATFORM, PROTOCOL, allowed, validate_manifest, version
else:
    from updater.core import PLATFORM, PROTOCOL, allowed, validate_manifest, version


def build(root, output, release, key):
    version(release)
    root, output, key = Path(root).resolve(), Path(output).resolve(), Path(key).resolve()
    if key.stat().st_mode & 0o077: raise ValueError('Signing key permissions must be 0600')
    # Never run test suites or collect source outside this explicit application.
    subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-p', 'test_*.py'], cwd=root, check=True)
    # Publishing must preserve the tested mode and exact-frequency commands.
    # This performs transcription/parsing only, never command execution/CAT.
    sys.path.insert(0, str(root))
    import app
    from recognition_engine import transcribe
    from speech_recognition import PROMPT
    cases={'upper':('set mode','2'),'lower':('set mode','1'),
           'usb':('set mode','2'),'lsb':('set mode','1'),
           'cw':('set mode','3'),'fm':('set mode','4'),
           'am':('set mode','5'),'data':('set mode','C'),
           'seven':('set frequency',7175000),'precise':('set frequency',14074001)}
    for name, expected in cases.items():
        text, backend, fallback = transcribe(root, root/'logs/mode-benchmark'/(name+'.wav'),
                                            1500, PROMPT, backend='rknn')
        if app.parse(text)!=expected or backend!='rknn-encoder' or fallback is not None:
            raise ValueError('NPU recognition regression: '+name)
    files = {}
    for path in sorted(root.glob('*.py')):
        if allowed(path.name): files[path.name] = path.read_bytes()
    for name in ['model-manifest.json', 'requirements.txt']:
        files[name] = (root/name).read_bytes()
    files['version.json'] = (json.dumps({'version':release}, sort_keys=True)+'\n').encode()
    for path in sorted((root/'licenses').glob('*.txt')):
        name = 'licenses/'+path.name
        if allowed(name): files[name] = path.read_bytes()
    output.mkdir(parents=True, exist_ok=True)
    asset = 'ftx-assistant-'+release+'.tar.gz'
    with (output/asset).open('wb') as stream, gzip.GzipFile(fileobj=stream, mode='wb', mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode='w') as archive:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.size, info.mode, info.mtime = len(data), 0o644, 0
                archive.addfile(info, io.BytesIO(data))
    models = json.loads((root/'model-manifest.json').read_text())
    runtime = ['models/'+item['file'] for item in models.values()]
    runtime += ['acceleration/models/base.en-encoder-30s.rknn',
                'vendor/whisper.cpp/build-rknn/bin/whisper-cli',
                'vendor/whisper.cpp/build/bin/whisper-cli',
                'vendor/hamlib-runtime/usr/bin/rigctld']
    manifest = dict(schema=1, version=release, platform=PLATFORM, updater_protocol=PROTOCOL,
                    asset=asset, bytes=(output/asset).stat().st_size,
                    sha256=hashlib.sha256((output/asset).read_bytes()).hexdigest(),
                    files={name:dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest()) for name,data in sorted(files.items())},
                    packages={name:importlib.metadata.version(name) for name in
                              ['numpy','onnxruntime','piper-tts','pyserial','webrtcvad-wheels']},
                    runtime_files={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in runtime})
    validate_manifest(manifest)
    manifest_path = output/'assistant-release.json'
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n')
    subprocess.run(['/usr/bin/openssl','pkeyutl','-sign','-inkey',str(key),'-rawin',
                    '-in',str(manifest_path),'-out',str(output/'assistant-release.sig')],check=True)
    print(json.dumps(dict(version=release, output=str(output), files=len(files), sha256=manifest['sha256'])))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--version',required=True)
    parser.add_argument('--key',type=Path,required=True)
    args=parser.parse_args()
    build(args.root,args.output,args.version,args.key)
