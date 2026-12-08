"""Offline speech/noise classification; microphone audio itself stays untouched."""
from functools import lru_cache
import hashlib
import logging
from pathlib import Path

MODEL = Path(__file__).resolve().parent / 'models/silero-vad-v6.3.onnx'
SHA256 = 'f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31'


def load_model(path=MODEL):
    import numpy as np
    import onnxruntime as ort
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != SHA256:
        raise ValueError('Speech detector checksum mismatch')
    options = ort.SessionOptions()
    options.inter_op_num_threads = options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(path), providers=['CPUExecutionProvider'], sess_options=options)
    # Warm before enabling the wheel, rather than on the first button press.
    session.run(None, {'input': np.zeros((1, 576), dtype=np.float32),
                      'state': np.zeros((2, 1, 128), dtype=np.float32),
                      'sr': np.array(16000, dtype=np.int64)})
    return session


@lru_cache(maxsize=1)
def configuration():
    try:
        return load_model(), None
    except Exception as error:
        logging.getLogger('ftx.vad').warning('Neural speech detector unavailable; using WebRTC: %s', error)
        return None, str(error)


class SileroDetector:
    backend = 'silero-vad-v6.3'

    def __init__(self, session):
        import numpy as np
        self.np = np
        self.session = session
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros((1, 64), dtype=np.float32)
        self.pending = bytearray()
        self.active = False
        self.probability = 0.

    def is_speech(self, pcm, sample_rate=16000):
        if sample_rate != 16000 or len(pcm) % 2:
            raise ValueError('Expected 16 kHz mono signed 16-bit PCM')
        self.pending.extend(pcm)
        # Silero uses 512 samples (32 ms), while capture and endpoint timing
        # remain in 20 ms frames. Buffer leftovers without dropping samples.
        while len(self.pending) >= 1024:
            samples = self.np.frombuffer(bytes(self.pending[:1024]), dtype='<i2').astype(self.np.float32) / 32768.
            del self.pending[:1024]
            samples = samples.reshape(1, -1)
            inputs = self.np.concatenate((self.context, samples), axis=1)
            output, self.state = self.session.run(None, {
                'input': inputs, 'state': self.state,
                'sr': self.np.array(16000, dtype=self.np.int64)})
            self.context = samples[:, -64:].copy()
            self.probability = float(output[0][0])
            # Upstream's recommended start/exit hysteresis preserves quieter
            # word endings instead of raising the threshold to reject wind.
            self.active = self.probability >= (.35 if self.active else .5)
        return self.active


def create_detector():
    session, error = configuration()
    if session is not None:
        return SileroDetector(session)
    import webrtcvad
    class Fallback:
        backend = 'webrtc-vad-fallback'
        detector = webrtcvad.Vad(2)
        def is_speech(self, pcm, sample_rate=16000):
            return self.detector.is_speech(pcm, sample_rate)
    return Fallback()


def warm_detector():
    return create_detector().backend
