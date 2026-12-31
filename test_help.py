"""Complete spoken help must remain read-only, including confirmation windows."""
import array
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
import wave
from unittest.mock import Mock, patch

import app
from command_help import COMMANDS, MODE_CHOICES, spoken_help
from mode_commands import ALIASES
REAL_SPEAK = app.speak


class HelpTests(unittest.TestCase):
    def setUp(self):
        self.state = patch.dict(app.STATE, pending=None, radio_connected=False,
                                radio_setup_required=False, connection_epoch=1)
        self.state.start()
        patch.object(app, 'HELP_ACTIVE', False).start()
        patch.object(app, 'HELP_PLAYER', None).start()
        patch.object(app, 'HELP_CANCEL', threading.Event()).start()
        self.speak = patch.object(app, 'speak').start()
        self.radio = patch.object(app, 'snapshot', side_effect=AssertionError('Help must not access CAT')).start()
        self.setting = patch.object(app, 'setting_frame', side_effect=AssertionError('Help must not prepare writes')).start()
        self.profile = patch.object(app.CONNECTIONS, 'specify_model').start()
        self.updates = patch.object(app.UPDATES, 'check').start()
        self.shutdown = patch.object(app, 'shutdown_system').start()
        self.addCleanup(patch.stopall)

    def test_catalogue_examples_match_every_supported_command_type(self):
        expected = {'help', 'status', 'read frequency', 'read mode', 'read power',
                    'set frequency', 'set mode', 'set power', 'start field tuning',
                    'finish tuning', 'read swr', 'signal report', 'zero in', 'assistant_update', 'shutdown', 'confirmations',
                    'repeat', 'cancel'}
        self.assertEqual({action for action, _, _ in COMMANDS}, expected)
        for action, example, _ in COMMANDS:
            with self.subTest(example=example):
                self.assertEqual(app.parse(example)[0], action)
        for phrase in ('Help!', 'help me', 'List commands.', 'what can I say?', 'available commands'):
            self.assertEqual(app.parse(phrase), ('help', None))
        self.assertEqual(app.parse('update'), ('assistant_update', None))

    def test_help_mode_list_matches_all_selectable_modes(self):
        self.assertEqual({code for _, code in MODE_CHOICES}, set(ALIASES.values()))
        for name, code in MODE_CHOICES:
            with self.subTest(mode=name):
                self.assertEqual(app.parse('set mode to ' + name), ('set mode', code))

    def assert_no_actions(self):
        for action in (self.radio, self.setting, self.profile, self.updates, self.shutdown):
            action.assert_not_called()

    def test_help_clears_proposal_and_speaks_complete_guide_without_actions(self):
        app.STATE['pending'] = {'action': 'power', 'value': 6}
        app.command('help')
        self.assertIsNone(app.STATE['pending'])
        self.assertEqual([call.args[0] for call in self.speak.call_args_list], [' '.join(spoken_help())])
        self.assert_no_actions()

    def test_unrecognized_speech_and_modes_get_full_help_without_actions(self):
        for text in ('turn on the lights', 'set twenty meters', 'set mode to venus'):
            with self.subTest(text=text):
                self.speak.reset_mock()
                app.STATE['pending'] = {'action': 'power', 'value': 6}
                app.command(text)
                self.assertIsNone(app.STATE['pending'])
                self.assertEqual([call.args[0] for call in self.speak.call_args_list],
                                 [' '.join(spoken_help(unrecognized=True))])
                self.assert_no_actions()

    def test_bad_frequency_keeps_specific_validation_error(self):
        with self.assertRaisesRegex(ValueError, 'individual digits'):
            app.command('set frequency to fourteen point banana')
        self.speak.assert_not_called()
        self.assert_no_actions()

    def recognize(self, text, confirmation=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'command.wav'
            with wave.open(str(path), 'wb') as out:
                out.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                out.writeframes(array.array('h', [2000]*16000).tobytes())
            with (patch.object(app, 'WAV', path),
                  patch.object(app, 'transcribe', return_value=(text, 'rknn-encoder', None)),
                  patch.object(app, 'start_listening') as listening):
                app.recognize(confirmation=confirmation, epoch=1)
                return listening

    def test_help_works_during_radio_identification_or_connection_change(self):
        app.STATE.update(radio_setup_required=True, connection_epoch=9)
        self.recognize('Help.')
        self.assertIsNone(app.STATE['pending'])
        self.assertEqual([call.args[0] for call in self.speak.call_args_list], [' '.join(spoken_help())])
        self.assert_no_actions()

    def test_help_or_unknown_in_confirmation_never_confirms(self):
        for text in ('Help.', 'turn on the lights'):
            with self.subTest(text=text):
                self.speak.reset_mock()
                app.STATE['pending'] = {'action': 'power', 'value': 6}
                listening = self.recognize(text, confirmation=True)
                self.assertIsNone(app.STATE['pending'])
                self.assertEqual(len(self.speak.call_args_list), 1)
                listening.assert_not_called()
                self.assert_no_actions()

    def test_repeat_in_confirmation_keeps_click_confirmation_and_no_writes(self):
        import time
        pending = dict(action='power', value=6, prompt='Set power to six watts?',
                       expires=time.monotonic()+90)
        app.STATE['pending'] = pending
        listening = self.recognize('Repeat.', confirmation=True)
        self.assertIs(app.STATE['pending'], pending)
        self.speak.assert_called_once_with(pending['prompt'])
        listening.assert_called_once_with(confirmation=True)
        self.assert_no_actions()

    def test_wheel_cancels_requested_and_fallback_help_with_exact_acknowledgement(self):
        for phrase in ('help', 'turn on the lights'):
            with self.subTest(phrase=phrase):
                self.speak.reset_mock()
                def speaking(text, help_audio=False):
                    if help_audio:
                        app.wheel_click()
                self.speak.side_effect = speaking
                with patch.object(app, 'start_listening') as listening:
                    app.command(phrase)
                self.assertEqual(len(self.speak.call_args_list), 2)
                self.speak.assert_called_with('Help cancelled.')
                listening.assert_not_called()
                self.assertFalse(app.HELP_ACTIVE)
                self.assertFalse(app.STATE['help_playing'])
                self.assertIsNone(app.STATE['pending'])
                self.assert_no_actions()

    def test_cancel_terminates_active_audio_and_never_caches_partial_help(self):
        alive = [True]
        player = Mock()
        player.poll.side_effect = lambda: None if alive[0] else -15
        player.terminate.side_effect = lambda: alive.__setitem__(0, False)
        player.wait.return_value = -15
        def blocked_write(data):
            # Simulate a wheel click while aplay is consuming this help chunk.
            app.wheel_click()
            raise BrokenPipeError()
        player.stdin.write.side_effect = blocked_write
        voice = SimpleNamespace(synthesize=lambda _: iter([
            SimpleNamespace(sample_rate=22050, sample_channels=1, audio_int16_bytes=b'\0'*200)]))
        app.HELP_ACTIVE = True
        with (patch.object(app, 'VOICE', voice),
              patch.object(app.subprocess, 'Popen', return_value=player),
              patch.dict(app.SPEECH_CACHE, {}, clear=True),
              patch.object(app, 'start_listening') as listening):
            REAL_SPEAK.__wrapped__('Partial help.', help_audio=True)
            self.assertNotIn('Partial help.', app.SPEECH_CACHE)
        player.terminate.assert_called_once()
        listening.assert_not_called()
        self.assertIsNone(app.HELP_PLAYER)


if __name__ == '__main__':
    unittest.main()
