"""Radio setup recovery, update announcements and non-FTX-1 readback."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import test_settings  # noqa: F401 - installs the hardware-free harness
import app
import assistant_updates
import cat_radio as cat
from hamlib_adapter import Hamlib
from radio_connection import Connections


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.usb = {'g': dict(port='g', auto_probe=False)}
        self.events = []; self.answer = None
        self.selected = []
        self.validate = Mock(side_effect=ValueError('no answer'))
        self.manager = Connections(Path(folder.name)/'p.json', self.selected.append, self.validate,
                                   lambda *event: self.events.append(event), devices=lambda: self.usb,
                                   identify=lambda *_: self.answer)
        self.manager.tick(0)

    def specify(self, model):
        with patch('hamlib_adapter.find_model', return_value=dict(model_id=3073, maker='Icom', model='IC-7300')):
            self.assertEqual(self.manager.specify_model(model), 'Checking the radio.')

    def test_unplugging_an_unidentified_device_ends_setup_once(self):
        self.usb = {}
        self.manager.tick(1); self.manager.tick(2)
        self.assertEqual([event[0] for event in self.events], ['unknown', 'removed'])
        with patch.dict(app.STATE, radio_setup_required=True, pending=dict(action='radio_profile')), \
             patch.object(app, 'CONNECTION_NOTICES', []):
            app.connection_changed('removed', None, 'x')
            self.assertFalse(app.STATE['radio_setup_required'])
            self.assertIsNone(app.STATE['pending'])

    def test_named_radio_that_never_answers_is_reported_once(self):
        self.specify('Icom 7300')
        for now in range(1, 100): self.manager.tick(now)
        self.assertEqual([event[0] for event in self.events], ['unknown', 'unknown'])
        self.assertIn('did not answer', self.events[-1][2])

    def test_choosing_ftx1_replaces_an_earlier_wrong_model(self):
        self.specify('Icom 7300'); self.manager.tick(1)
        self.selected.clear()
        self.manager.specify_model('Yaesu FTX one')
        self.answer = 'ID0840;'; self.validate.side_effect = None; self.validate.return_value = {}
        self.manager.tick(20)
        self.assertEqual(self.events[-1][0], 'connected')
        self.assertEqual(self.selected[-1]['driver'], 'ftx1')

    def test_first_scan_signals_even_when_it_fails(self):
        self.manager.tick = Mock(side_effect=ValueError('broken'))
        scanned = threading.Event()
        with patch('radio_connection.time.sleep', side_effect=SystemExit), self.assertRaises(SystemExit):
            self.manager.run(scanned)
        self.assertTrue(scanned.is_set())


class UpdateNoticeTests(unittest.TestCase):
    def test_second_failure_of_the_same_release_is_announced(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(assistant_updates, 'STATE', Path(folder)), \
             patch.object(assistant_updates.subprocess, 'run'):
            result = Path(folder)/'result.json'
            result.write_text(json.dumps(dict(outcome='failed', id='a'*64)))
            self.assertIn('could not be installed', assistant_updates.notice())
            self.assertIsNone(assistant_updates.notice())
            assistant_updates.install('b'*64)  # Another release leaves it announced.
            self.assertIsNone(assistant_updates.notice())
            assistant_updates.install('a'*64)
            self.assertIn('could not be installed', assistant_updates.notice())


class AudioRecoveryTests(unittest.TestCase):
    def acquire(self, connected):
        handler = app.Handler.__new__(app.Handler)
        handler.path = '/maintenance/update-acquire'; handler.client_address = ('127.0.0.1', 1)
        handler.send_error = Mock(); handler.send_response = Mock(); handler.end_headers = Mock()
        with patch.object(app, 'BUSY', False), patch.object(app, 'MAINTENANCE', False), \
             patch.dict(app.STATE, pending=None, radio_connected=connected), \
             patch.object(app, 'TUNING', active=False), \
             patch.object(app.RADIO_AUDIO, 'recover', side_effect=ValueError('unavailable')):
            handler.do_POST()
            return handler, app.MAINTENANCE

    def test_absent_radio_does_not_block_updates_but_a_connected_one_does(self):
        handler, held = self.acquire(False)
        handler.send_response.assert_called_once_with(204); self.assertTrue(held)
        handler, held = self.acquire(True)
        self.assertEqual(handler.send_error.call_args.args[0], 409); self.assertFalse(held)


class SimulatedRig(Hamlib):
    """100 watt radio that stores power in 255 steps."""
    def __init__(self):
        super().__init__()
        self.profile = dict(port='x'); self.mode = 'FM'; self.level = .2; self.stuck = False
    def call(self, operation, *arguments):
        if operation == 'get_mode': return {'Mode': self.mode}
        if self.stuck: return {}
        if operation == 'set_mode': self.mode = arguments[0]
        if operation == 'set_level': self.level = round(float(arguments[1])*255)/255
        return {}
    def number(self, operation, *arguments):
        if operation == 'get_freq': return 145000000
        if operation == 'get_level': return self.level
        return float(arguments[0])*(100000 if operation == 'power2mW' else 1/100000)


class HamlibReadbackTests(unittest.TestCase):
    def change(self, rig, change): return rig.snapshot(cat.MODES, change, rig.snapshot(cat.MODES))

    def test_both_c4fm_modes_verify_without_claiming_which(self):
        for code in ('H', 'I'):
            with self.subTest(code=code):
                self.assertEqual(self.change(SimulatedRig(), ('mode', code))['mode'], 'C four F M')

    def test_power_allows_step_rounding_but_not_a_failed_write(self):
        for watts in range(1, 101):
            with self.subTest(watts=watts): self.change(SimulatedRig(), ('power', watts))
        for change in (('power', 50), ('power', 21), ('mode', '2')):
            rig = SimulatedRig(); rig.stuck = True
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'did not match'):
                self.change(rig, change)

    def test_power_is_spoken_without_long_decimals(self):
        for power, spoken in ((127/255*100, '49.8'), (10.0, '10'), (100, '100'), (6, '6')):
            self.assertEqual(app.reading_description('power', dict(power=power, power_unit='radio')),
                             f'Configured radio power. {spoken} watts.')


if __name__ == '__main__': unittest.main()
