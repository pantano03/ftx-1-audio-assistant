import unittest
from speech_recognition import encoder_context

class RecognitionTests(unittest.TestCase):
    def test_production_short_commands_prioritize_full_context(self):
        self.assertEqual(encoder_context(3*16000,16000),1500)
        self.assertEqual(encoder_context(8*16000,16000),1500)
    def test_long_recordings_keep_full_context(self):
        for duration in (8.01,15,30,60):
            self.assertEqual(encoder_context(round(duration*16000),16000),1500)
    def test_uses_recording_rate_and_rejects_invalid_dimensions(self):
        self.assertEqual(encoder_context(8*48000,48000),1500)
        with self.assertRaises(ValueError):encoder_context(1,0)

if __name__=='__main__':unittest.main()
