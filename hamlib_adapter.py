"""Restricted Hamlib bridge. No raw CAT, TX, PTT, keyer or tuner API is exposed."""
import math
import os
import re
import socket
import subprocess
import time
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent
RUNTIME=ROOT/'vendor/hamlib-runtime'
ENV=dict(os.environ,LD_LIBRARY_PATH=str(RUNTIME/'usr/lib/aarch64-linux-gnu'))
MODE_CODES={'1':'LSB','2':'USB','3':'CW','4':'FM','5':'AM','6':'RTTYR',
            '7':'CWR','8':'PKTLSB','9':'RTTY','A':'PKTFM','B':'FMN',
            'C':'PKTUSB','D':'AMN','E':'PSK','F':'PKTFMN','H':'C4FM','I':'C4FM'}

def executable(name):
    bundled=RUNTIME/'usr/bin'/name
    return str(bundled) if bundled.exists() else name

def normalize(text):
    words={'zero':'0','oh':'0','one':'1','two':'2','three':'3','four':'4',
           'five':'5','six':'6','seven':'7','eight':'8','nine':'9'}
    text=' '.join(words.get(word,word) for word in text.lower().split())
    return re.sub('[^a-z0-9]','',text)

@lru_cache(maxsize=1)
def catalog():
    result=subprocess.run([executable('rigctl'),'-l'],env=ENV,text=True,capture_output=True,check=True,timeout=15)
    models=[]
    for line in result.stdout.splitlines():
        fields=re.split(r'\s{2,}',line.strip())
        if len(fields)<6 or not fields[0].isdigit() or int(fields[0])<1000:continue
        models.append(dict(model_id=int(fields[0]),maker=fields[1],model=fields[2],status=fields[4]))
    return models

def find_model(text):
    wanted=normalize(text)
    matches=[]
    for model in catalog():
        maker=normalize(model['maker']);name=normalize(model['model'])
        aliases={name,maker+name}
        # Common spoken forms: "Icom 7300", "Kenwood 590 S G".
        stripped=re.sub(r'^(?:ic|ts|ft|kx|k)(?=\d)','',name)
        aliases.add(maker+stripped)
        if wanted in aliases:matches.append(model)
    unique={item['model_id']:item for item in matches}
    return next(iter(unique.values())) if len(unique)==1 else None

@lru_cache(maxsize=128)
def configuration(model_id):
    result=subprocess.run([executable('rigctl'),'-m',str(model_id),'-L'],env=ENV,
                          capture_output=True,text=True,check=True,timeout=15)
    return result.stdout

class Hamlib:
    def __init__(self):self.process=None;self.profile=None;self.port=None;self.log=None
    def close(self):
        if self.process is not None:
            self.process.terminate()
            try:self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process=None
        if self.log is not None:self.log.close();self.log=None
        self.profile=None

    def open(self,profile):
        if self.profile==profile and self.process is not None and self.process.poll() is None:return
        self.close()
        model_id=int(profile['model_id'])
        config=configuration(model_id)
        settings={'ptt_type':'None','dtr_state':'OFF','rts_state':'OFF','serial_handshake':'None',
                  'auto_power_on':'0','auto_power_off':'0','auto_disable_screensaver':'0',
                  'poll_interval':'0','cache_timeout':'0','timeout':'500','retry':'0'}
        available=set(re.findall(r'^([a-z0-9_]+):',config,re.M))
        conf=','.join(f'{key}={value}' for key,value in settings.items() if key in available)
        with socket.socket() as temporary:
            temporary.bind(('127.0.0.1',0));self.port=temporary.getsockname()[1]
        args=[executable('rigctld'),'-m',str(model_id),'-r',profile['port'],
              '-P','NONE','-T','127.0.0.1','-t',str(self.port),'-C',conf]
        if profile.get('baud'):args+=['-s',str(profile['baud'])]
        (ROOT/'logs').mkdir(exist_ok=True)
        self.log=(ROOT/'logs/hamlib.log').open('w')
        self.process=subprocess.Popen(args,env=ENV,stdin=subprocess.DEVNULL,stdout=self.log,stderr=self.log)
        end=time.monotonic()+5
        while time.monotonic()<end:
            if self.process.poll() is not None:break
            try:
                with socket.create_connection(('127.0.0.1',self.port),timeout=.1):
                    self.profile=dict(profile)
                    return
            except OSError:time.sleep(.05)
        self.close()
        raise ValueError('Hamlib could not open this radio profile.')

    def call(self,operation,*arguments):
        allowed={'get_freq','get_mode','get_level','set_freq','set_mode','set_level','power2mW','mW2power'}
        if operation not in allowed:raise ValueError('Operation is not allowed.')
        if operation in ('get_level','set_level') and (not arguments or arguments[0] not in ('AF','RFPOWER')):
            raise ValueError('Level is not allowed.')
        for argument in arguments:
            if not re.fullmatch(r'[A-Za-z0-9.+-]+',str(argument)):raise ValueError('Invalid Hamlib argument.')
        if self.process is None or self.process.poll() is not None:raise ValueError('Radio control is disconnected.')
        command='+\\'+operation+(' '+' '.join(map(str,arguments)) if arguments else '')+'\n'
        with socket.create_connection(('127.0.0.1',self.port),timeout=3) as stream:
            stream.settimeout(5)
            stream.sendall(command.encode('ascii'))
            with stream.makefile('rb') as incoming:
                result={}
                for _ in range(64):
                    line=incoming.readline(4096).decode('ascii',errors='replace').strip()
                    if line.startswith('RPRT '):
                        if line!='RPRT 0':raise ValueError('This radio does not support that operation or did not respond.')
                        return result
                    if ':' in line:
                        key,value=line.split(':',1);result[key.strip()]=value.strip()
                    elif line:result['Value']=line
        raise ValueError('Incomplete Hamlib reply.')

    def number(self,operation,*args):
        reply=self.call(operation,*args)
        values=[value for key,value in reply.items() if key!=operation and value]
        if not values:raise ValueError('Radio returned no numeric value.')
        value=float(values[-1])
        if not math.isfinite(value):raise ValueError('Invalid radio value.')
        return value

    def readings(self,spoken_modes):
        hz=round(self.number('get_freq'))
        if not 0<hz<100_000_000_000:raise ValueError('Radio frequency was not plausible.')
        try:
            response=self.call('get_mode');mode=response.get('Mode','')
            if not re.fullmatch('[A-Z0-9-]+',mode):raise ValueError('Radio mode was not recognized.')
        except ValueError:mode=None
        reverse={value:key for key,value in MODE_CODES.items()}
        # Hamlib has one C4FM mode for both digital narrow and voice wide.
        spoken='C four F M' if mode=='C4FM' else spoken_modes.get(reverse.get(mode),mode)
        power=None
        try:
            if mode is None:raise ValueError('Mode unavailable for power conversion')
            relative=self.number('get_level','RFPOWER')
            if not 0<=relative<=1:raise ValueError('Invalid relative power')
            power=self.number('power2mW',relative,hz,mode)/1000
        except ValueError:pass
        return dict(frequency=hz,mode=spoken,power=power,power_unit='radio',
                    radio_port=self.profile['port'],hamlib_mode=mode,
                    power_supported=power is not None)

    def validate(self,action,value,current):
        if action=='frequency' and type(value) is int and 0<value<100_000_000_000:return
        if action=='mode' and value in MODE_CODES:
            if current.get('hamlib_mode') is None:raise ValueError('Mode changes cannot be verified with this radio profile.')
            return
        if action=='power' and type(value) is int and 0<value<=10000:
            if not current.get('power_supported'):raise ValueError('Power control in watts is not supported by this radio profile.')
            relative=self.number('mW2power',value*1000,current['frequency'],current['hamlib_mode'])
            if not 0<=relative<=1:raise ValueError('Power exceeds this radio profile range.')
            actual=self.number('power2mW',relative,current['frequency'],current['hamlib_mode'])
            if abs(actual-value*1000)>max(10,value*5):raise ValueError('Requested power is outside the supported range.')
            return relative
        raise ValueError('Unsupported setting for this radio.')

    def snapshot(self,modes,change=None,expected=None):
        current=self.readings(modes)
        if change is None:return current
        if current!=expected:raise ValueError('Radio settings changed. Please repeat your setting command.')
        action,value=change
        relative=self.validate(action,value,current)
        if action=='frequency':self.call('set_freq',value)
        elif action=='mode':self.call('set_mode',MODE_CODES[value],0)
        else:self.call('set_level','RFPOWER',f'{relative:.9f}')
        actual=self.readings(modes)
        if action=='mode':matched=actual['hamlib_mode']==MODE_CODES[value]
        elif actual[action] is None:matched=False
        else:
            # Radios commonly store power in 255 steps; allow one step of rounding.
            tolerance=max(.05,value/relative/250) if action=='power' and relative else 0
            matched=abs(actual[action]-value)<=tolerance
        if not matched:
            raise ValueError('Radio readback did not match the requested setting.')
        return actual

    def receiver_audio(self,gains=None,expected_port=None):
        if self.profile is None or expected_port is not None and expected_port!=self.profile['port']:
            raise ValueError('Receiver audio connection changed.')
        if gains is not None:
            if set(gains)-{'0'}:raise ValueError('This profile exposes only the current receiver AF control.')
            for value in gains.values():
                if type(value) is not int or not 0<=value<=1_000_000:raise ValueError('Invalid AF value')
                self.call('set_level','AF',f'{value/1_000_000:.6f}')
                read=self.number('get_level','AF')
                if abs(read-value/1_000_000)>.005:raise ValueError('Receiver audio setting was not verified.')
        level=self.number('get_level','AF')
        if not 0<=level<=1:raise ValueError('Invalid receiver AF level.')
        return dict(port=self.profile['port'],gains={'0':round(level*1_000_000)},
                    identification='hamlib:'+str(self.profile['model_id']),gain_max=1_000_000)

RIG=Hamlib()
