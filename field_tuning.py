"""Temporary field-tuning settings with durable restoration. Never keys a radio."""
import json
import os
import threading
from pathlib import Path

# US amateur bands in the FTX-1's range. 60 meters is only the contiguous segment:
# a shifted signal would miss the separate channels. License-class limits inside
# a band are not modelled; the operator remains responsible for those.
AMATEUR_BANDS=((1800000,2000000),(3500000,4000000),(5351500,5366500),(7000000,7300000),
               (10100000,10150000),(14000000,14350000),(18068000,18168000),
               (21000000,21450000),(24890000,24990000),(28000000,29700000),
               (50000000,54000000),(144000000,148000000),(420000000,450000000))
BAND_MARGIN=500  # Keep the CW signal itself inside the edge, not just the dial.

def tuning_frequency(original,offset):
    """Shift by offset, or the opposite way if that would leave the band."""
    for low,high in AMATEUR_BANDS:
        if low<=original<=high:
            for shifted in (original+offset,original-offset):
                if low+BAND_MARGIN<=shifted<=high-BAND_MARGIN:return shifted
    raise ValueError('Field tuning cannot stay inside a U S amateur band from this frequency. Nothing was changed.')

class FieldTuning:
    def __init__(self,path,read,validate,context,modes,lock=None):
        self.path=Path(path);self.read=read;self.validate=validate
        self.context=context;self.modes=modes;self.lock=lock or threading.RLock()

    @property
    def active(self):return self.path.exists()

    def _sync(self):
        fd=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)

    def _save(self,record):
        temporary=self.path.with_suffix('.tmp')
        with temporary.open('w') as f:
            os.chmod(temporary,0o600)
            json.dump(record,f);f.flush();os.fsync(f.fileno())
        temporary.replace(self.path);self._sync()

    def _load(self):
        try:r=json.loads(self.path.read_text())
        except FileNotFoundError:raise ValueError('No field tuning session is saved.')
        except (ValueError,OSError) as error:raise ValueError('The saved tuning record cannot be read. Original settings were not discarded.') from error
        if set(r)!={'version','identity','original','target','phase'} or r['version']!=1 or r['phase'] not in ('starting','active','restoring'):
            raise ValueError('Invalid tuning recovery record. Original settings were not discarded.')
        for name in ('identity','original','target'):
            if not isinstance(r[name],dict):raise ValueError('Invalid tuning recovery record.')
        for s in (r['original'],r['target']):
            if not {'frequency','mode','power','power_unit','radio_port'}<=set(s) or type(s['frequency']) is not int or type(s['power']) is not int or s['mode'] not in self.modes.values():
                raise ValueError('Invalid tuning recovery settings.')
        return r

    def _guard(self,identity,current):
        if self.context()!=identity or current['radio_port']!=identity['port']:
            raise ValueError('The saved tuning settings belong to a different radio.')

    def _mode_code(self,spoken):
        return next(k for k,v in self.modes.items() if v==spoken)

    def _validate(self,settings):
        self.validate('frequency',settings['frequency'],settings)
        self.validate('mode',self._mode_code(settings['mode']),settings)
        self.validate('power',settings['power'],settings)

    def plan_start(self):
        with self.lock:
            if self.active:raise ValueError('A tuning session is already saved. Say finish tuning first.')
            identity=self.context();original=self.read()
            self._guard(identity,original)
            # Prove restoration is supported BEFORE moving the radio anywhere.
            self._validate(original)
            target=dict(original)
            target['power']=identity['minimum_power']
            if target['power']>original['power']:
                raise ValueError('Current power is below the verified CAT minimum. Field tuning will not increase it.')
            # Move away from the original SSB sideband, then switch to CW.
            offset=-5000 if 'upper' in original['mode'] else 5000
            target['frequency']=tuning_frequency(original['frequency'],offset)
            target['mode']=self.modes['3']
            self._validate(target)
            return dict(version=1,identity=identity,original=original,target=target,phase='starting')

    def plan_finish(self):
        with self.lock:
            r=self._load();current=self.read();self._guard(r['identity'],current)
            if current['power_unit']!=r['original']['power_unit']:
                raise ValueError('Radio power configuration changed. Original settings remain saved.')
            self._validate(r['original'])
            return dict(current=current,record=r)

    def _apply(self,settings,current,identity,actions):
        for action in actions:
            self._guard(identity,current)  # Includes fresh read-only TX/split/VFO checks.
            value=self._mode_code(settings['mode']) if action=='mode' else settings[action]
            if current[action]!=settings[action]:
                current=self.read((action,value),current)  # Every write requires exact baseline/readback.
        self._guard(identity,current)
        actual=self.read()
        if actual!=settings:raise ValueError('Tuning settings did not match final radio readback.')
        return actual

    def start(self,plan):
        with self.lock:
            if self.active:raise ValueError('A tuning session is already saved. Say finish tuning first.')
            current=self.read();self._guard(plan['identity'],current)
            if current!=plan['original']:raise ValueError('Radio settings changed. Please request field tuning again.')
            self._validate(plan['original']);self._validate(plan['target'])
            self._save(plan)  # Durable BEFORE the first setting write.
            try:
                # Lower power first; reassert it after mode changes in case the
                # radio recalls a different per-mode power setting.
                # Set frequency after mode so CW display/shift behavior cannot
                # leave the final dial frequency different from the proposal.
                actual=self._apply(plan['target'],current,plan['identity'],('power','mode','frequency','power'))
                plan=dict(plan,phase='active');self._save(plan)
                return actual
            except Exception as error:
                raise ValueError('Field tuning setup was not verified. Original settings are saved. Say finish tuning to restore.') from error

    def finish(self,plan):
        with self.lock:
            r=self._load()
            if r!=plan['record']:raise ValueError('Saved tuning session changed. Please request finish tuning again.')
            current=self.read();self._guard(r['identity'],current)
            if current!=plan['current']:raise ValueError('Radio settings changed. Please request finish tuning again.')
            r=dict(r,phase='restoring');self._save(r)
            try:
                # Restore operating frequency/mode before increasing power.
                actual=self._apply(r['original'],current,r['identity'],('mode','frequency','power'))
            except Exception as error:
                raise ValueError('Restoration was not verified. Original settings remain saved. Say finish tuning to try restoration again.') from error
            self.path.unlink();self._sync()  # Remove only after ALL original settings match.
            return actual
