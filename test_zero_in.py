"""Zero in: whole kilohertz for voice, the radio's own function for CW."""
import unittest
from unittest.mock import Mock, patch

import test_settings  # Hardware-free harness; must precede the application.
import app
import cat_radio as cat
from command_help import UnrecognizedCommand
from test_cat_reads import Port

PROFILE = dict(driver='ftx1', identification='ID0840;')


def readings(hz, mode='upper sideband'):
    return dict(frequency=hz, mode=mode, power=5, power_unit='field head', radio_port='test')


class ZeroInTests(unittest.TestCase):
    def setUp(self):
        for patcher in (patch.dict(app.STATE, pending=None, confirmations=True),
                        patch.object(app, 'TUNING', Mock(active=False))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, *states, text='Zero in.'):
        """Returns what was spoken and the arguments of every radio settings call."""
        with patch.object(app, 'snapshot', side_effect=states) as radio, patch.object(app, 'speak') as speak:
            app.command(text)
        return [call.args[0] for call in speak.call_args_list], [call.args for call in radio.call_args_list]

    def test_phrases(self):
        for phrase in ('Zero in.', 'zero-in', '0 in', '0-in', 'Zeroing.', 'zero in on the frequency',
                       'Zero in on the signal', 'zero beat'):
            with self.subTest(phrase=phrase):
                self.assertEqual(app.parse(phrase), ('zero in', None))
        for phrase in ('do not zero in', 'zero in on twenty meters'):
            with self.subTest(phrase=phrase), self.assertRaises(UnrecognizedCommand):
                app.parse(phrase)

    def test_voice_proposes_nearest_whole_kilohertz(self):
        for hz, mode, target in ((14239300, 'upper sideband', 14239000), (14238700, 'upper sideband', 14239000),
                                 (7199501, 'lower sideband', 7200000), (3885499, 'A M', 3885000),
                                 (14999900, 'narrow A M', 15000000)):
            with self.subTest(hz=hz):
                spoken, calls = self.run_command(readings(hz, mode))
                self.assertEqual(calls, [()])  # Read only, until confirmed.
                self.assertEqual((app.STATE['pending']['action'], app.STATE['pending']['value']), ('frequency', target))
                self.assertIn('Is that correct?', spoken[0])

    def test_confirmations_disabled_applies_at_once(self):
        app.STATE['confirmations'] = False
        before = readings(14239300)
        spoken, calls = self.run_command(before, readings(14239000))
        self.assertEqual(calls, [(), (('frequency', 14239000), before)])
        self.assertEqual(spoken, ['Verified. frequency to 14 point 2 3 9 megahertz.'])

    def test_whole_kilohertz_is_left_alone(self):
        spoken, calls = self.run_command(readings(14239000))
        self.assertEqual((spoken, calls), (['Already on a whole kilohertz. 14 point 2 3 9 megahertz.'], [()]))
        self.assertIsNone(app.STATE['pending'])

    def test_ambiguous_or_unsuitable_changes_nothing(self):
        app.STATE['confirmations'] = False
        for state, message in ((readings(14239500), 'Halfway'), (readings(5346600), '60 meters'),
                               (readings(14074300, 'data upper sideband'), 'sideband, A M and C W'),
                               (readings(146520300, 'F M'), 'sideband, A M and C W'),
                               (readings(14239300, None), 'sideband, A M and C W')):
            with self.subTest(message=message, state=state), self.assertRaisesRegex(ValueError, message):
                self.run_command(state)  # A second radio call would exhaust the states.
        app.TUNING.active = True
        with self.assertRaisesRegex(ValueError, 'Finish tuning'):
            self.run_command()

    def test_cw_asks_first_then_uses_the_radio(self):
        before = readings(14030200, 'C W upper')
        with patch.object(app, 'zero_in_cw', return_value=readings(14030050, 'C W upper')) as zero:
            self.run_command(before)
            zero.assert_not_called()
            self.assertEqual(self.run_command(text='confirm')[0], ['Zeroed in. 14 point 0 3 0 0 5 megahertz.'])
            zero.assert_called_once_with(before)
        app.STATE['confirmations'] = False
        with patch.object(app, 'zero_in_cw', return_value=before):
            self.assertIn('did not move', self.run_command(before)[0][0])

    def zero(self, frames, states, profile=PROFILE):
        port = Port()
        port.frames = list(frames)
        clock = iter(i * .05 for i in range(1000))
        with patch.object(cat, 'ACTIVE_PROFILE', profile), patch.object(cat, 'snapshot', side_effect=states), \
             patch.object(cat, 'native_connection', return_value=port), \
             patch.object(cat.time, 'sleep'), patch.object(cat.time, 'monotonic', side_effect=lambda: next(clock)):
            try:
                return cat.zero_in_cw(readings(14030200, 'C W upper')), port.writes
            except ValueError as error:
                return str(error), port.writes

    def test_radio_sequence_waits_for_the_dial_to_settle(self):
        before, after = readings(14030200, 'C W upper'), readings(14030050, 'C W upper')
        result, writes = self.zero([b'TX0;', b'', b'FA014030200;', b'FA014030100;', b'FA014030050;', b'FA014030050;'],
                                   [before, after])
        self.assertEqual(result, after)
        self.assertEqual(writes, [b'TX;', b'ZI0;'] + [b'FA;'] * 4)

    def test_nothing_is_sent_while_transmitting_after_a_change_or_to_other_radios(self):
        before = readings(14030200, 'C W upper')
        result, writes = self.zero([b'TX2;'], [before])
        self.assertIn('Release the key', result)
        self.assertEqual(writes, [b'TX;'])
        self.assertEqual(self.zero([], [readings(14031000, 'C W upper')])[1], [])
        self.assertEqual(self.zero([], [], dict(driver='hamlib'))[1], [])

    def test_rejection_and_lost_readback_are_reported(self):
        before = readings(14030200, 'C W upper')
        self.assertIn('rejected', self.zero([b'TX0;', b'?;'], [before])[0])
        result, writes = self.zero([b'TX0;', b''], [before])
        self.assertIn('Please read the frequency', result)
        self.assertEqual(writes.count(b'ZI0;'), 1)


if __name__ == '__main__':
    unittest.main()
