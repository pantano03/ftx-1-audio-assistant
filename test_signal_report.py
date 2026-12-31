"""Signal reports only read the radio, and never report a transmit reading."""
import unittest
from unittest.mock import patch

import app
import cat_radio as cat
from test_cat_reads import Port

PROFILE = dict(driver='ftx1', identification='ID0840;')


class SignalReportTests(unittest.TestCase):
    def report(self, samples, clock):
        with patch.dict(app.STATE, radio_port='test', pending=None), \
             patch.object(app, 'signal_sample', side_effect=samples) as sample, \
             patch.object(app.time, 'monotonic', side_effect=clock), \
             patch.object(app.time, 'sleep'), patch.object(app, 'speak') as speak:
            app.command('Signal report.')
            self.assertIsNone(app.STATE['pending'])
            self.assertEqual(sample.call_count, len(samples))
        speak.assert_called_once()
        return speak.call_args.args[0]

    def test_phrases(self):
        for phrase in ('Signal report.', 'signal report', 'Read the signal report', "What's the signal report?",
                       'Give me a signal report.'):
            with self.subTest(phrase=phrase):
                self.assertEqual(app.parse(phrase), ('signal report', None))

    def test_peak_over_the_window_is_reported(self):
        self.assertEqual(self.report([27, 95, 40], [0, .5, 1, 2]), 'Received five seven.')

    def test_transmitting_gives_no_report(self):
        self.assertEqual(self.report([95, None], [0, .5]),
                         'Release the key, then ask for the signal report again.')

    def test_scale(self):
        for raw, expected in ((0, 'No signal on the meter.'), (12, 'Received five one.'),
                              (65, 'Received five five.'), (112, 'Received five eight.'),
                              (130, 'Received five nine.'), (255, 'Received five nine.')):
            with self.subTest(raw=raw):
                self.assertEqual(app.signal_description(raw), expected)

    def sample(self, frames, profile=PROFILE):
        port = Port()
        port.frames = list(frames)
        with patch.object(cat, 'ACTIVE_PROFILE', profile), \
             patch.object(cat, 'selected_ports', return_value=['test']), \
             patch.object(cat, 'native_connection', return_value=port):
            try:
                return cat.signal_sample('test'), port.writes
            except ValueError as error:
                return error, port.writes

    def test_sample_sends_only_reads_and_discards_transmit_readings(self):
        queries = [b'ID;', b'SM0;', b'TX;']
        self.assertEqual(self.sample([b'ID0840;', b'SM0130;', b'TX0;']), (130, queries))
        for tx in (b'TX1;', b'TX2;'):
            self.assertEqual(self.sample([b'ID0840;', b'SM0130;', tx]), (None, queries))

    def test_invalid_reading_and_other_radios_are_refused(self):
        self.assertIsInstance(self.sample([b'ID0840;', b'SM0999;'])[0], ValueError)
        error, writes = self.sample([], dict(driver='hamlib'))
        self.assertIsInstance(error, ValueError)
        self.assertEqual(writes, [])


if __name__ == '__main__':
    unittest.main()
