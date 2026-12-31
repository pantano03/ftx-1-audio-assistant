"""Mac publisher: build/sign on dev, commit clean source, publish immutable assets."""
import argparse
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from updater import core


def run(*args, **options):
    return subprocess.run(list(args),check=True,**options)


def git(checkout, *args):
    return run('git','-C',str(checkout),*args,capture_output=True,text=True).stdout


def at_risk(checkout, extracted, names):
    """Application files changed on main since the last release that this build lacks."""
    tags=git(checkout,'tag','--merged','HEAD','--sort=-v:refname','--list','v*').split()
    changed=(git(checkout,'diff','--name-only',tags[0],'HEAD') if tags else git(checkout,'ls-files')).splitlines()
    result=[]
    for name in changed:
        # version.json always differs; paths outside the payload are not replaced.
        if name=='version.json' or not core.allowed(name):continue
        source,built=Path(checkout)/name,Path(extracted)/name
        if not source.exists():
            if built.exists():result.append(name)  # Deleted on main, still on development.
        elif name not in names or not built.exists() or source.read_bytes()!=built.read_bytes():result.append(name)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version',required=True)
    p.add_argument('--dev',required=True,help='SSH destination of your development board')
    p.add_argument('--identity',type=Path,default=Path.home()/'.ssh/id_ed25519_ftx_assistant')
    p.add_argument('--repository',default='pantano03/ftx-1-audio-assistant')
    p.add_argument('--notes-file',type=Path,required=True)
    p.add_argument('--overwrite-main',action='store_true',
                   help='Publish even if the development unit lacks application changes that are on main')
    args=p.parse_args()
    core.version(args.version)
    if not re.fullmatch(r'[a-z_][a-z0-9_-]*@[A-Za-z0-9.-]+',args.dev):p.error('Use user@hostname or user@IPv4')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',args.repository):p.error('Invalid repository')
    probe=subprocess.run(['gh','release','view','v'+args.version,'--repo',args.repository],capture_output=True)
    if probe.returncode==0:raise SystemExit('This version already exists; choose a new version.')
    ssh=['ssh','-i',str(args.identity),'-o','IdentitiesOnly=yes','-o','BatchMode=yes',
         '-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
         '-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3',args.dev]
    root='/home/orangepi/ftx-assistant'
    publisher='/home/orangepi/.local/share/ftx-assistant-publisher'
    output=publisher+'/releases/'+args.version
    command=['nice','-n','10',root+'/.venv/bin/python',publisher+'/build_release.py','--root',root,
             '--output',output,'--version',args.version,'--key',publisher+'/signing-key.pem']
    run(*ssh,shlex.join(command))
    # Private signing key stays on dev; GitHub credentials stay on the Mac.
    with tempfile.TemporaryDirectory(prefix='ftx-public-release-') as temporary:
        folder=Path(temporary)
        names=['assistant-release.json','assistant-release.sig','ftx-assistant-'+args.version+'.tar.gz']
        for name in names+['publisher-public.pem']:
            remote=(publisher+'/'+name if name=='publisher-public.pem' else output+'/'+name)
            run('scp','-O','-i',str(args.identity),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
                args.dev+':'+remote,str(folder/name))
        core.OPENSSL=shutil.which('openssl') or '/usr/bin/openssl'
        core.verify_signature(folder/'assistant-release.json',folder/'assistant-release.sig',folder/'publisher-public.pem')
        manifest=core.validate_manifest(json.loads((folder/'assistant-release.json').read_text()))
        if manifest['version']!=args.version:raise ValueError('Unexpected built version')
        extracted=folder/'source';core.unpack(folder/manifest['asset'],manifest,extracted)
        checkout=folder/'repository'
        run('gh','repo','clone',args.repository,str(checkout))
        account=json.loads(run('gh','api','user',capture_output=True,text=True).stdout)
        run('git','-C',str(checkout),'config','user.name',account['login'])
        run('git','-C',str(checkout),'config','user.email',str(account['id'])+'+'+account['login']+'@users.noreply.github.com')
        lost=at_risk(checkout,extracted,manifest['files'])
        if lost and not args.overwrite_main:
            raise SystemExit('The development unit does not match changes already on main: '+', '.join(lost)+
                             '. Copy main to the unit first, or use --overwrite-main. Nothing was published.')
        for name in manifest['files']:
            destination=checkout/name
            if destination.parent.is_symlink():raise ValueError('Unexpected repository symlink')
            destination.parent.mkdir(parents=True,exist_ok=True)
            if destination.is_symlink():destination.unlink()
            shutil.copy2(extracted/name,destination)
        run('git','-C',str(checkout),'add','--',*manifest['files'])
        dirty=run('git','-C',str(checkout),'diff','--cached','--name-only',capture_output=True,text=True).stdout.strip()
        if dirty:run('git','-C',str(checkout),'commit','-m','Release '+args.version)
        commit=run('git','-C',str(checkout),'rev-parse','HEAD',capture_output=True,text=True).stdout.strip()
        run('git','-C',str(checkout),'push','origin','HEAD:main')
        run('gh','release','create','v'+args.version,*[str(folder/name) for name in names],
            '--repo',args.repository,'--target',commit,'--title','FTX-1 Audio Assistant '+args.version,
            '--notes-file',str(args.notes_file),'--latest')


if __name__=='__main__':main()
