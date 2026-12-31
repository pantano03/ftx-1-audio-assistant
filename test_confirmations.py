"""Confirmations can be turned off for radio changes, and only for those."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import test_settings  # Hardware-free harness; must precede the application.
import app
import cat_radio as cat
from command_help import UnrecognizedCommand
import test_help

BASE = test_settings.BASE
PLAN = dict(target=dict(BASE, mode='CW upper', power=1), record=dict(original=dict(BASE)))


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        state = patch.dict(app.STATE, pending=None, confirmations=True,
                           radio_setup_required=False, connection_epoch=1)
        state.start()
        self.addCleanup(state.stop)
        self.tuning = Mock(active=False)
        self.tuning.plan_start.return_value = self.tuning.plan_finish.return_value = PLAN
        self.tuning.start.return_value = self.tuning.finish.return_value = dict(BASE)
        for name, value in (('ROOT', self.root), ('TUNING', self.tuning)):
            patcher = patch.object(app, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.speak = self.patch(app, 'speak')
        self.radio = self.patch(app, 'snapshot', return_value=BASE)

    def patch(self, *args, **kwargs):
        patcher = patch.object(*args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def spoken(self):
        return [call.args[0] for call in self.speak.call_args_list]

    def test_phrases(self):
        for text, expected in [('Disable confirmations.', False), ('disable confirmation', False),
                               ('Turn off confirmations', False), ('turn confirmations off', False),
                               ('Enable confirmations!', True), ('turn on the confirmations', True),
                               ('turn confirmations on', True)]:
            with self.subTest(text=text):
                self.assertEqual(app.parse(text), ('confirmations', expected))
        for text in ('do not disable confirmations', 'disable', 'disable confirmations and set power to five'):
            with self.subTest(text=text), self.assertRaises(UnrecognizedCommand):
                app.parse(text)

    def test_disabled_applies_each_setting_at_once_against_the_checked_baseline(self):
        app.command('disable confirmations')
        for text, change in [('set frequency to 14.250', ('frequency', 14250000)),
                             ('fourteen point two five zero', ('frequency', 14250000)),
                             ('set mode to USB', ('mode', '2')), ('set power to five watts', ('power', 5))]:
            with self.subTest(text=text):
                self.radio.reset_mock(); self.speak.reset_mock()
                app.command(text)
                self.assertEqual([call.args for call in self.radio.call_args_list], [(), (change, BASE)])
                self.assertEqual(len(self.spoken()), 1)
                self.assertTrue(self.spoken()[0].startswith('Verified.'))
                self.assertIsNone(app.STATE['pending'])

    def test_enabled_again_proposes_without_writing(self):
        app.command('disable confirmations')
        app.command('enable confirmations')
        for text in ('set power to five watts', 'start field tuning', 'finish tuning'):
            with self.subTest(text=text):
                self.radio.reset_mock()
                app.command(text)
                self.assertIsNotNone(app.STATE['pending'])
                self.assertIn('Is that correct?', self.spoken()[-1])
                self.assertNotIn(True, [bool(call.args) for call in self.radio.call_args_list])
        self.tuning.start.assert_not_called()
        self.tuning.finish.assert_not_called()

    def test_disabled_applies_tuning_at_once(self):
        app.command('disable confirmations')
        app.command('start field tuning')
        self.tuning.start.assert_called_once_with(PLAN)
        app.command('finish tuning')
        self.tuning.finish.assert_called_once_with(PLAN)
        self.assertIsNone(app.STATE['pending'])

    def test_disabled_still_rejects_out_of_range_before_writing(self):
        app.command('disable confirmations')
        with self.assertRaises(ValueError):
            app.command('set power to 100 watts')
        self.radio.assert_called_once_with()

    def test_shutdown_and_update_always_wait_for_a_click(self):
        app.command('disable confirmations')
        with patch.object(app.system_power, 'available', return_value=True), \
             patch.object(app, 'shutdown_system') as shutdown:
            app.command('shutdown')
            self.assertEqual(app.STATE['pending']['action'], 'shutdown')
            shutdown.assert_not_called()
        with patch.object(app.UPDATES, 'check', return_value=dict(status='available', id='x', version='9.9.9')), \
             patch.object(app.UPDATES, 'install') as install:
            app.command('update assistant')
            self.assertEqual(app.STATE['pending']['action'], 'assistant_update')
            install.assert_not_called()

    def test_choice_survives_restart_and_only_a_saved_off_disables(self):
        app.command('disable confirmations')
        app.STATE['confirmations'] = True
        app.restore_confirmations()
        self.assertFalse(app.STATE['confirmations'])
        app.command('enable confirmations')
        app.restore_confirmations()
        self.assertTrue(app.STATE['confirmations'])
        for damaged in (b'', b'\xff\xfe', b'maybe'):
            (self.root/'.confirmations').write_bytes(damaged)
            app.STATE['confirmations'] = False
            app.restore_confirmations()
            self.assertTrue(app.STATE['confirmations'])
        (self.root/'.confirmations').unlink()
        app.restore_confirmations()
        self.assertTrue(app.STATE['confirmations'])

    def test_failed_save_leaves_confirmations_on(self):
        with patch.object(app, 'save_preference', side_effect=OSError('disk full')), self.assertRaises(OSError):
            app.command('disable confirmations')
        self.assertTrue(app.STATE['confirmations'])

    def test_recognized_speech_applies_without_reopening_the_microphone(self):
        app.STATE['confirmations'] = False
        listening = test_help.HelpTests.recognize(self, 'Set power to five watts.')
        self.radio.assert_called_with(('power', 5), BASE)
        listening.assert_not_called()

    def test_failure_without_confirmation_is_spoken(self):
        app.STATE['confirmations'] = False
        self.radio.side_effect = [BASE, ValueError('Verification failed.')]
        test_help.HelpTests.recognize(self, 'Set power to five watts.')
        self.assertEqual(self.spoken(), ['Verification failed.'])

    def test_phrase_is_not_taken_as_a_radio_model(self):
        app.STATE['radio_setup_required'] = True
        test_help.HelpTests.recognize(self, 'Disable confirmations.')
        self.assertIsNone(app.STATE['pending'])
        self.assertFalse(app.STATE['confirmations'])

    def test_phrase_during_a_proposal_cancels_it_and_changes_nothing(self):
        app.command('set power to five watts')
        self.radio.reset_mock()
        test_help.HelpTests.recognize(self, 'Disable confirmations.', confirmation=True)
        self.assertIsNone(app.STATE['pending'])
        self.assertTrue(app.STATE['confirmations'])
        self.assertEqual(self.spoken()[-1], 'Cancelled.')
        self.radio.assert_not_called()


if __name__ == '__main__':
    unittest.main()
