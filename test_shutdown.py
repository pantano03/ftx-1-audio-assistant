import unittest
from unittest.mock import patch
# Import the hardware-free test harness before the application.
import test_settings  # noqa: F401
import app

class ShutdownTests(unittest.TestCase):
    def setUp(self):app.STATE['pending']=None

    def test_shutdown_is_proposed_but_never_runs_without_confirmation(self):
        with patch.object(app.system_power,'available',return_value=True), \
             patch.object(app.system_power,'poweroff') as off, patch.object(app,'speak'):
            app.command('Shut down.')
            self.assertEqual(app.STATE['pending']['action'],'shutdown')
            off.assert_not_called()
            app.command('cancel')
            app.command('confirm')
            off.assert_not_called()

    def test_confirm_restores_audio_before_poweroff(self):
        events=[]
        with patch.object(app,'SHUTTING_DOWN',False), \
             patch.object(app.system_power,'available',return_value=True), \
             patch.object(app,'speak',side_effect=lambda _:events.append('speak')), \
             patch.object(app.RADIO_AUDIO,'recover',side_effect=lambda:events.append('restore')), \
             patch.object(app.system_power,'poweroff',side_effect=lambda:events.append('poweroff')):
            app.command('shutdown')
            events.clear()
            app.command('confirm')
            self.assertEqual(events,['speak','restore','poweroff'])
            self.assertTrue(app.SHUTTING_DOWN)

    def test_missing_permission_does_not_propose_or_poweroff(self):
        with patch.object(app.system_power,'available',return_value=False), \
             patch.object(app.system_power,'poweroff') as off, patch.object(app,'speak'):
            app.command('shutdown')
            self.assertIsNone(app.STATE['pending'])
            off.assert_not_called()

    def test_failure_leaves_assistant_running(self):
        with patch.object(app,'SHUTTING_DOWN',False), \
             patch.object(app.system_power,'available',return_value=True), \
             patch.object(app.RADIO_AUDIO,'recover'),patch.object(app,'speak') as speech, \
             patch.object(app.system_power,'poweroff',side_effect=RuntimeError('test failure')):
            app.shutdown_system()
            self.assertFalse(app.SHUTTING_DOWN)
            speech.assert_called_with('Shutdown failed. The system is still on.')

    def test_compound_shutdown_cannot_confirm_itself(self):
        with self.assertRaises(ValueError):app.parse('shutdown and confirm')

if __name__=='__main__':unittest.main()
