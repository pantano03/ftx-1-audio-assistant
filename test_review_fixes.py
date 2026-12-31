"""Failed confirmations are heard, tuning stays in band, maintenance cannot wedge."""
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import test_settings  # Hardware-free harness; must precede the application.
import app
import cat_radio as cat
from command_help import UnrecognizedCommand
from field_tuning import tuning_frequency

BASE = test_settings.BASE


class ConfirmFailureTests(unittest.TestCase):
    def confirm(self, error, listening):
        app.STATE['pending'] = dict(action='frequency', value=14250000, baseline=BASE,
                                    prompt='x', expires=time.monotonic()+90)
        with patch.object(app, 'BUSY', listening), patch.object(app, 'REC', listening or None), \
             patch.object(app, 'capture', return_value='no_speech'), \
             patch.object(app, 'snapshot', side_effect=error), patch.object(app, 'speak') as speak:
            if listening:
                app.CANCEL_CAPTURE.clear(); app.CONFIRM_CAPTURE.set()
                app.record_command(confirmation=True)
                app.CONFIRM_CAPTURE.clear()
            else:
                with patch.object(app.threading, 'Thread', InlineThread):
                    app.wheel_click()
            self.assertFalse(app.BUSY)
        self.assertIsNone(app.STATE['pending'])
        return [call.args[0] for call in speak.call_args_list]

    def test_failure_is_spoken_on_both_click_paths(self):
        for listening in (True, False):
            with self.subTest(listening=listening):
                self.assertEqual(self.confirm(ValueError('Verification failed.'), listening),
                                 ['Verification failed.'])
                spoken = self.confirm(OSError('errno 5'), listening)
                self.assertEqual(len(spoken), 1)
                self.assertIn('read the current setting', spoken[0])


class InlineThread:
    def __init__(self, target, daemon=None): self.target = target
    def start(self): self.target()


class SpokenNumberTests(unittest.TestCase):
    def test_common_number_forms(self):
        for text, expected in [
                ('set power to one hundred watts', ('set power', 100)),
                ('set power to a hundred watts', ('set power', 100)),
                ('set power to 5W', ('set power', 5)),
                ('set the power to 5 watts', ('set power', 5)),
                ('change power to twenty-five watts', ('set power', 25)),
                ('set frequency to 14 point 2 5 0', ('set frequency', 14250000)),
                ('set frequency to 14.250MHz', ('set frequency', 14250000)),
                ('7175kHz', ('set frequency', 7175000)),
                ('set frequency to twenty-one point two', ('set frequency', 21200000)),
                ('set frequency to one forty six point five two', ('set frequency', 146520000)),
                ('one hundred forty six point five two', ('set frequency', 146520000)),
                ('set frequency to four hundred and forty six', ('set frequency', 446000000)),
                ('set frequency to one oh six', ('set frequency', 106000000)),
                ('set the frequency to 14.250', ('set frequency', 14250000)),
                ('change frequency to 14.250', ('set frequency', 14250000))]:
            with self.subTest(text=text): self.assertEqual(app.parse(text), expected)

    def test_ambiguous_numbers_are_still_refused(self):
        for text in ['set frequency to fourteen forty', 'set frequency to 7 point 1 70 5',
                     'set frequency to seven point two fifty', 'set frequency to one hundred and',
                     'set power to one hundred and transmit', 'set power to twenty fifteen',
                     'set power to zero hundred', 'do not change power to 5 watts',
                     'set frequency to seven hundred hundred', 'set power to 5.5 watts']:
            with self.subTest(text=text), self.assertRaises(ValueError): app.parse(text)

    def test_power_error_does_not_ask_for_a_frequency(self):
        with self.assertRaisesRegex(ValueError, 'power') as caught: app.parse('set power to banana')
        self.assertNotIsInstance(caught.exception, UnrecognizedCommand)


class BandEdgeTests(unittest.TestCase):
    def test_shift_reverses_at_an_edge_and_refuses_when_neither_fits(self):
        for original, offset, expected in [
                (14250000, -5000, 14245000), (7200000, 5000, 7205000),
                (14002000, -5000, 14007000), (7298000, 5000, 7293000),
                (14005000, -5000, 14010000)]:  # Exactly on the edge is too close.
            with self.subTest(original=original):
                self.assertEqual(tuning_frequency(original, offset), expected)
        for original in (5355500, 5346500, 13900000, 100000000):
            if original == 5355500:
                self.assertEqual(tuning_frequency(original, -5000), 5360500)
                continue
            with self.subTest(original=original), self.assertRaisesRegex(ValueError, 'Nothing was changed'):
                tuning_frequency(original, -5000)

    def test_proposal_near_edge_announces_in_band_target(self):
        import tempfile
        from pathlib import Path
        reading = dict(BASE, frequency=14002000, mode=cat.MODES['3'], power=6)
        with tempfile.TemporaryDirectory() as folder:
            session = app.FieldTuning(Path(folder)/'t.json', lambda: reading, cat.setting_frame,
                                      lambda: dict(port=BASE['radio_port'], minimum_power=5), cat.MODES)
            self.assertEqual(session.plan_start()['target']['frequency'], 14007000)


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        for name, value in [('BUSY', False), ('MAINTENANCE', False), ('MAINTENANCE_UNTIL', 0),
                            ('MAINTENANCE_SPEAKING', False), ('REC', None)]:
            patcher = patch.object(app, name, value); patcher.start(); self.addCleanup(patcher.stop)
        for patcher in (patch.object(app.RADIO_AUDIO, 'recover'),
                        patch.dict(app.STATE, pending=None)):
            patcher.start(); self.addCleanup(patcher.stop)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown)

    def post(self, action):
        url = f'http://127.0.0.1:{self.server.server_port}/maintenance/{action}'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=b''), timeout=5) as reply:
                return reply.status
        except urllib.error.HTTPError as error:
            error.close()
            return error.code

    def test_abandoned_hold_expires(self):
        self.assertEqual(self.post('update-acquire'), 204)
        self.assertTrue(app.BUSY)
        app.expire_maintenance(app.MAINTENANCE_UNTIL-1)
        self.assertTrue(app.BUSY)
        app.expire_maintenance(app.MAINTENANCE_UNTIL)
        self.assertFalse(app.BUSY or app.MAINTENANCE)

    def test_weekly_hold_outlasts_its_45_minute_job(self):
        app.STATE['last_activity'] = 0
        self.assertEqual(self.post('acquire'), 204)
        self.assertGreater(app.MAINTENANCE_UNTIL-time.monotonic(), 45*60)

    def test_click_during_maintenance_is_answered_and_hold_is_kept(self):
        self.post('update-acquire')
        with patch.object(app, 'speak') as speak, patch.object(app.threading, 'Thread', InlineThread):
            app.wheel_click()
        speak.assert_called_once()
        self.assertIn('Maintenance', speak.call_args.args[0])
        self.assertTrue(app.BUSY and app.MAINTENANCE)

    def test_release_during_the_reply_does_not_overlap_audio(self):
        self.post('update-acquire')
        def release(_):
            self.assertEqual(self.post('release'), 204)
            self.assertTrue(app.BUSY)
        with patch.object(app, 'speak', side_effect=release), patch.object(app.threading, 'Thread', wraps=threading.Thread):
            app.MAINTENANCE_SPEAKING = True
            app.announce_maintenance()
        self.assertFalse(app.BUSY)

    def test_stale_release_does_not_interrupt_a_command(self):
        app.BUSY = True  # An ordinary command, not maintenance.
        self.assertEqual(self.post('release'), 204)
        self.assertTrue(app.BUSY)


if __name__ == '__main__':
    unittest.main()
