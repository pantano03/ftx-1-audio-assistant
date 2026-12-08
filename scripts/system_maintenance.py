#!/usr/bin/python3
"""Daily signed-package checks and weekly idle OS updates for the two assistants.

Kernel/firmware updates come only from the installed Jammy repositories.
This program never runs a bootloader flasher or a distribution upgrade.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.error import URLError, HTTPError
from urllib.request import Request, urlopen

STATE=Path('/var/lib/ftx-system-maintenance')
APP=Path('/home/orangepi/ftx-assistant')
ENV=dict(os.environ,DEBIAN_FRONTEND='noninteractive',NEEDRESTART_MODE='l')


def save(name, value):
    temporary=STATE/(name+'.new');temporary.write_text(json.dumps(value,indent=2)+'\n')
    temporary.replace(STATE/name)


def call(*args, log=None):
    return subprocess.run(list(args),env=ENV,check=True,text=True,
                          stdout=log if log else subprocess.PIPE,stderr=subprocess.STDOUT)


def user(*args):
    return call('/usr/sbin/runuser','-u','orangepi','--','env','XDG_RUNTIME_DIR=/run/user/1000',
                'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus',
                '/usr/bin/systemctl','--user',*args)


def app_request(path, post=False):
    with urlopen(Request('http://127.0.0.1:8080'+path,data=b'' if post else None),timeout=4) as response:
        data=response.read(1024*1024)
    return json.loads(data) if data else None


def acquire():
    if (APP/'.field-tuning.json').exists():return False
    try:
        status=app_request('/status')
        if status.get('field_tuning_active'):return False
        app_request('/maintenance/acquire',True)
        return True
    except HTTPError as error:
        if error.code==409:return False
        raise
    except URLError:
        # Missing P10S intentionally blocks the voice service's ExecStartPre.
        return user('show','ftx-assistant.service','-p','SubState','--value').stdout.strip()=='start-pre' and not Path('/proc/asound/P10S').exists()


def installed():
    return call('/usr/bin/dpkg-query','-W','-f','${binary:Package}\t${Version}\n').stdout


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','apply','weekly'])
    parser.add_argument('--reboot',action='store_true',help='Reboot only when the package manager requests it')
    args=parser.parse_args()
    if os.geteuid()!=0:raise SystemExit('Run with sudo.')
    model=Path('/proc/device-tree/model').read_text().rstrip('\0')
    if model!='RK3588 OPi 5 Max':raise SystemExit('Unexpected board model')
    STATE.mkdir(mode=0o700,exist_ok=True)
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        week=datetime.now(timezone.utc).strftime('%G-%V')
        if args.action=='weekly' and (STATE/'last-install.json').exists():
            if json.loads((STATE/'last-install.json').read_text()).get('week')==week:return
        acquired=False
        if args.action!='check':acquired=acquire()
        if args.action!='check' and not acquired:
            save('status.json',{'status':'deferred_until_idle','time':time.time()})
            if args.action=='weekly':
                call('/usr/bin/systemd-run','--unit=ftx-maintenance-retry-'+str(int(time.time())),
                     '--on-active=1h','--collect','/usr/local/libexec/ftx-system-maintenance','weekly')
            return
        logpath=STATE/('packages-'+str(int(time.time()))+'.log')
        try:
            with logpath.open('w') as log:
                call('/usr/bin/apt-get','-o','DPkg::Lock::Timeout=120',
                     '-o','APT::Update::Error-Mode=any','update',log=log)
                plan=call('/usr/bin/apt-get','-s','--no-install-recommends','full-upgrade').stdout
                upgrades=[row for row in plan.splitlines() if row.startswith('Inst ')]
                removals=[row for row in plan.splitlines() if row.startswith('Remv ')]
                save('last-check.json',{'time':time.time(),'available':upgrades,'removals':removals})
                log.write(plan);log.flush()
                if args.action=='check':return
                protected={'openssh-server','network-manager','systemd','linux-image-current-rockchip-rk3588','orangepi-bsp-cli-orangepi5max'}
                if any(row.split()[1].split(':')[0] in protected for row in removals):
                    raise RuntimeError('Package plan would remove a required assistant component')
                (STATE/'packages-before.txt').write_text(installed())
                call('/usr/bin/apt-get','-o','DPkg::Lock::Timeout=120','-y','--no-install-recommends','full-upgrade',log=log)
                audit=call('/usr/bin/dpkg','--audit').stdout
                if audit.strip():
                    log.write(audit)
                    raise RuntimeError('Package database requires attention')
                remaining=call('/usr/bin/apt-get','-s','--no-install-recommends','full-upgrade').stdout
                if any(row.startswith('Inst ') for row in remaining.splitlines()):
                    raise RuntimeError('Some package upgrades remain unapplied')
                save('last-install.json',{'time':time.time(),'week':week,'upgrades':upgrades,
                                          'reboot_required':Path('/var/run/reboot-required').exists()})
                save('status.json',{'status':'updated','time':time.time()})
                user('restart','--no-block','ftx-assistant.service')
        finally:
            if acquired:
                try:app_request('/maintenance/release',True)
                except Exception:pass
            for old in sorted(STATE.glob('packages-*.log'),key=lambda p:p.stat().st_mtime,reverse=True)[12:]:old.unlink()
        # Keep bounded logs; never remove application state or audio profiles.
        for old in sorted(STATE.glob('packages-*.log'),key=lambda p:p.stat().st_mtime,reverse=True)[12:]:old.unlink()
        if args.reboot and Path('/var/run/reboot-required').exists():
            call('/usr/bin/systemctl','reboot')


if __name__=='__main__':main()
