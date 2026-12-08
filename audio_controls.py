"""P10S controls and utterance endpoint detection, independent of radio access."""
import glob
import math
import os
import select
import struct
import subprocess
import time

FRAME_SECONDS = .02
FRAME_BYTES = 640  # 16 kHz, mono signed 16-bit, 20 milliseconds.

class Endpoint:
    def __init__(self, silence=1.5, first_speech_timeout=8, maximum=60):
        self.silence = silence
        self.first_speech_timeout = first_speech_timeout
        self.maximum = maximum
        self.frames = self.run = 0
        self.last_voice = None

    def feed(self, voiced):
        self.frames += 1
        elapsed = self.frames * FRAME_SECONDS
        self.run = self.run + 1 if voiced else 0
        # A single false positive after real speech must not restart the pause
        # timer. Require sustained speech both initially and when it resumes.
        if self.run >= 3:
            self.last_voice = self.frames
        if elapsed >= self.maximum:
            return 'too_long'
        # Let speech starting just before the deadline accumulate its three
        # frames. A noise click can defer completion by at most 40 ms.
        if 0 < self.run < 3:
            return None
        if self.last_voice is None:
            return 'no_speech' if elapsed >= self.first_speech_timeout else None
        return 'complete' if self.frames - self.last_voice >= math.ceil(self.silence / FRAME_SECONDS) else None

class Press:
    """One action per release; ignore keyboard auto-repeat and orphan releases."""
    def __init__(self):
        self.started = None
        self.last_release = float('-inf')
    def feed(self, value, now):
        if value == 1 and self.started is None:
            self.started = now
        elif value == 0 and self.started is not None:
            duration = now - self.started
            self.started = None
            # P10S sends valid consumer-key pulses only ~1 ms long.
            # Debounce duplicate clicks, not the width of the HID pulse.
            if now - self.last_release < .2: return None
            self.last_release = now
            return 'long' if duration >= .8 else 'short'

def cue(device, frequency=1000):
    pcm = b''.join(struct.pack('<h', int(2500 * math.sin(2*math.pi*frequency*i/16000)))
                   for i in range(1600))
    subprocess.run(['aplay','-q','-D',device,'-t','raw','-f','S16_LE','-r','16000','-c','1'],
                   input=pcm, check=True, timeout=4)

def capture(device, path, stop, cancel, ready, confirmation=False,timing=None):
    started=time.monotonic()
    from voice_activity import create_detector
    detector = create_detector()
    endpoint = Endpoint(first_speech_timeout=1.5 if confirmation else 8)
    process = subprocess.Popen(['arecord','-q','-D',device,'-f','S16_LE','-r','16000',
                                '-c','1','-t','raw'],stdout=subprocess.PIPE)
    chunks = []
    reason = None
    try:
        # Ensure the microphone is open before the listening cue.
        if not select.select([process.stdout],[],[],3)[0]:
            raise RuntimeError('Microphone did not start')
        microphone_ready=time.monotonic()
        cue(device)
        if timing:timing(dict(microphone_ready_seconds=round(microphone_ready-started,3),
                              cue_seconds=round(time.monotonic()-microphone_ready,3),
                              speech_detector=detector.backend))
        # Discard audio queued during the cue; microphone and speaker are separate USB endpoints.
        os.set_blocking(process.stdout.fileno(),False)
        while select.select([process.stdout],[],[],0)[0]:
            if not os.read(process.stdout.fileno(),4096): break
        os.set_blocking(process.stdout.fileno(),True)
        ready()
        while not stop.is_set():
            if not select.select([process.stdout],[],[],2)[0]:
                raise RuntimeError('Microphone stalled')
            frame = process.stdout.read(FRAME_BYTES)
            if len(frame) != FRAME_BYTES:
                raise RuntimeError('Microphone disconnected')
            chunks.append(frame)
            reason = endpoint.feed(detector.is_speech(frame,16000))
            if reason: break
        if cancel.is_set(): return 'cancelled'
        if reason == 'no_speech': return 'no_speech'
        if reason == 'too_long': return 'too_long'
        if endpoint.last_voice is None: return 'no_speech'
        # Silence triggers completion but need not all be sent to Whisper.
        if reason == 'complete': chunks = chunks[:-50]  # Retain a 0.5-second tail.
        import wave
        with wave.open(str(path),'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000)
            out.writeframes(b''.join(chunks))
        return 'complete'
    finally:
        process.terminate()
        try: process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill();process.wait()
        process.stdout.close()

def watch_controls(short, long, volume, status,observed=None):
    """Read only the P10S evdev node; reconnect automatically after unplugging."""
    fmt = 'llHHi'
    size = struct.calcsize(fmt)
    while True:
        try:
            paths = glob.glob('/dev/input/by-id/usb-MV-SILICON_P10S_*-event-if03')
            if len(paths) != 1: raise OSError('P10S controls not connected')
            press = Press()
            with open(paths[0],'rb',buffering=0) as source:
                status('connected')
                while True:
                    data = source.read(size)
                    if len(data) != size: raise OSError('Controls disconnected')
                    sec,usec,kind,code,value = struct.unpack(fmt,data)
                    if kind != 1: continue
                    if code in (114,115) and value in (1,2):
                        volume(1 if code == 115 else -1)
                    elif code == 164:
                        if observed and value==1:observed(max(0,time.time()-sec-usec/1_000_000))
                        action = press.feed(value,sec + usec / 1_000_000)
                        if action == 'short': short()
                        elif action == 'long': long()
        except Exception as error:
            status(str(error))
            time.sleep(2)
