"""Offline speech assistant with explicitly confirmed FTX-1 settings."""
import json
import signal
import re
import subprocess
import tempfile
import threading
import time
import wave
from contextlib import ExitStack
from collections import OrderedDict, deque
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from piper import PiperVoice
from cat_radio import snapshot, setting_frame, MODES, configure, ping, swr_sample, signal_sample, tuning_context, zero_in_cw, SERIAL_LOCK
from field_tuning import FieldTuning
from audio_controls import capture, cue, watch_controls
from voice_activity import warm_detector
import assistant_updates as UPDATES
from radio_audio import RadioAudio
from radio_connection import Connections
import system_power
from speech_recognition import encoder_context, PROMPT
from recognition_engine import transcribe
from mode_commands import mode_command
from command_help import UnrecognizedCommand, is_help, spoken_help
from speech_stream import confirmation_question, prefetched_sentences
from storage import save_text

ROOT = Path(__file__).resolve().parent
TUNING = FieldTuning(ROOT / '.field-tuning.json',snapshot,setting_frame,tuning_context,MODES,SERIAL_LOCK)
AUDIO = 'plughw:CARD=P10S,DEV=0'
STATE = dict(frequency=None, mode=None, power=None, radio_connected=False,pending=None,confirmations=True,
             status='Loading voice', transcript='', seconds=None,last_activity=time.time())
STATE['assistant_version'] = UPDATES.installed_version(ROOT)
RADIO_AUDIO = RadioAudio(ROOT / '.receiver-audio-recovery.json',
                        lambda error: STATE.update(radio_audio_error=error),
                        timing=lambda value:STATE.update(mute_timing=value))
LOCK = threading.RLock()
REC = None
BUSY = False
MAINTENANCE = False
MAINTENANCE_UNTIL = 0
MAINTENANCE_SPEAKING = False
# A killed job never releases its hold. These exceed the systemd limits of the
# weekly package job (45 minutes) and the update worker (3 minutes).
MAINTENANCE_SECONDS = {'/maintenance/acquire':50*60,'/maintenance/update-acquire':5*60}
SHUTTING_DOWN = False
VOLUME_NOTICE = None
CONNECTION_NOTICES = deque(maxlen=8)
STOP_CAPTURE = threading.Event()
CANCEL_CAPTURE = threading.Event()
CONFIRM_CAPTURE = threading.Event()
HELP_CANCEL = threading.Event()
HELP_ACTIVE = False
HELP_PLAYER = None
WORK = tempfile.TemporaryDirectory(prefix='ftx-voice-')
WAV = Path(WORK.name) / 'recording.wav'
VOICE = PiperVoice.load(str(ROOT / 'models/en_US-lessac-high.onnx'))
SPEECH_CACHE = OrderedDict()

ONES = dict(zip('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(), range(20)))
ONES['oh'] = 0
TENS = dict(zip('twenty thirty forty fifty sixty seventy eighty ninety'.split(), range(20, 100, 10)))
SHUTDOWN_PHRASES={'shutdown','shut down','shut down the assistant','shutdown the assistant',
                  'power off','turn off the assistant'}
# Hamlib's FTX-1 table uses Yaesu defaults pending hardware calibration.
# https://github.com/Hamlib/Hamlib/blob/master/rigs/yaesu/ftx1/ftx1.h
SWR_SCALE = ((12, 1.0), (39, 1.35), (65, 1.5), (89, 2.0), (242, 5.0))
# Raw S-meter value at S0 through S9, from the same Hamlib table (FTX1_STR_CAL).
S_UNITS = (0, 12, 27, 40, 55, 65, 80, 95, 112, 130)
SIGNAL_SECONDS = 2  # Long enough to catch a voice peak between words.
# Voice stations normally sit on a whole kilohertz, except on 60 meters, where
# the usual channel dial settings end in .5 (5330.5, 5346.5, 5371.5, 5403.5).
ROUND_MODES = ('upper sideband', 'lower sideband', 'A M', 'narrow A M')
SIXTY_METERS = (5330000, 5407000)

def parse_shutdown(text):
    return re.sub(r'\s+',' ',re.sub(r'[.!?;,]','',text.lower())).strip() in SHUTDOWN_PHRASES

def parse_confirmations(text):
    """True to enable, False to disable, None if it is another command."""
    text = ' '.join(re.sub(r'[.!?;,]', '', text.lower()).split())
    match = (re.fullmatch(r'(enabled?|disabled?|turn on|turn off)(?: the)? confirmations?', text) or
             re.fullmatch(r'turn(?: the)? confirmations? (on|off)', text))
    return None if match is None else match[1].startswith('enable') or match[1].endswith('on')

def single_digits(parts):
    """Join individually spoken digits, as words or numerals; None if any is not one."""
    if parts and all(re.fullmatch('[0-9]', p) or ONES.get(p, 10) < 10 for p in parts):
        return ''.join(p if p.isdigit() else str(ONES[p]) for p in parts)
    return None

def below_hundred(parts):
    if len(parts) == 1 and parts[0] in ONES:
        return ONES[parts[0]]
    if parts and parts[0] in TENS and (len(parts) == 1 or len(parts) == 2 and 0 < ONES.get(parts[1], 0) < 10):
        return TENS[parts[0]] + (ONES[parts[1]] if len(parts) == 2 else 0)
    return None

def whole(text, error='Please repeat the frequency using individual digits after point.'):
    if re.fullmatch('[0-9]+', text):
        return text
    parts = text.split()
    digits = single_digits(parts)
    if digits is not None:
        return digits
    value = below_hundred(parts)
    if value is not None:
        return str(value)
    hundreds = 1 if parts[0] == 'a' and parts[1:2] == ['hundred'] else ONES.get(parts[0], 0) if parts else 0
    if 0 < hundreds < 10 and len(parts) > 1:
        rest = parts[1:]
        if rest[0] == 'hundred':  # "one hundred (and) forty six"
            rest = rest[2:] if rest[1:2] == ['and'] and len(rest) > 2 else rest[1:]
            if not rest:
                return str(hundreds * 100)
            value = below_hundred(rest)
        else:  # "one forty six" means 146.
            value = below_hundred(rest)
        if value:
            return str(hundreds * 100 + value)
    raise ValueError(error)

def parse(text):
    text = re.sub(r'[!?;,]', '', text.lower()).strip().rstrip('.')
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text)  # "twenty-one"
    text = re.sub(r'(?<=[0-9])(?=(?:mhz|khz|hz|megahertz|kilohertz|hertz|watts?|w)\b)', ' ', text)
    text = re.sub(r'^(?:set|change)(?: the)? (frequency|power)(?: to)? ', r'set \1 to ', text)
    if is_help(text):
        return 'help', None
    if UPDATES.action(text):
        return 'assistant_update', None
    if parse_shutdown(text):
        return 'shutdown',None
    confirmations = parse_confirmations(text)
    if confirmations is not None:
        return 'confirmations', confirmations
    if text in ('start field tuning','start tuning','finish tuning','finish field tuning'):
        return ('start field tuning' if text.startswith('start') else 'finish tuning'),None
    if re.fullmatch(r'(?:(?:read|check)(?: the)? )?s[. ]*w[. ]*r', text):
        return 'read swr', None
    if re.fullmatch(r"(?:(?:read|give me|what is|what's)(?: the| a| my)? )?signal report", text):
        return 'signal report', None
    # Whisper may write "zero in" as "0 in", "zero-in" or "zeroing".
    if re.fullmatch(r'(?:zero|0)[- ]?(?:in|ing|beat)(?: on)?(?: the)?(?: (?:frequency|signal|station))?', text):
        return 'zero in', None
    aliases = {}
    for parameter in ('frequency', 'mode', 'power'):
        for phrase in (parameter, 'current ' + parameter, 'read ' + parameter,
                       'read the ' + parameter, 'tell me the ' + parameter,
                       'what is the ' + parameter, "what's the " + parameter,
                       'what is my ' + parameter):
            aliases[phrase] = 'read ' + parameter
    text = aliases.get(text, text)
    if text in ('status', 'read frequency', 'read mode', 'read power', 'confirm', 'cancel', 'repeat'):
        return text, None
    selected_mode=mode_command(text)
    if selected_mode is not None:return selected_mode
    power_match = re.fullmatch(r'set power(?: to)? (.+?)(?: (?:watts?|w))?', text)
    if power_match:
        return 'set power', int(whole(power_match[1], 'Please repeat the power as a whole number of watts.'))
    # Unrecognized speech must never fall through to numeric-setting prompts.
    numeric_words = set(ONES) | set(TENS) | {'hundred', 'point', 'megahertz', 'mhz', 'kilohertz', 'khz', 'hertz', 'hz'}
    if not text.startswith(('set frequency ',)) and any(
            token not in numeric_words and not re.fullmatch(r'\d+(?:\.\d+)?', token)
            for token in text.split()):
        raise UnrecognizedCommand('Command not recognized.')
    match = re.fullmatch(r'(?:set frequency(?: to)? )?(.+?)(?: (megahertz|mhz|kilohertz|khz|hertz|hz))?', text)
    if not match:
        raise UnrecognizedCommand('Command not recognized.')
    number, unit = match.groups()
    pieces = re.split(r'\s+point\s+|\.', number)
    if len(pieces) > 2:
        raise ValueError('Please say one frequency.')
    integer = whole(pieces[0])
    fraction = ''
    if len(pieces) == 2:
        fraction = pieces[1]
        if not fraction.isdigit():
            fraction = single_digits(fraction.split())
            if fraction is None:
                raise ValueError('Please use individual digits after point.')
    value = Decimal(integer + ('.' + fraction if fraction else ''))
    hz = value * (1000 if unit in ('khz', 'kilohertz') else 1 if unit in ('hz', 'hertz') else 1000000)
    if hz != int(hz) or not 1 <= hz < 100_000_000_000:
        raise ValueError('Frequency is outside the supported range.')
    return 'set frequency', int(hz)

def frequency(hz):
    digits = f'{hz % 1000000:06d}'.rstrip('0').ljust(3, '0')
    return f'{hz // 1000000} point ' + ' '.join(digits) + ' megahertz'

def reading_description(parameter, readings):
    if parameter == 'frequency':
        return 'Frequency. ' + frequency(readings['frequency'])
    if parameter == 'mode':
        mode = readings['mode']
        return 'Mode. ' + mode if mode is not None else 'Mode readback is not supported by this radio profile.'
    power = readings['power']
    if power is None:
        return 'Power readback in watts is not supported by this radio profile.'
    watts = f'{power:.1f}'.removesuffix('.0')
    return f"Configured {readings['power_unit']} power. {watts} watts."

def swr_description(raw):
    if raw >= SWR_SCALE[-1][0]:
        return 'Estimated S W R, five to one or higher.'
    ratio = SWR_SCALE[0][1]
    for (low, low_ratio), (high, high_ratio) in zip(SWR_SCALE, SWR_SCALE[1:]):
        if raw <= high:
            ratio = low_ratio + (high_ratio - low_ratio) * (max(raw, low) - low) / (high - low)
            break
    return f'Estimated S W R, {ratio:.1f} to one.'

def signal_description(raw):
    """Readability is always given as five; only strength comes from the radio."""
    strength = min(range(len(S_UNITS)), key=lambda unit: abs(S_UNITS[unit] - raw))
    if strength == 0:
        return 'No signal on the meter.'
    digits = {value: word for word, value in ONES.items()}
    return f'Received five {digits[strength]}.'

def read_signal():
    """Report the strongest reading over a short window; speech peaks come and go."""
    port = STATE.get('radio_port')
    STATE['signal_raw'] = None
    STATE['status'] = 'Reading signal strength'
    peak = 0
    deadline = time.monotonic() + SIGNAL_SECONDS
    while True:
        raw = signal_sample(port)
        if raw is None:
            speak('Release the key, then ask for the signal report again.')
            return
        peak = max(peak, raw)
        if time.monotonic() >= deadline:
            break
        time.sleep(.05)
    STATE['signal_raw'] = peak
    speak(signal_description(peak))

def zero_in():
    """CW uses the radio's own zero-in. Voice can only assume a whole kilohertz."""
    if TUNING.active:raise ValueError('Finish tuning before changing operating settings.')
    baseline = snapshot()
    STATE.update(baseline)
    mode, hz = baseline['mode'], baseline['frequency']
    if mode in ('C W upper', 'C W lower'):
        propose_change(dict(action='zero_in', baseline=baseline,
                            prompt=confirmation_question('Zero in on the C W signal')))
        return
    if mode not in ROUND_MODES:
        raise ValueError('Zero in works in sideband, A M and C W. Nothing was changed.')
    if SIXTY_METERS[0] <= hz <= SIXTY_METERS[1]:
        raise ValueError('Stations on 60 meters are often not on a whole kilohertz. Nothing was changed. Please say the frequency.')
    below, offset = hz - hz % 1000, hz % 1000
    if offset == 0:
        speak('Already on a whole kilohertz. ' + frequency(hz) + '.')
        return
    if offset == 500:
        raise ValueError('Halfway between ' + frequency(below) + ' and ' + frequency(below + 1000) +
                         '. Nothing was changed. Please say the frequency.')
    target = below + 1000 if offset > 500 else below
    setting_frame('frequency', target, baseline)
    propose_change(dict(action='frequency', value=target, baseline=baseline,
                        prompt=confirmation_question('Set ' + setting_description('frequency', target))))

def read_swr():
    port = STATE.get('radio_port')
    raw = None
    STATE['swr_raw'] = None
    transmitting, _ = swr_sample(port)
    if transmitting:
        speak('Release the key, then say read S W R again.')
        return
    speak('With an antenna or dummy load connected, key briefly, then release.')
    deadline = time.monotonic() + 15
    saw_transmit = False
    while time.monotonic() < deadline:
        transmitting, sample = swr_sample(port)
        if transmitting:
            if not saw_transmit:
                deadline = time.monotonic() + 10
                STATE['status'] = 'Reading SWR. Release the key to hear the result.'
                saw_transmit = True
            if sample is not None:
                raw = sample
        elif saw_transmit:
            break
        time.sleep(.1)
    if transmitting:
        STATE['status'] = 'SWR check timed out during transmit. Release the key and try again.'
    elif raw is None:
        speak('No S W R reading.')
    else:
        STATE['swr_raw'] = raw
        speak(swr_description(raw))

@RADIO_AUDIO.muted
def speak(text, help_audio=False):
    global HELP_PLAYER
    STATE['status'] = text
    start = time.monotonic()
    cached = SPEECH_CACHE.get(text)
    chunks = iter(cached) if cached is not None else VOICE.synthesize(text)
    saved = []
    player = None
    synthesis = ExitStack()
    try:
        if help_audio and cached is None:
            chunks = synthesis.enter_context(prefetched_sentences(chunks, HELP_CANCEL))
        for chunk in chunks:
            if help_audio and HELP_CANCEL.is_set():
                break
            if cached is None:
                data = (chunk.sample_rate, chunk.sample_channels, chunk.audio_int16_bytes)
            else:
                data = chunk
            if player is None:
                STATE['speech_prepare_seconds'] = round(time.monotonic() - start, 3)
                player = subprocess.Popen(['aplay', '-q', '-D', AUDIO, '-t', 'raw',
                    '-f', 'S16_LE', '-r', str(data[0]), '-c', str(data[1])], stdin=subprocess.PIPE)
                if help_audio:
                    with LOCK:
                        HELP_PLAYER = player
                        if HELP_CANCEL.is_set():
                            stop_help_player(player)
            try:
                player.stdin.write(data[2])
                player.stdin.flush()
            except (BrokenPipeError, OSError):
                if help_audio and HELP_CANCEL.is_set():
                    break
                raise
            saved.append(data)
        if player is not None:
            try:
                player.stdin.close()
            except (BrokenPipeError, OSError):
                if not (help_audio and HELP_CANCEL.is_set()):
                    raise
            if help_audio and HELP_CANCEL.is_set():
                stop_help_player(player)
                player.wait(timeout=3)
                return
            if player.wait(timeout=120) != 0 and not (help_audio and HELP_CANCEL.is_set()):
                raise RuntimeError('Speaker playback failed')
        if help_audio and HELP_CANCEL.is_set():
            return  # Never cache a partial announcement as a complete reply.
        if cached is None:
            SPEECH_CACHE[text] = saved
            # Cache synthesized replies only, never replace live CAT queries.
            if len(SPEECH_CACHE) > 24:
                SPEECH_CACHE.popitem(last=False)
        else:
            SPEECH_CACHE.move_to_end(text)
    finally:
        if help_audio:
            with LOCK:
                if HELP_PLAYER is player:
                    HELP_PLAYER = None
        if player is not None and player.poll() is None:
            player.kill()
            player.wait()
        synthesis.close()


def stop_help_player(player):
    if player is not None and player.poll() is None:
        try:
            player.terminate()
        except ProcessLookupError:
            pass  # Playback finished between poll and terminate.


def say_help(unrecognized=False):
    global HELP_ACTIVE
    with LOCK:
        STATE['pending'] = None
        HELP_CANCEL.clear()
        HELP_ACTIVE = True
        STATE['help_playing'] = True
    try:
        # One playback process spans the entire guide; look-ahead synthesis
        # keeps the next short sentence ready while existing PCM is playing.
        speak(' '.join(spoken_help(unrecognized=unrecognized)), help_audio=True)
    finally:
        with LOCK:
            HELP_ACTIVE = False
            STATE['help_playing'] = False
    if HELP_CANCEL.is_set():
        speak('Help cancelled.')


def command(text):
    try:
        action, value = parse(text)
    except UnrecognizedCommand:
        say_help(unrecognized=True)
        return
    except Exception:
        STATE['pending'] = None
        raise
    if action == 'help':
        say_help()
        return
    if action == 'cancel':
        STATE['pending'] = None
        speak('Cancelled.')
        return
    if action in ('confirm', 'repeat'):
        pending = STATE['pending']
        if pending is None or time.monotonic() > pending['expires']:
            STATE['pending'] = None
            speak('No pending change. Please say the setting again.')
            return
        if action == 'repeat':
            speak(pending['prompt'])
            return
        STATE['pending'] = None  # Never retry a write after an uncertain outcome.
        if pending['action']=='radio_profile':
            speak(CONNECTIONS.specify_model(pending['model']))
            return
        if pending['action']=='shutdown':
            shutdown_system()
            return
        if pending['action']=='assistant_update':
            speak('Installing assistant update.')
            UPDATES.install(pending['update_id'])
            STATE['status']='Installing assistant update'
            return
        apply_change(pending)
        return
    # Any new command supersedes the previous proposal.
    STATE['pending'] = None
    if action=='confirmations':
        set_confirmations(value)
        speak('Confirmations enabled.' if value else 'Confirmations disabled. Radio changes will be made without asking.')
        return
    if action=='assistant_update':
        if TUNING.active:
            raise ValueError('Finish tuning before updating the assistant.')
        speak('Checking for assistant updates.')
        update = UPDATES.check()
        if update['status']=='current':
            speak('The assistant is up to date.')
            return
        prompt=confirmation_question('Update found. Install the assistant update')
        speak(prompt)
        STATE['pending']=dict(action='assistant_update',update_id=update['id'],
                              version=update['version'],prompt=prompt,expires=time.monotonic()+90)
        return
    if action in ('start field tuning','finish tuning'):
        plan=TUNING.plan_start() if action=='start field tuning' else TUNING.plan_finish()
        settings=plan['target'] if action=='start field tuning' else plan['record']['original']
        prompt=confirmation_question(('Field tuning at ' if action=='start field tuning' else 'Restore ')+frequency(settings['frequency'])+', '+settings['mode']+', '+str(settings['power'])+' watts')
        propose_change(dict(action='field_start' if action=='start field tuning' else 'field_finish',
                            plan=plan,prompt=prompt))
        return
    if action=='shutdown':
        if not system_power.available():
            speak('Shutdown needs one time administrator setup. The system will remain on.')
            return
        prompt=confirmation_question('Shut down the assistant')
        speak(prompt)
        STATE['pending']=dict(action='shutdown',prompt=prompt,expires=time.monotonic()+90)
        return
    if action == 'read swr':
        read_swr()
        return
    if action == 'signal report':
        read_signal()
        return
    if action == 'zero in':
        zero_in()
        return
    if action in ('status', 'read frequency', 'read mode', 'read power'):
        readings = snapshot()
        STATE.update(readings)
        if action == 'status':
            speak('. '.join(reading_description(parameter, readings).rstrip('.')
                            for parameter in ('frequency', 'mode', 'power')) + '.')
        else:
            speak(reading_description(action[5:], readings))
        return
    if action.startswith('set '):
        if TUNING.active:raise ValueError('Finish tuning before changing operating settings.')
        parameter = action[4:]
        baseline = snapshot()
        setting_frame(parameter, value, baseline)  # Validate before asking for confirmation.
        prompt = confirmation_question('Set ' + setting_description(parameter, value))
        propose_change(dict(action=parameter, value=value, baseline=baseline, prompt=prompt))

def propose_change(change):
    """Ask for a click, or apply at once if the operator disabled confirmations.

    Only radio changes come here. Updates, shutdown and radio identification
    always wait for a click.
    """
    if not STATE['confirmations']:
        apply_change(change)
        return
    speak(change['prompt'])
    STATE['pending'] = dict(change, expires=time.monotonic() + 90)

def apply_change(change):
    if change['action'] in ('field_start','field_finish'):
        try:
            readings=(TUNING.start(change['plan']) if change['action']=='field_start'
                      else TUNING.finish(change['plan']))
            STATE.update(readings)
            speak(('Field tuning ready. C W. ' + str(readings['power']) + ' watts. ' + frequency(readings['frequency']) + '.')
                  if change['action']=='field_start' else 'Original frequency, mode and power restored.')
        finally:STATE['field_tuning_active']=TUNING.active
        return
    if change['action'] == 'zero_in':
        readings = zero_in_cw(change['baseline'])
        STATE.update(readings)
        if readings['frequency'] == change['baseline']['frequency']:
            speak('The frequency did not move. It may already be zeroed in, or no signal was heard.')
        else:
            speak('Zeroed in. ' + frequency(readings['frequency']) + '.')
        return
    readings = snapshot((change['action'], change['value']), change['baseline'])
    STATE.update(readings)
    # Report the mode actually read back: Hamlib cannot tell the C4FM modes apart.
    verified = 'mode to ' + readings['mode'] if change['action'] == 'mode' else setting_description(change['action'], change['value'])
    speak('Verified. ' + verified + '.')

def setting_description(parameter, value):
    if parameter == 'frequency':
        return 'frequency to ' + frequency(value)
    if parameter == 'mode':
        return 'mode to ' + MODES[value]
    return f'configured power to {value} watts'

def shutdown_system():
    global SHUTTING_DOWN
    if not system_power.available():
        speak('Shutdown permission is unavailable. The system will remain on.')
        return
    SHUTTING_DOWN=True
    try:
        speak('Shutting down the assistant.')
        # This can run inside a command quiet period. Explicitly restore before
        # requesting power-off; shutdown must not strand a connected radio muted.
        try:RADIO_AUDIO.recover()
        except Exception as error:
            STATE['radio_audio_error']=str(error)  # Durable recovery record retained.
        system_power.poweroff()
    except Exception as error:
        SHUTTING_DOWN=False
        speak('Shutdown failed. The system is still on.')
        print(repr(error),flush=True)

def confirm_pending():
    """Apply a clicked proposal. Every failure must be heard, never only logged."""
    try:
        command('confirm')
    except Exception as error:
        STATE['pending'] = None
        print(repr(error),flush=True)
        speak(str(error) if isinstance(error,ValueError) else
              'Could not complete the command. Please read the current setting before trying again.')

def end_maintenance():
    """Release the idle hold; a wheel reply still playing keeps the audio busy."""
    global BUSY, MAINTENANCE
    with LOCK:
        if MAINTENANCE:
            MAINTENANCE = False
            BUSY = MAINTENANCE_SPEAKING or SHUTTING_DOWN

def expire_maintenance(now):
    with LOCK:
        if MAINTENANCE and now >= MAINTENANCE_UNTIL:
            print('Maintenance hold expired without being released',flush=True)
            end_maintenance()

def announce_maintenance():
    global BUSY, MAINTENANCE_SPEAKING
    try: speak('Maintenance is in progress. Please try again later.')
    finally:
        with LOCK:
            MAINTENANCE_SPEAKING = False
            BUSY = MAINTENANCE or SHUTTING_DOWN

def start_listening(confirmation=False):
    global BUSY, REC
    with LOCK:
        if BUSY: return False
        BUSY = True
        if not confirmation:STATE['last_activity']=time.time()
        REC = True
        STOP_CAPTURE.clear()
        CANCEL_CAPTURE.clear()
        CONFIRM_CAPTURE.clear()
        STATE['listen_requested_at']=time.monotonic()
        epoch = STATE.get('connection_epoch',0)
    threading.Thread(target=record_command, args=(confirmation,epoch), daemon=True).start()
    return True

def wheel_click():
    global BUSY, MAINTENANCE_SPEAKING
    expire_maintenance(time.monotonic())
    with LOCK:
        STATE['last_activity']=time.time()
        if HELP_ACTIVE:
            HELP_CANCEL.set()
            stop_help_player(HELP_PLAYER)
            return
        if MAINTENANCE:
            if not MAINTENANCE_SPEAKING:
                MAINTENANCE_SPEAKING = True
                threading.Thread(target=announce_maintenance,daemon=True).start()
            return
        pending = STATE['pending']
        if pending is not None and REC:
            CONFIRM_CAPTURE.set()
            STOP_CAPTURE.set()
            return
        if BUSY: return
        if pending is not None:
            BUSY = True
    if pending is None:
        start_listening()
        return
    def apply_pending():
        global BUSY
        try: confirm_pending()
        finally:
            with LOCK: BUSY = SHUTTING_DOWN
    threading.Thread(target=apply_pending,daemon=True).start()

@RADIO_AUDIO.muted
def record_command(confirmation=False,epoch=None):
    global BUSY, REC
    recognizing = False
    try:
        requested=STATE.get('listen_requested_at',time.monotonic())
        STATE['listen_timing']={'mute_complete_seconds':round(time.monotonic()-requested,3)}
        def listening_ready():
            STATE['listen_timing']['ready_seconds']=round(time.monotonic()-requested,3)
            STATE['status']='Click to confirm, say cancel, or remain silent to cancel.' if confirmation else 'Listening — pause when finished'
        STATE['status'] = 'Opening microphone'
        result = capture(AUDIO,WAV,STOP_CAPTURE,CANCEL_CAPTURE,
                         listening_ready,confirmation=confirmation,
                         timing=lambda value:STATE['listen_timing'].update(value))
        with LOCK: REC = None
        if confirmation and CONFIRM_CAPTURE.is_set() and not CANCEL_CAPTURE.is_set():
            confirm_pending()
        elif result == 'complete':
            cue(AUDIO,700)
            recognizing = True
            recognize(confirmation=confirmation,epoch=epoch)
        else:
            STATE['pending'] = None
            speak({'cancelled':'Cancelled.', 'no_speech':'Cancelled.' if confirmation else 'I did not hear speech. Press the wheel and try again.',
                   'too_long':'Recording was too long. Please try a shorter command.'}[result])
    except Exception as error:
        STATE['pending'] = None
        STATE['status'] = 'Microphone error. Check the USB speakerphone and try again.'
        print(repr(error),flush=True)
    finally:
        if not recognizing:
            WAV.unlink(missing_ok=True)
            with LOCK:
                REC = None
                BUSY = SHUTTING_DOWN

def long_press():
    global BUSY
    with LOCK:
        if REC:
            CANCEL_CAPTURE.set()
            STOP_CAPTURE.set()
            return
        if BUSY: return  # An already executing CAT operation cannot be undone.
        STATE['pending'] = None
        BUSY = True
    def cancelled():
        global BUSY
        try: speak('Cancelled.')
        finally:
            with LOCK: BUSY = False
    threading.Thread(target=cancelled,daemon=True).start()

def adjust_volume(direction):
    global VOLUME_NOTICE
    STATE['last_activity']=time.time()
    result = subprocess.run(['amixer','-c','P10S','sget','PCM'],capture_output=True,text=True,check=True,timeout=3)
    match = re.search(r'Playback (\d+) \[',result.stdout)
    if not match: raise RuntimeError('Speaker volume unavailable')
    raw = max(0,min(4096,int(match[1]) + direction*128))
    subprocess.run(['amixer','-q','-c','P10S','sset','PCM',str(raw),'unmute'],check=True,timeout=3)
    STATE['volume_raw'] = raw
    save_preference('.speaker-volume', str(raw))
    with LOCK:
        VOLUME_NOTICE = (direction, time.monotonic())

def save_preference(name, text):
    """Persist an operator setting across application restarts and reboots."""
    save_text(ROOT / name, text)

def set_confirmations(enabled):
    # If saving fails, this session is left asking rather than not asking.
    STATE['confirmations'] = True
    save_preference('.confirmations', 'on' if enabled else 'off')
    STATE['confirmations'] = enabled

def restore_confirmations():
    """Only an explicit saved "off" disables them; anything else keeps asking."""
    try:
        STATE['confirmations'] = (ROOT / '.confirmations').read_text().strip() != 'off'
    except (OSError, UnicodeError):
        STATE['confirmations'] = True

def restore_volume():
    saved = ROOT / '.speaker-volume'
    if saved.exists():
        raw = max(0,min(4096,int(saved.read_text())))
        subprocess.run(['amixer','-q','-c','P10S','sset','PCM',str(raw),'unmute'],check=True,timeout=3)
        STATE['volume_raw'] = raw

def controls_status(value):
    if value == 'connected':
        restore_volume()
    STATE['controls'] = value

def claim_volume_notice(now):
    global BUSY, VOLUME_NOTICE
    with LOCK:
        # Do not speak into the microphone or overlap a command reply.
        if BUSY or VOLUME_NOTICE is None or now - VOLUME_NOTICE[1] < .3:
            return None
        direction = VOLUME_NOTICE[0]
        VOLUME_NOTICE = None
        BUSY = True
        return direction

def announce_volume_changes():
    global BUSY
    while True:
        expire_maintenance(time.monotonic())
        notice=None
        with LOCK:
            if not BUSY and CONNECTION_NOTICES:
                notice=CONNECTION_NOTICES.popleft()
                BUSY=True
        if notice is not None:
            try:speak(notice)
            except Exception as error:print(repr(error),flush=True)
            finally:
                with LOCK:BUSY=False
            continue
        direction = claim_volume_notice(time.monotonic())
        if direction is None:
            time.sleep(.05)
            continue
        try:
            speak('Volume up.' if direction > 0 else 'Volume down.')
        except Exception as error:
            print('Volume announcement failed:',repr(error),flush=True)
        finally:
            with LOCK: BUSY = False

def recognize(confirmation=False,epoch=None):
    global BUSY
    auto_confirmation = False
    try:
        STATE['status'] = 'Recognizing speech'
        with wave.open(str(WAV), 'rb') as src:
            import array
            context=encoder_context(src.getnframes(),src.getframerate())
            samples = array.array('h', src.readframes(src.getnframes()))
        if len(samples) < 4800 or not samples or sum(s*s for s in samples) / len(samples) < 10000:
            raise ValueError('I did not hear a command. Please try again.')
        start = time.monotonic()
        STATE['recognition_context']=context
        transcript,backend,fallback = transcribe(ROOT,WAV,context,PROMPT)
        STATE['seconds'] = round(time.monotonic() - start, 2)
        STATE['transcript'] = transcript
        STATE['recognition_backend'] = backend
        STATE['recognition_fallback'] = fallback
        if epoch is not None and epoch != STATE.get('connection_epoch',0) and not (UPDATES.action(STATE['transcript']) or is_help(STATE['transcript'])):
            STATE['pending']=None
            speak('Radio connection changed. Please repeat the command.')
        elif STATE.get('radio_setup_required') and not confirmation and not parse_shutdown(STATE['transcript']) and not UPDATES.action(STATE['transcript']) and not is_help(STATE['transcript']) and parse_confirmations(STATE['transcript']) is None:
            model=STATE['transcript'].strip().rstrip('.')
            if model.lower()=='cancel':
                command('cancel')
            elif not model or len(model)>100:
                speak('Please say the radio manufacturer and model.')
            else:
                prompt=confirmation_question('Use radio '+model)
                speak(prompt)
                STATE['pending']=dict(action='radio_profile',model=model,
                    prompt=prompt,expires=time.monotonic()+90)
                auto_confirmation=True
        elif confirmation:
            # Help and repeat are safe here. Speech can never approve a write.
            try:
                action, _ = parse(STATE['transcript'])
            except UnrecognizedCommand:
                command(STATE['transcript'])
            except ValueError:
                command('cancel')
            else:
                if action == 'repeat':
                    command('repeat')
                    auto_confirmation = STATE['pending'] is not None
                else:
                    command('help' if action == 'help' else 'cancel')
        else:
            previous = STATE['pending']
            command(STATE['transcript'])
            auto_confirmation = STATE['pending'] is not None and STATE['pending'] is not previous
    except ValueError as error:
        STATE['pending'] = None
        speak(str(error))
    except Exception as error:
        STATE['pending'] = None
        speak('Could not complete the command. Please read the current setting before trying again.')
        print(repr(error), flush=True)
    finally:
        WAV.unlink(missing_ok=True)
        with LOCK:
            BUSY = SHUTTING_DOWN
            if auto_confirmation and not SHUTTING_DOWN:
                start_listening(confirmation=True)

PAGE = '''<!doctype html><html lang="en"><meta name="viewport" content="width=device-width"><title>FTX-1 audio assistant</title>
<style>body{font:22px system-ui;max-width:750px;margin:30px auto;padding:20px}button{font:inherit;padding:20px;margin:8px}#status{padding:20px;background:#eee}</style>
<h1>FTX-1 audio assistant</h1><p>Live radio setting changes.</p>
<p>Say “help” or “list commands” for the complete spoken command guide. Unrecognized commands also read the guide.</p>
<p>While help is speaking, click the wheel to stop it and hear “Help cancelled.”</p>
<p>Say “update assistant” to check for assistant updates.</p>
<p>Click the speakerphone wheel, wait for the tone, then speak. Recording finishes after 1.5 seconds of silence. Turn the wheel for volume. After a proposed change and its tone, click to confirm or say “cancel.” Silence for 1.5 seconds cancels. Wait for spoken prompts to finish before clicking.</p>
<p>Say “status” to hear frequency, mode, and power together, or say “read frequency,” “read mode,” or “read power.” For changes, say “set frequency to fourteen point two five zero,” “set mode to upper sideband,” or “set power to five watts.”</p>
<p>With an antenna or dummy load connected, say “read SWR.” After the prompt, key the FTX-1 briefly and release to hear the estimate.</p>
<p>While a station is transmitting, say “signal report” to hear its strength on the S-meter, such as “Received five nine.”</p>
<p>After tuning by ear, say “zero in.” On sideband and AM it moves to the nearest whole kilohertz. On CW it uses the radio’s own zero-in on the signal being received.</p>
<p>Say “start field tuning” for temporary CW and minimum CAT power. Say “finish tuning” to restore the saved frequency, mode and power. Confirm each proposal with the wheel. Keying remains manual.</p>
<p>Say “disable confirmations” to make frequency, mode, power and tuning changes without asking, or “enable confirmations” to be asked again. Updates and shutdown always ask.</p>
<button onclick="send('start')">Listen</button><button onclick="send('cancel')">Cancel</button>
<p id="status" role="status"></p><p id="heard"></p><p id="timing"></p>
<script>async function send(action){let r=await fetch('/'+action,{method:'POST'});if(!r.ok)alert(await r.text());}
setInterval(async()=>{let s=await(await fetch('/status')).json();document.getElementById('status').textContent=s.status;document.getElementById('heard').textContent='Heard: '+s.transcript;document.getElementById('timing').textContent=s.seconds===null?'':'Recognition: '+s.seconds+' seconds';},600);</script></html>'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with LOCK:
            status=dict(STATE,busy=BUSY,recording=bool(REC),maintenance=MAINTENANCE)
        data = json.dumps(status).encode() if self.path == '/status' else PAGE.encode()
        self.send_response(200)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Type', 'application/json' if self.path == '/status' else 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        global BUSY, MAINTENANCE, MAINTENANCE_UNTIL
        if self.path=='/updates/notice':
            if self.client_address[0]!='127.0.0.1':
                self.send_error(403);return
            message=UPDATES.notice()
            if message:
                with LOCK:CONNECTION_NOTICES.append(message)
            self.send_response(204);self.end_headers();return
        if self.path.startswith('/maintenance/'):
            if self.client_address[0]!='127.0.0.1':
                self.send_error(403);return
            with LOCK:
                if self.path in ('/maintenance/acquire','/maintenance/update-acquire'):
                    if BUSY or STATE['pending'] is not None or TUNING.active or (self.path=='/maintenance/acquire' and time.time()-STATE['last_activity']<300):
                        self.send_error(409,'Assistant is in use.');return
                    MAINTENANCE=True;BUSY=True
                    MAINTENANCE_UNTIL=time.monotonic()+MAINTENANCE_SECONDS[self.path]
                elif self.path=='/maintenance/release':end_maintenance()
                else:self.send_error(404);return
            try:RADIO_AUDIO.recover()
            except Exception as error:
                STATE['radio_audio_error']=str(error)
                # With no radio connected there is nothing to restore yet. The
                # durable record survives the restart and is retried then.
                if STATE['radio_connected']:
                    end_maintenance()
                    self.send_error(409,'Receiver audio recovery is pending.');return
            self.send_response(204);self.end_headers();return
        if self.path == '/start':
            if not start_listening():
                self.send_error(409, 'Wait for the reply to finish.')
                return
        elif self.path == '/cancel': long_press()
        elif self.path == '/stop' and REC: STOP_CAPTURE.set()  # Old page compatibility.
        else:
            self.send_error(404)
            return
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass

def connection_changed(event,profile,message):
    with LOCK:
        if event in ('connected','disconnected'):
            STATE['connection_epoch']=STATE.get('connection_epoch',0)+1
            STATE['pending']=None
            if REC:
                CANCEL_CAPTURE.set();STOP_CAPTURE.set()
        if event=='connected':
            STATE.update(profile['readings'])
            STATE.update(radio_connected=True,radio_name=profile['name'],radio_setup_required=False)
            STATE['field_tuning_active']=TUNING.active
            if TUNING.active:message+=' Saved field tuning session. Say finish tuning to restore.'
        elif event=='disconnected':
            STATE.update(radio_connected=False,frequency=None,mode=None,power=None)
        elif event=='unknown':
            STATE.update(radio_connected=False,radio_setup_required=True)
        elif event=='removed':
            STATE['radio_setup_required']=False
            if STATE['pending'] is not None and STATE['pending']['action']=='radio_profile':
                STATE['pending']=None
        elif event=='error':
            STATE['connection_error']=message
            return
        CONNECTION_NOTICES.append(message)

CONNECTIONS=Connections(ROOT / '.radio-profiles.json',configure,snapshot,connection_changed,
                        busy=lambda:BUSY,heartbeat=ping)

if __name__ == '__main__':
    def shutdown(signum, frame):
        try: RADIO_AUDIO.recover()
        finally:
            configure(None)
            raise SystemExit(0)
    signal.signal(signal.SIGTERM,shutdown)
    signal.signal(signal.SIGINT,shutdown)
    # Restore before any startup speech; fail service startup rather than announce
    # at an unintended hardware default. systemd retries after USB becomes ready.
    restore_volume()
    restore_confirmations()
    STATE['speech_detector'] = warm_detector()
    configure(None)
    # An unresponsive radio must not hold up startup: the updater rolls back a
    # release whose status page is not available within 45 seconds.
    scanned=threading.Event()
    threading.Thread(target=CONNECTIONS.run,args=(scanned,),daemon=True).start()
    scanned.wait(10)
    BUSY=True  # Pause further scanning until the startup announcements finish.
    try:RADIO_AUDIO.recover()
    except Exception as error:STATE['radio_audio_error']=str(error)
    update_notice=UPDATES.notice()
    if update_notice:speak(update_notice)
    if CONNECTION_NOTICES:
        speak(CONNECTION_NOTICES.popleft())
    else:speak('Assistant ready. Waiting for a radio.')
    if not STATE['confirmations']:speak('Confirmations are disabled.')
    STATE['field_tuning_active']=TUNING.active
    BUSY=False
    threading.Thread(target=announce_volume_changes,daemon=True).start()
    threading.Thread(target=watch_controls,args=(wheel_click,long_press,adjust_volume,
        controls_status,lambda seconds:STATE.update(button_event_delay_seconds=round(seconds,3))),daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
