import unittest
from audio_controls import Endpoint, Press

class ControlsTests(unittest.TestCase):
    def test_short_long_bounce_and_repeat(self):
        press=Press()
        self.assertIsNone(press.feed(0,0))
        press.feed(1,1)
        press.feed(2,1.05)
        self.assertEqual(press.feed(0,1.2),'short')
        press.feed(1,2)
        self.assertEqual(press.feed(0,3),'long')
        press.feed(1,4)
        self.assertEqual(press.feed(0,4.001),'short')
        press.feed(1,4.05)
        self.assertIsNone(press.feed(0,4.051))

    def test_waits_for_speech_then_one_point_five_seconds(self):
        end=Endpoint()
        for _ in range(150): self.assertIsNone(end.feed(False))
        for _ in range(15): self.assertIsNone(end.feed(True))
        for _ in range(74): self.assertIsNone(end.feed(False))
        self.assertEqual(end.feed(False),'complete')

    def test_pause_resets_on_resumed_speech(self):
        end=Endpoint()
        for _ in range(10):end.feed(True)
        for _ in range(65):self.assertIsNone(end.feed(False))
        for _ in range(3):end.feed(True)
        for _ in range(74):self.assertIsNone(end.feed(False))
        self.assertEqual(end.feed(False),'complete')

    def test_isolated_noise_after_speech_does_not_extend_recording(self):
        end=Endpoint()
        for _ in range(10):end.feed(True)
        for i in range(74):
            self.assertIsNone(end.feed(i in (12, 30, 48, 66)))
        self.assertEqual(end.feed(False),'complete')

    def test_speech_resuming_at_pause_deadline_is_not_cut_off(self):
        end=Endpoint()
        for _ in range(10):end.feed(True)
        for _ in range(74):end.feed(False)
        for _ in range(3):self.assertIsNone(end.feed(True))
        for _ in range(74):self.assertIsNone(end.feed(False))
        self.assertEqual(end.feed(False),'complete')

    def test_noise_at_deadline_only_delays_by_one_frame(self):
        end=Endpoint()
        for _ in range(10):end.feed(True)
        for _ in range(74):end.feed(False)
        self.assertIsNone(end.feed(True))
        self.assertEqual(end.feed(False),'complete')

    def test_no_speech_and_single_click_noise(self):
        end=Endpoint()
        end.feed(True)
        for _ in range(398):self.assertIsNone(end.feed(False))
        self.assertEqual(end.feed(False),'no_speech')

    def test_never_recognizes_a_truncated_long_command(self):
        end=Endpoint(maximum=1)
        for _ in range(49):self.assertIsNone(end.feed(True))
        self.assertEqual(end.feed(True),'too_long')

if __name__ == '__main__':unittest.main()
