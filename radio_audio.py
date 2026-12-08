"""Nested receiver quiet periods, with durable recovery of original AF gains."""
import json
import os
import threading
import time
from contextlib import contextmanager
from functools import wraps
from cat_radio import receiver_audio

class RadioAudio:
    def __init__(self,journal,report=print,timing=None):
        self.journal=journal
        self.report=report
        self.lock=threading.RLock()
        self.depth=0
        self.timing=timing

    def _save(self,value):
        temporary=self.journal.with_suffix('.tmp')
        with temporary.open('w') as out:
            os.chmod(temporary,0o600)
            json.dump(value,out);out.flush();os.fsync(out.fileno())
        temporary.replace(self.journal)
        self._sync_directory()

    def _sync_directory(self):
        fd=os.open(self.journal.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)

    def recover(self):
        with self.lock:
            if not self.journal.exists():return
            saved=json.loads(self.journal.read_text())
            maximum=saved.get('gain_max',255)
            if maximum not in (255,1_000_000) or not {'port','gains'} <= set(saved) or not set(saved) <= {'port','gains','identification','baud','gain_max'} or not saved['gains'] or not set(saved['gains']) <= {'0','1'} or any(
                type(v) is not int or not 0 <= v <= maximum for v in saved['gains'].values()):
                raise ValueError('Invalid receiver audio recovery record.')
            current=receiver_audio(expected_port=saved['port'])
            if saved.get('identification') is not None and current.get('identification')!=saved['identification']:
                raise ValueError('Receiver audio recovery belongs to a different radio protocol identity.')
            # Preserve manual AF changes made while the assistant was active.
            restore={key:value for key,value in saved['gains'].items()
                     if current['gains'][key] == 0 and value != 0}
            if restore:receiver_audio(restore,expected_port=saved['port'])
            self.journal.unlink()
            self._sync_directory()

    @contextmanager
    def quiet(self):
        requested=time.monotonic()
        with self.lock:
            if self.depth == 0:
                timings={'queue_seconds':round(time.monotonic()-requested,3)}
                try:
                    started=time.monotonic()
                    self.recover()  # A previous interrupted mute must never be overwritten.
                    saved=receiver_audio()
                    timings['read_seconds']=round(time.monotonic()-started,3)
                    to_mute={channel:0 for channel,gain in saved['gains'].items() if gain!=0}
                    started=time.monotonic()
                    if to_mute:self._save(saved)  # Durable BEFORE the first volume write.
                    timings['save_seconds']=round(time.monotonic()-started,3)
                    started=time.monotonic()
                    if to_mute:receiver_audio(to_mute,expected_port=saved['port'])
                    timings['mute_seconds']=round(time.monotonic()-started,3)
                    self.report(None)
                except Exception as error:
                    self.report(str(error))
                    # Covers partial muting and a failed mute readback.
                    try:self.recover()
                    except Exception as recovery:self.report(str(recovery))
                timings['total_seconds']=round(time.monotonic()-requested,3)
                if self.timing:self.timing(timings)
            self.depth+=1
        try:
            yield
        finally:
            with self.lock:
                self.depth-=1
                if self.depth==0:
                    try:self.recover()
                    except Exception as error:self.report(str(error))

    def muted(self,function):
        @wraps(function)
        def call(*args,**kwargs):
            with self.quiet():return function(*args,**kwargs)
        return call
