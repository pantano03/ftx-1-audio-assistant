"""FTX-1 adapter for identification, radio settings, receiver audio and meters."""
import glob
import re
import time
import serial
import threading
from functools import wraps
from hamlib_adapter import RIG

SERIAL_LOCK = threading.RLock()
ACTIVE_PORT = None
ACTIVE_BAUD = 38400
ACTIVE_ENABLED = True  # Standalone adapter tests; app enables only after identification.
ACTIVE_PROFILE = {}
NATIVE_SERIAL = None
NATIVE_KEY = None

def close_native():
    global NATIVE_SERIAL,NATIVE_KEY
    if NATIVE_SERIAL is not None:
        try:NATIVE_SERIAL.close()
        except OSError:pass
    NATIVE_SERIAL=None;NATIVE_KEY=None

def configure(profile):
    global ACTIVE_PORT, ACTIVE_BAUD, ACTIVE_ENABLED, ACTIVE_PROFILE
    with SERIAL_LOCK:
        key=(profile.get('port'),profile.get('baud'),profile.get('identification')) if profile and profile.get('driver')!='hamlib' else None
        if key!=NATIVE_KEY:close_native()
        if profile is not None and profile.get('driver')=='hamlib':RIG.open(profile)
        else:RIG.close()
        ACTIVE_ENABLED = profile is not None
        ACTIVE_PORT = profile['port'] if profile else None
        ACTIVE_BAUD = profile['baud'] if profile else 38400
        ACTIVE_PROFILE = profile if profile is not None else {}

def selected_ports():
    if not ACTIVE_ENABLED:return []
    return [ACTIVE_PORT] if ACTIVE_PORT else glob.glob('/dev/serial/by-id/*CP2105*if00*')

def native_connection(port):
    global NATIVE_SERIAL,NATIVE_KEY
    cache=bool(ACTIVE_PROFILE.get('port'))
    key=(port,ACTIVE_BAUD,ACTIVE_PROFILE.get('identification'))
    if cache and NATIVE_SERIAL is not None and NATIVE_KEY==key and getattr(NATIVE_SERIAL,'is_open',False):
        return NATIVE_SERIAL
    if cache:close_native()
    connection=serial.Serial(port=None,baudrate=ACTIVE_BAUD,timeout=.15,write_timeout=1,exclusive=True)
    connection.dtr=False;connection.rts=False;connection.port=port
    connection.open();time.sleep(.01)
    if cache:NATIVE_SERIAL=connection;NATIVE_KEY=key
    return connection

def release_native(connection):
    # Configured devices retain their single exclusive UART session; standalone
    # diagnostic calls without a profile retain the previous open/close behavior.
    if connection is not NATIVE_SERIAL:connection.close()

def serialized(function):
    @wraps(function)
    def call(*args, **kwargs):
        with SERIAL_LOCK:
            return function(*args, **kwargs)
    return call

def read_reply(connection,command,pattern,timeout=.35,attempts=2):
    """Retry only read-only queries, including partially delivered USB frames."""
    if command not in ('ID;','FA;','MD0;','PC;','AG0;','AG1;','TX;','ST;','FT;','RM5;','RM6;','SM0;'):
        raise ValueError('Unsupported query')
    for attempt in range(attempts):
        connection.reset_input_buffer()
        connection.write(command.encode('ascii'));connection.flush()
        deadline=time.monotonic()+timeout
        pending=b''
        while time.monotonic()<deadline:
            pending+=connection.read_until(b';',size=256)
            if len(pending)>4096:break
            while b';' in pending:
                frame,pending=pending.split(b';',1)
                if frame==b'?':raise ValueError(f'Radio rejected the {command[:-1]} query.')
                match=re.fullmatch(pattern,frame.decode('ascii',errors='replace'))
                if match:return match
        if attempt+1<attempts:time.sleep(.01)
    raise ValueError(f'Radio did not answer {command[:-1]} after {attempts} read attempts.')

MODES = {'1':'lower sideband', '2':'upper sideband', '3':'C W upper',
         '4':'F M', '5':'A M', '6':'R T T Y lower', '7':'C W lower',
         '8':'data lower sideband', '9':'R T T Y upper', 'A':'data F M',
         'B':'narrow F M', 'C':'data upper sideband', 'D':'narrow A M',
         'E':'P S K', 'F':'narrow data F M', 'H':'C four F M digital narrow',
         'I':'C four F M voice wide'}

def setting_frame(action, value, current):
    if ACTIVE_PROFILE.get('driver')=='hamlib':
        RIG.validate(action,value,current)
        return None
    if action == 'frequency' and type(value) is int and 30000 <= value <= 470000000:
        return f'FA{value:09d};'
    if action == 'mode' and value in MODES:
        return f'MD0{value};'
    if action == 'power' and type(value) is int:
        maximum = 10 if current['power_unit'] == 'field head' else 100
        if not 5 <= value <= maximum:
            raise ValueError(f'For this radio configuration, choose power from 5 to {maximum} watts.')
        if current['power_unit']=='radio':return f'PC{value:03d};'
        selector = 1 if current['power_unit'] == 'field head' else 2
        return f'PC{selector}{value:03d};'
    raise ValueError('Unsupported setting.')

@serialized
def snapshot(change=None, expected=None):
    if ACTIVE_PROFILE.get('driver')=='hamlib':return RIG.snapshot(MODES,change,expected)
    ports = selected_ports()
    if len(ports) != 1:
        raise ValueError('Radio connection unavailable or ambiguous.')
    connection = native_connection(ports[0])
    try:
        def query(command,pattern,timeout=.35):
            return read_reply(connection,command,pattern,timeout=timeout)
        identity=ACTIVE_PROFILE.get('identification','ID0840;').rstrip(';')
        query('ID;', re.escape(identity))
        power_pattern = r'PC([12])(\d{3})' if identity == 'ID0840' else r'PC([12])?(\d{3})'
        def readings():
            hz = int(query('FA;', r'FA(\d{9})')[1])
            mode = query('MD0;', r'MD0([1-9A-FHI])')[1]
            power = query('PC;', power_pattern)
            return dict(frequency=hz, mode=MODES[mode], power=int(power[2]),
                        power_unit='field head' if power[1] == '1' else 'amplifier' if power[1]=='2' else 'radio',
                        radio_port=ports[0])
        current = readings()
        if ACTIVE_PROFILE.get('driver')=='yaesu_ascii' and 'audio_channels' not in ACTIVE_PROFILE:
            channels=[]
            for channel in ('0','1'):
                try:
                    gain=int(query(f'AG{channel};',rf'AG{channel}(\d{{3}})',timeout=.2)[1])
                    if 0<=gain<=255:channels.append(channel)
                except ValueError:pass
            ACTIVE_PROFILE['audio_channels']=channels
        if change is None:
            return current
        if expected is None or current != expected:
            raise ValueError('Radio settings or connection changed. Please repeat your setting command.')
        action, value = change
        frame = setting_frame(action, value, current)
        connection.write(frame.encode('ascii'))
        connection.flush()
        time.sleep(.15)
        try:
            actual = readings()
        except Exception as error:
            raise ValueError('The setting was sent, but verification failed. Please read the radio setting before trying again.') from error
        target = MODES[value] if action == 'mode' else value
        if action == 'power' and actual['power_unit'] != current['power_unit']:
            raise ValueError('Radio power configuration changed during readback. Please read power and try again.')
        if actual[action] != target:
            raise ValueError('Radio readback did not match the requested setting. Please read the current setting.')
        return actual
    finally:
        release_native(connection)

@serialized
def swr_sample(expected_port):
    """Read the SWR meter only during local TX with forward power present."""
    if ACTIVE_PROFILE.get('driver') != 'ftx1' or ACTIVE_PROFILE.get('identification') != 'ID0840;':
        raise ValueError('S W R readback is available for the F T X one.')
    if not expected_port or selected_ports() != [expected_port]:
        raise ValueError('Radio connection unavailable or changed.')
    connection = native_connection(expected_port)
    try:
        read_reply(connection, 'ID;', r'ID0840')
        tx = read_reply(connection, 'TX;', r'TX([012])')[1]
        if tx != '2':
            return tx != '0', None

        def meter(selector):
            # Yaesu shows a fixed 000 suffix. Some firmware replies omit it.
            raw = int(read_reply(connection, f'RM{selector};', rf'RM{selector}(\d{{3}})(?:000)?')[1])
            if raw > 255:
                raise ValueError('Radio returned an invalid meter reading.')
            return raw

        raw = meter(6) if meter(5) > 0 else None
        tx = read_reply(connection, 'TX;', r'TX([012])')[1]
        return tx != '0', raw if tx == '2' else None
    finally:
        release_native(connection)

@serialized
def signal_sample(expected_port):
    """Read the MAIN receiver's S-meter (0-255); None if the radio is transmitting."""
    if ACTIVE_PROFILE.get('driver') != 'ftx1' or ACTIVE_PROFILE.get('identification') != 'ID0840;':
        raise ValueError('Signal reports are available for the F T X one.')
    if not expected_port or selected_ports() != [expected_port]:
        raise ValueError('Radio connection unavailable or changed.')
    connection = native_connection(expected_port)
    try:
        read_reply(connection, 'ID;', r'ID0840')
        raw = int(read_reply(connection, 'SM0;', r'SM0(\d{3})')[1])
        if raw > 255:
            raise ValueError('Radio returned an invalid meter reading.')
        # Checked after the meter, so a reading taken while keying is discarded.
        return raw if read_reply(connection, 'TX;', r'TX([012])')[1] == '0' else None
    finally:
        release_native(connection)

@serialized
def zero_in_cw(expected):
    """Run the radio's CW auto zero-in once on MAIN and return the new readings.

    ZI is set-only and has no acknowledgement, so the dial is watched instead.
    """
    if ACTIVE_PROFILE.get('driver') != 'ftx1' or ACTIVE_PROFILE.get('identification') != 'ID0840;':
        raise ValueError('C W zero in is available for the F T X one.')
    if snapshot() != expected:
        raise ValueError('Radio settings or connection changed. Please repeat your command.')
    connection = native_connection(expected['radio_port'])
    try:
        if read_reply(connection, 'TX;', r'TX([012])')[1] != '0':
            raise ValueError('Release the key, then say zero in again.')
        connection.reset_input_buffer()
        connection.write(b'ZI0;')
        connection.flush()
        if connection.read_until(b';', size=256) == b'?;':
            raise ValueError('Radio rejected zero in. Nothing was changed.')
        try:
            previous = expected['frequency']
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                hz = int(read_reply(connection, 'FA;', r'FA(\d{9})')[1])
                if hz == previous != expected['frequency']:
                    break  # Moved, and has now settled.
                previous = hz
                time.sleep(.15)
        except ValueError as error:
            raise ValueError('Zero in was sent, but the frequency could not be read. Please read the frequency.') from error
    finally:
        release_native(connection)
    return snapshot()

@serialized
def tuning_context():
    """Read-only tuning interlock; never sends a TX/PTT setting command.

    Minimums are documented for FTX-1 PC selectors, not inferred from battery
    capacity or an external amplifier's rating. Other profiles need validation.
    """
    if ACTIVE_PROFILE.get('driver')!='ftx1' or ACTIVE_PROFILE.get('identification')!='ID0840;':
        raise ValueError('Field tuning is not yet verified for this radio profile.')
    ports=selected_ports()
    if len(ports)!=1:raise ValueError('Radio connection unavailable.')
    connection=native_connection(ports[0])
    try:
        read_reply(connection,'ID;',r'ID0840')
        if read_reply(connection,'TX;',r'TX([012])')[1]!='0':
            raise ValueError('Release the key and stop transmitting before changing tuning settings.')
        if read_reply(connection,'ST;',r'ST([01])')[1]!='0' or read_reply(connection,'FT;',r'FT([01])')[1]!='0':
            raise ValueError('Field tuning requires split off and the main transmit VFO.')
        return dict(driver='ftx1',identification='ID0840;',port=ports[0],minimum_power=5)
    finally:release_native(connection)

@serialized
def receiver_audio(gains=None, expected_port=None):
    """Read both AF gains; optionally set ONLY the explicitly supplied channels.

    The caller must durably journal original gains before using this setter.
    Identity is checked on every connection; no TX/keying port is opened.
    """
    if ACTIVE_PROFILE.get('driver')=='hamlib':return RIG.receiver_audio(gains,expected_port)
    ports = selected_ports()
    if len(ports) != 1 or expected_port is not None and ports[0] != expected_port:
        raise ValueError('Receiver audio radio connection unavailable or changed.')
    if gains is not None and any(channel not in ('0','1') or type(value) is not int
                                 or not 0 <= value <= 255 for channel,value in gains.items()):
        raise ValueError('Invalid receiver audio gain')
    connection = native_connection(ports[0])
    try:
        def query(command,pattern):
            return read_reply(connection,command,pattern.rstrip(';'))
        identity=ACTIVE_PROFILE.get('identification','ID0840;')
        query('ID;',re.escape(identity))
        channels=ACTIVE_PROFILE.get('audio_channels',['0','1'])
        if not channels:raise ValueError('Receiver AF control not supported by this profile.')
        if gains is not None:
            for channel,value in gains.items():
                if channel not in channels:raise ValueError('Receiver channel unsupported.')
                connection.write(f'AG{channel}{value:03d};'.encode('ascii'))
                connection.flush()
                time.sleep(.015)
                for _ in range(3):
                    actual=int(query(f'AG{channel};',rf'AG{channel}(\d{{3}});')[1])
                    if actual==value:break
                    time.sleep(.02)
                else:raise ValueError('Receiver audio setting was not verified.')
        result={channel:int(query(f'AG{channel};',rf'AG{channel}(\d{{3}});')[1]) for channel in channels}
        if any(not 0 <= value <= 255 for value in result.values()):
            raise ValueError('Receiver returned an invalid gain.')
        if gains is not None and any(result[channel]!=value for channel,value in gains.items()):
            raise ValueError('Final receiver audio readback did not match the requested gain.')
        return dict(port=ports[0],gains=result,identification=identity,baud=ACTIVE_BAUD)
    finally:
        release_native(connection)

@serialized
def ping():
    if ACTIVE_PROFILE.get('driver')=='hamlib':
        RIG.readings(MODES)
        return ACTIVE_PROFILE['identification']
    ports=selected_ports()
    if len(ports)!=1:return None
    connection=native_connection(ports[0])
    try:
        identity=ACTIVE_PROFILE.get('identification','ID0840;')
        read_reply(connection,'ID;',re.escape(identity.rstrip(';')))
        return identity
    finally:release_native(connection)
