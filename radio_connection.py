"""USB discovery, remembered profiles and bounded, read-only identification.

Only registered and verified drivers may control a radio. An unfamiliar serial
device is never sent a collection of arbitrary CAT protocols.
"""
import glob
import json
import re
import threading
import time
from pathlib import Path
import serial
from cat_radio import SERIAL_LOCK
from storage import save_json

BAUDS = (38400,115200,19200,9600,4800)
DRIVERS = {'ID0840;':dict(driver='ftx1',name='Yaesu F T X one')}

def inventory():
    devices={}
    for path in glob.glob('/dev/serial/by-id/*'):
        name=Path(path).name
        # HRI is not a CAT serial port. CP2105 Standard may be PTT/keying.
        if 'HRI' in name or 'CP2105' in name and 'if00' not in name:continue
        if not Path(path).exists():continue
        devices[path]=dict(port=path,auto_probe='CP2105' in name and 'if00' in name)
    return devices

def probe(port,baud):
    """For an eligible Yaesu ASCII interface ONLY: ID query, no settings."""
    with SERIAL_LOCK:
        connection=serial.Serial(port=None,baudrate=baud,timeout=.18,write_timeout=.3,exclusive=True)
        connection.dtr=False;connection.rts=False;connection.port=port
        try:
            connection.open()
            time.sleep(.01)  # Let USB-UART line settings settle before the first query.
            connection.reset_input_buffer()
            connection.write(b'ID;');connection.flush()
            end=time.monotonic()+.35
            while time.monotonic()<end:
                answer=connection.read_until(b';',size=64).decode('ascii',errors='replace')
                if re.fullmatch(r'ID\d{3,4};',answer):return answer
        except (OSError,serial.SerialException):return None
        finally:
            connection.close()

class Connections:
    def __init__(self,path,select,validate,changed,busy=lambda:False,
                 devices=inventory,identify=probe,heartbeat=None):
        self.path=path;self.select=select;self.validate=validate
        self.changed=changed;self.busy=busy;self.devices=devices;self.identify=identify
        self.heartbeat=heartbeat
        self.lock=threading.RLock()
        self.online=None;self.next_scan=0;self.last_heartbeat=0;self.failures=0
        self.last_unknown=None;self.forced=set();self.attempts=0
        self.last_signature=None;self.signature_since=0
        self.requested={};self.unidentified=False;self.awaiting=None
        self.book={'profiles':{},'last':None}
        try:
            value=json.loads(path.read_text())
            if isinstance(value.get('profiles'),dict):self.book=value
        except (OSError,ValueError,AttributeError):pass

    def _save(self):
        save_json(self.path,self.book)

    def _offline(self,message):
        self.online=None;self.failures=0;self.next_scan=0;self.attempts=0
        self.select(None)
        self.last_signature=None
        self.changed('disconnected',None,message)

    def tick(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            devices=self.devices()
            if self.online and self.online['port'] not in devices:
                self._offline('Radio disconnected.')
            if self.online:
                if not self.busy() and now-self.last_heartbeat>=3:
                    self.last_heartbeat=now
                    if self.online.get('driver')=='hamlib':
                        try:
                            self.validate()
                            answer=self.online['identification']
                        except Exception:answer=None
                    else:
                        try:answer=self.heartbeat() if self.heartbeat else self.identify(self.online['port'],self.online['baud'])
                        except Exception:answer=None
                    self.failures=0 if answer==self.online['identification'] else self.failures+1
                    if self.failures>=2:self._offline('Radio is not responding. Checking the connection.')
                return
            signature=tuple(sorted(devices))
            if signature!=self.last_signature:
                self.last_signature=signature;self.signature_since=now
                self.next_scan=0;self.attempts=0
            if not devices:
                self.last_unknown=signature
                if self.unidentified:
                    # Otherwise ordinary commands keep being taken as a model name.
                    self.unidentified=False;self.awaiting=None
                    self.changed('removed',None,'Unidentified device disconnected.')
                return
            if now<self.next_scan or self.busy():return
            self.next_scan=now+min(10,2**min(self.attempts,4))
            self.attempts+=1
            ports=sorted(devices,key=lambda p:(p!=self.book.get('last'),p not in self.book['profiles'],p))
            for port in ports:
                if self.busy():return
                saved=self.book['profiles'].get(port,{})
                hamlib=self.requested.get(port,saved if saved.get('driver')=='hamlib' and port not in self.forced else None)
                if hamlib:
                    for rate in dict.fromkeys([hamlib.get('baud',0),*BAUDS]):
                        if self.busy():return
                        profile=dict(hamlib,port=port,baud=rate)
                        try:
                            self.select(profile)
                            readings=self.validate()
                        except Exception:
                            self.select(None)
                            continue
                        self.online=profile;self.failures=0;self.last_heartbeat=now
                        self.unidentified=False;self.awaiting=None
                        self.book['profiles'][port]=profile;self.book['last']=port
                        self._save();self.last_unknown=signature
                        self.changed('connected',dict(profile,readings=readings),profile['name']+' connected.')
                        return
                    continue
                if not (devices[port]['auto_probe'] or saved.get('driver') in ('ftx1','yaesu_ascii') or port in self.forced):
                    continue
                rates=list(dict.fromkeys([saved.get('baud',38400),*BAUDS]))
                remembered=saved.get('driver') in ('ftx1','yaesu_ascii')
                if remembered and (self.attempts<=2 or now-self.signature_since<3):
                    # A brief startup miss should not trigger baud sweeping or
                    # an erroneous make/model setup prompt for a known radio.
                    rates=[saved.get('baud',38400)]
                # A remembered profile is a hint, never proof. Always recheck ID.
                for baud in rates:
                    if self.busy():return
                    if baud not in BAUDS:continue
                    answer=self.identify(port,baud)
                    if self.busy():return
                    driver=DRIVERS.get(answer)
                    # A four-digit ID on a Yaesu-eligible port is followed by
                    # exact read-only frequency/mode/power schema validation.
                    if driver is None and answer and re.fullmatch(r'ID\d{4};',answer):
                        driver=dict(driver='yaesu_ascii',name='Radio')
                    if driver is None:continue
                    profile=dict(driver,port=port,baud=baud,identification=answer)
                    try:
                        self.select(profile)
                        readings=self.validate()
                    except Exception:
                        self.select(None)
                        continue
                    self.online=profile;self.failures=0;self.last_heartbeat=now
                    self.unidentified=False;self.awaiting=None
                    self.book['profiles'][port]=profile;self.book['last']=port
                    self._save()
                    self.last_unknown=signature
                    self.changed('connected',dict(profile,readings=readings),profile['name']+' connected.')
                    return
            remembered_present=any(port in self.book['profiles'] for port in devices)
            grace=remembered_present and (self.attempts<3 or now-self.signature_since<3)
            if self.awaiting in devices:
                self.awaiting=None;self.last_unknown=signature;self.unidentified=True
                self.changed('unknown',None,'The radio did not answer. Check its power and cable, then say the manufacturer and model again.')
            elif signature!=self.last_unknown and not grace:
                self.last_unknown=signature;self.unidentified=True
                self.changed('unknown',None,'New serial device detected. Radio not identified. Say the radio manufacturer and model.')

    def specify_model(self,text):
        name=re.sub('[^a-z0-9]','',text.lower()).replace('one','1')
        model=name.removeprefix('yaesu')
        with self.lock:
            devices=self.devices()
            if len(devices)!=1:return 'Please connect just one radio for setup.'
            port=next(iter(devices))
            if model in ('ftx1','ftx1f'):
                self.forced.add(port);self.requested.pop(port,None)
            else:
                from hamlib_adapter import find_model
                found=find_model(text)
                if found is None:return 'That model was not uniquely matched in the installed Hamlib list. Please say the manufacturer and full model number again.'
                self.forced.discard(port)
                self.requested[port]=dict(driver='hamlib',model_id=found['model_id'],
                    name=found['maker']+' '+found['model'],identification='hamlib:'+str(found['model_id']))
            self.next_scan=0;self.awaiting=port
            return 'Checking the radio.'

    def run(self,scanned=None):
        while True:
            try:self.tick()
            except Exception as error:self.changed('error',None,str(error))
            if scanned is not None:scanned.set()
            time.sleep(.5)
