"""Optional RKNN encoder; preserve the original decoder and retry on CPU on failure."""
import hashlib
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

@lru_cache(maxsize=4)
def _verified_model(path,mtime,size):
    model=Path(path)
    manifest=json.loads((model.parent/'manifest.json').read_text())
    weights=json.loads((model.parent/'weights-verified.json').read_text())
    if manifest.get('context')!=1500 or manifest.get('quantization') is not False or not weights.get('exact_weight_match'):
        raise ValueError('Unverified accelerated encoder configuration')
    if hashlib.sha256(model.read_bytes()).hexdigest()!=manifest['sha256']:
        raise ValueError('Accelerated encoder checksum mismatch')
    return str(model)

def transcribe(root,wav,context,prompt,backend=None,run=None):
    root=Path(root)
    run=run or subprocess.run
    backend=backend or os.environ.get('FTX_ASR_BACKEND','cpu')
    arguments=['-m',str(root/'models/ggml-base.en.bin'),'-f',str(wav),
               '-t','4','-l','en','-nt','-np','-nf','-ac',str(context),'--prompt',prompt]
    base_env=dict(os.environ)
    base_env.pop('FTX_RKNN_ENCODER',None)
    fallback=None
    if backend=='rknn':
        try:
            if context!=1500:raise ValueError('NPU requires original full context')
            model=root/'acceleration/models/base.en-encoder-30s.rknn'
            stat=model.stat()
            path=_verified_model(str(model),stat.st_mtime_ns,stat.st_size)
            env=dict(base_env,FTX_RKNN_ENCODER=path)
            result=run([str(root/'vendor/whisper.cpp/build-rknn/bin/whisper-cli'),*arguments],
                       capture_output=True,text=True,timeout=120,check=True,env=env)
            if 'RKNN encoder active:' not in result.stderr or 'status OK' not in result.stderr:
                raise RuntimeError('NPU inference was not verified')
            return result.stdout.strip(),'rknn-encoder',None
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as error:
            fallback=str(error)
    result=run([str(root/'vendor/whisper.cpp/build/bin/whisper-cli'),*arguments],
               capture_output=True,text=True,timeout=120,check=True,env=base_env)
    return result.stdout.strip(),'cpu',fallback
