"""Hardware-free tests: this file cannot open a real serial port or play audio."""
import sys
import types
import unittest
from unittest.mock import call, patch, MagicMock

sys.modules['piper'] = types.SimpleNamespace(PiperVoice=types.SimpleNamespace(load=lambda _: None))
sys.modules['serial'] = types.SimpleNamespace(Serial=None)
import app
import cat_radio as cat

BASE = dict(frequency=439450000, mode=cat.MODES['H'], power=1,
            power_unit='field head', radio_port='test-if00')

class FakeSerial:
    def __init__(self, selector=1, **kwargs):
        self.sent = []
        self.reply = b''
        self.hz = BASE['frequency']
        self.mode = 'H'
        self.power = 1
        self.selector = selector
        self.ignore = False
    def open(self):
        assert self.dtr is False and self.rts is False
    def close(self): pass
    def flush(self): pass
    def reset_input_buffer(self): self.reply = b''
    def write(self, data):
        command = data.decode()
        self.sent.append(command)
        answers = {'ID;':'ID0840;', 'FA;':f'FA{self.hz:09d};',
                   'MD0;':f'MD0{self.mode};', 'PC;':f'PC{self.selector}{self.power:03d};'}
        if command in answers:
            self.reply = answers[command].encode()
        elif not self.ignore:
            if command.startswith('FA'): self.hz = int(command[2:-1])
            elif command.startswith('MD0'): self.mode = command[3]
            elif command.startswith(f'PC{self.selector}'): self.power = int(command[3:-1])
            else: raise AssertionError('Disallowed command: ' + command)
    def read(self, _):
        data, self.reply = self.reply, b''
        return data
    def read_until(self, *args, **kwargs): return self.read(256)

class SettingsTests(unittest.TestCase):
    def setUp(self): app.STATE['pending'] = None

    def test_parser_precision_and_modes(self):
        for text, expected in [
            ('set frequency to seven point one seven five', ('set frequency',7175000)),
            ('Set frequency to 14.074001 MHz.', ('set frequency',14074001)),
            ('set mode to upper sideband', ('set mode','2')),
            ('set mode to data USB', ('set mode','C')),
            ('set power to five watts', ('set power',5)),
            ('set power to 10 watts', ('set power',10)),
            ('read power', ('read power',None)),
            ('Status.', ('status',None))]:
            self.assertEqual(app.parse(text), expected)

    def test_ambiguous_negated_and_compound_rejected(self):
        for text in ['do not set frequency to 7.175', 'set frequency to 7.175 and confirm',
                     'set power to five watts and transmit', 'set mode to USB and confirm',
                     'set frequency to seven point two fifty', 'set frequency to 14.0740001']:
            with self.subTest(text=text), self.assertRaises(ValueError): app.parse(text)

    def test_frames_and_limits(self):
        self.assertEqual(cat.setting_frame('frequency',14250000,BASE),'FA014250000;')
        self.assertEqual(cat.setting_frame('mode','C',BASE),'MD0C;')
        self.assertEqual(cat.setting_frame('power',5,BASE),'PC1005;')
        self.assertEqual(cat.setting_frame('power',100,dict(BASE,power_unit='amplifier')),'PC2100;')
        self.assertEqual(cat.setting_frame('power',5,dict(BASE,power_unit='radio')),'PC005;')
        for action,value in [('power',100),('power',0),('power',1),('TX',1),('frequency',470000001)]:
            with self.assertRaises(ValueError): cat.setting_frame(action,value,BASE)

    def test_status_announces_one_read_only_snapshot(self):
        readings = dict(BASE, frequency=14250000, mode=cat.MODES['2'], power=5)
        with patch.object(app, 'snapshot', return_value=readings) as radio, \
             patch.object(app, 'speak') as speak:
            app.command('status')
        radio.assert_called_once_with()
        speak.assert_called_once_with(
            'Frequency. 14 point 2 5 0 megahertz. Mode. upper sideband. Configured field head power. 5 watts.')
        self.assertIsNone(app.STATE['pending'])

    def test_status_reports_unsupported_readings(self):
        readings = dict(BASE, mode=None, power=None)
        with patch.object(app, 'snapshot', return_value=readings), patch.object(app, 'speak') as speak:
            app.command('status')
        speak.assert_called_once_with(
            'Frequency. 439 point 4 5 0 megahertz. Mode readback is not supported by this radio profile. '
            'Power readback in watts is not supported by this radio profile.')

    def test_swr_reports_latest_sample_after_unkeying_without_proposal(self):
        for phrase in ('Read SWR.', 'Read S.W.R.', 'check the S W R'):
            self.assertEqual(app.parse(phrase), ('read swr', None))
        with patch.dict(app.STATE, radio_port='test'), \
             patch.object(app, 'swr_sample', side_effect=[(False, None), (True, 39),
                                                          (True, 65), (False, None)]) as sample, \
             patch.object(app.time, 'sleep'), patch.object(app, 'speak') as speak:
            app.command('read SWR')
            self.assertEqual(sample.call_args_list, [call('test')] * 4)
            self.assertEqual(speak.call_args_list, [
                call('With an antenna or dummy load connected, key briefly, then release.'),
                call('Estimated S W R, 1.5 to one.'),
            ])
            self.assertIsNone(app.STATE['pending'])

    def test_swr_does_not_report_a_ratio_without_rf(self):
        with patch.dict(app.STATE, radio_port='test'), \
             patch.object(app, 'swr_sample', side_effect=[(False, None), (True, None), (False, None)]), \
             patch.object(app.time, 'sleep'), patch.object(app, 'speak') as speak:
            app.command('read SWR')
            speak.assert_called_with('No S W R reading.')
            self.assertIsNone(app.STATE['swr_raw'])

    def test_proposal_cancel_expiry_and_single_confirmation(self):
        with patch.object(app,'speak'), patch.object(app,'snapshot',return_value=BASE) as radio:
            app.command('set frequency to 14.250')
            radio.assert_called_once_with()  # Proposal performs reads only.
            app.command('cancel')
            app.command('confirm')
            self.assertEqual(radio.call_count,1)
            app.command('set mode to USB')
            app.STATE['pending']['expires'] = 0
            app.command('confirm')
            self.assertEqual(radio.call_count,2)
            app.command('set power to five watts')
            app.command('confirm')
            radio.assert_called_with(('power',5),BASE)
            count=radio.call_count
            app.command('confirm')
            self.assertEqual(radio.call_count,count)

    def test_wire_readback_and_changed_baseline(self):
        fake=FakeSerial()
        with patch.object(cat.glob,'glob',return_value=['test-if00']), patch.object(cat.serial,'Serial',return_value=fake):
            result=cat.snapshot(('frequency',14250000),BASE)
            self.assertEqual(result['frequency'],14250000)
            self.assertIn('FA014250000;',fake.sent)
            fake.sent.clear()
            with self.assertRaises(ValueError): cat.snapshot(('power',5),BASE)
            self.assertTrue(all(x in ('ID;','FA;','MD0;','PC;') for x in fake.sent))
            fake.ignore=True
            with self.assertRaisesRegex(ValueError,'did not match'):
                cat.snapshot(('power',5),result)

    def test_optima_power_confirmation_uses_pc2_and_verifies_readback(self):
        fake = FakeSerial(selector=2)
        fake.power = 5
        with patch.object(cat, 'selected_ports', return_value=['test-if00']), \
             patch.object(cat.serial, 'Serial', return_value=fake), patch.object(app, 'speak') as speak:
            app.command('set power to ten watts')
            self.assertEqual(fake.sent, ['ID;', 'FA;', 'MD0;', 'PC;'])
            self.assertEqual(app.STATE['pending']['baseline']['power_unit'], 'amplifier')
            fake.sent.clear()
            app.command('confirm')
            self.assertEqual(fake.sent, ['ID;', 'FA;', 'MD0;', 'PC;', 'PC2010;', 'FA;', 'MD0;', 'PC;'])
            app.command('read power')
            speak.assert_called_with('Configured amplifier power. 10 watts.')

    def test_power_selector_change_blocks_confirmation_or_verification(self):
        fake = FakeSerial(selector=2)
        fake.power = 5
        with patch.object(cat, 'selected_ports', return_value=['test-if00']), \
             patch.object(cat.serial, 'Serial', return_value=fake):
            baseline = cat.snapshot()
            fake.sent.clear()
            fake.selector = 1
            with self.assertRaisesRegex(ValueError, 'settings or connection changed'):
                cat.snapshot(('power', 10), baseline)
            self.assertEqual(fake.sent, ['ID;', 'FA;', 'MD0;', 'PC;'])

            fake.selector = 2
            write = fake.write

            def change_selector_after_write(data):
                write(data)
                if data == b'PC2010;':
                    fake.selector = 1

            with patch.object(fake, 'write', side_effect=change_selector_after_write):
                with self.assertRaisesRegex(ValueError, 'power configuration changed during readback'):
                    cat.snapshot(('power', 10), baseline)

    def test_ftx1_missing_power_selector_is_rejected(self):
        fake = FakeSerial(selector='')
        fake.power = 5
        with patch.object(cat, 'selected_ports', return_value=['test-if00']), \
             patch.object(cat.serial, 'Serial', return_value=fake):
            with self.assertRaisesRegex(ValueError, 'did not answer PC'):
                cat.snapshot()

    def test_speech_starts_before_second_chunk_and_reuses_audio(self):
        player = MagicMock()
        player.wait.return_value = 0
        player.poll.return_value = 0
        chunk = types.SimpleNamespace(sample_rate=22050, sample_channels=1, audio_int16_bytes=b'\0\0')
        def generate(_):
            yield chunk
            player.stdin.write.assert_called_once_with(b'\0\0')
            yield chunk
        voice = types.SimpleNamespace(synthesize=MagicMock(side_effect=generate))
        app.SPEECH_CACHE.clear()
        with patch.object(app,'VOICE',voice), patch.object(app.subprocess,'Popen',return_value=player):
            app.speak('Test reply.')
            app.speak('Test reply.')
        voice.synthesize.assert_called_once()
        self.assertEqual(player.stdin.write.call_count,4)

    def test_volume_prompts_wait_for_quiet_wheel_and_idle_microphone(self):
        with patch.object(app,'BUSY',False), patch.object(app,'VOLUME_NOTICE',(1,10)):
            self.assertIsNone(app.claim_volume_notice(10.1))
            app.BUSY=True
            self.assertIsNone(app.claim_volume_notice(11))
            app.BUSY=False
            app.VOLUME_NOTICE=(-1,10.8)  # Most recent wheel direction wins.
            self.assertEqual(app.claim_volume_notice(11.2),-1)
            self.assertTrue(app.BUSY)
            self.assertIsNone(app.VOLUME_NOTICE)

    def test_confirmation_silence_cancels_without_radio_write(self):
        with patch.object(app,'BUSY',True), patch.object(app,'REC',True), \
             patch.object(app,'capture',return_value='no_speech'), patch.object(app,'speak'), \
             patch.object(app,'snapshot') as radio:
            app.CONFIRM_CAPTURE.clear();app.CANCEL_CAPTURE.clear()
            app.STATE['pending']={'action':'power','value':5}
            app.record_command(confirmation=True)
            self.assertIsNone(app.STATE['pending'])
            self.assertFalse(app.BUSY)
            radio.assert_not_called()

    def test_confirmation_click_bypasses_recognition(self):
        with patch.object(app,'BUSY',True), patch.object(app,'REC',True), \
             patch.object(app,'capture',return_value='no_speech'), patch.object(app,'speak'), \
             patch.object(app,'command') as command, patch.object(app,'recognize') as recognize:
            app.CONFIRM_CAPTURE.set();app.CANCEL_CAPTURE.clear()
            app.record_command(confirmation=True)
            command.assert_called_once_with('confirm')
            recognize.assert_not_called()
            app.CONFIRM_CAPTURE.clear()

    def test_reconnect_restores_memorized_volume(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder, patch.object(app,'ROOT',Path(folder)), \
             patch.object(app.subprocess,'run') as run:
            (Path(folder)/'.speaker-volume').write_text('768')
            app.controls_status('connected')
            self.assertIn('768',run.call_args[0][0])
            self.assertEqual(app.STATE['volume_raw'],768)

    def test_manual_radio_selection_requires_confirmation(self):
        app.STATE['pending']=dict(action='radio_profile',model='Yaesu FTX one',expires=float('inf'))
        with patch.object(app,'speak'), patch.object(app.CONNECTIONS,'specify_model',return_value='Checking radio.') as choose, \
             patch.object(app,'snapshot') as radio:
            app.command('confirm')
            choose.assert_called_once_with('Yaesu FTX one')
            radio.assert_not_called()
            self.assertIsNone(app.STATE['pending'])

    def test_generic_ascii_radio_power_schema_and_verified_write(self):
        class Generic(FakeSerial):
            def write(self,data):
                cmd=data.decode()
                if cmd=='ID;':self.sent.append(cmd);self.reply=b'ID9999;'
                elif cmd=='PC;':self.sent.append(cmd);self.reply=f'PC{self.power:03d};'.encode()
                elif cmd.startswith('PC') and len(cmd)==6:
                    self.sent.append(cmd);self.power=int(cmd[2:-1])
                else:super().write(data)
        fake=Generic()
        profile=dict(driver='yaesu_ascii',identification='ID9999;',audio_channels=[])
        with patch.object(cat,'ACTIVE_PROFILE',profile), patch.object(cat,'ACTIVE_ENABLED',True), \
             patch.object(cat,'ACTIVE_PORT',None), patch.object(cat.glob,'glob',return_value=['test-if00']), \
             patch.object(cat.serial,'Serial',return_value=fake):
            baseline=cat.snapshot()
            self.assertEqual(baseline['power_unit'],'radio')
            self.assertEqual(cat.snapshot(('power',5),baseline)['power'],5)
            self.assertIn('PC005;',fake.sent)

if __name__ == '__main__': unittest.main()
