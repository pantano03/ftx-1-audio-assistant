"""Narrow power-off API; never accepts a command, flags or path from speech."""
import os
import subprocess

COMMAND=['/usr/bin/systemctl','poweroff']

def available():
    result=subprocess.run(['/usr/bin/sudo','-n','-l',*COMMAND],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
    return result.returncode==0

def poweroff():
    os.sync()
    subprocess.run(['/usr/bin/sudo','-n',*COMMAND],check=True,timeout=10)
