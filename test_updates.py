"""Spoken updates must use the normal click-confirm flow, without CAT writes."""
import array
from pathlib import Path
import tempfile
import time
import unittest
import wave
from unittest.mock import Mock, patch

import app


class UpdateCommandTests(unittest.TestCase):
    def setUp(self):
        self.state=patch.dict(app.STATE,{'pending':None,'radio_connected':False,'radio_setup_required':False,'connection_epoch':1})
        self.state.start()
        self.speak=patch.object(app,'speak').start()
        self.tuning=patch.object(app,'TUNING',active=False).start()
        self.cat=patch.object(app,'snapshot',side_effect=AssertionError('Update commands never send CAT')).start()
        self.check=patch.object(app.UPDATES,'check',return_value={'status':'available','id':'a'*64,'version':'1.0.1'}).start()
        self.install=patch.object(app.UPDATES,'install').start()
        self.addCleanup(patch.stopall)

    def test_aliases_parse_as_system_update(self):
        for text in ['UPDATE', 'UPDATE ASSISTANT','update the assistant','check for assistant updates','check for updates']:
            self.assertEqual(app.parse(text),('assistant_update',None))

    def test_click_confirmation_queues_prepared_release_once(self):
        app.command('update assistant')
        self.assertEqual(app.STATE['pending']['action'],'assistant_update')
        self.install.assert_not_called()
        app.command('confirm')
        self.install.assert_called_once_with('a'*64)
        self.assertIsNone(app.STATE['pending'])
        self.cat.assert_not_called()

    def test_cancel_and_expiry_never_install(self):
        app.command('update assistant');app.command('cancel')
        self.install.assert_not_called()
        app.command('update assistant');app.STATE['pending']['expires']=time.monotonic()-1
        app.command('confirm')
        self.install.assert_not_called()

    def test_latest_version_does_not_open_confirmation(self):
        self.check.return_value={'status':'current','current':'1.0.0'}
        app.command('update assistant')
        self.assertIsNone(app.STATE['pending'])
        self.speak.assert_called_with('The assistant is up to date.')

    def test_no_network_and_active_tuning_leave_installation_untouched(self):
        self.check.side_effect=ValueError('Cannot reach updates')
        with self.assertRaises(ValueError):app.command('update assistant')
        self.assertIsNone(app.STATE['pending'])
        self.install.assert_not_called()
        self.tuning.active=True
        with self.assertRaises(ValueError):app.command('update assistant')

    def transcript(self, text, *, confirmation=False):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'command.wav'
            with wave.open(str(path),'wb') as out:
                out.setparams((1,2,16000,0,'NONE','not compressed'))
                out.writeframes(array.array('h',[2000]*16000).tobytes())
            with (patch.object(app,'WAV',path),
                  patch.object(app,'transcribe',return_value=(text,'rknn-encoder',None)),
                  patch.object(app,'start_listening')):
                app.recognize(confirmation=confirmation,epoch=0)

    def test_update_works_during_radio_identification_and_epoch_change(self):
        app.STATE.update(radio_setup_required=True,connection_epoch=9)
        self.transcript('Update assistant.')
        self.assertEqual(app.STATE['pending']['action'],'assistant_update')
        self.check.assert_called_once()

    def test_spoken_confirm_cannot_approve_install(self):
        app.command('update assistant')
        app.STATE['connection_epoch']=0
        self.transcript('Confirm.',confirmation=True)
        self.assertIsNone(app.STATE['pending'])
        self.install.assert_not_called()

    def test_remote_clients_cannot_enqueue_update_notifications(self):
        handler=app.Handler.__new__(app.Handler)
        handler.path='/updates/notice';handler.client_address=('192.168.50.10',1)
        handler.send_error=Mock()
        with patch.object(app.UPDATES,'notice') as notice:
            handler.do_POST()
        handler.send_error.assert_called_once_with(403)
        notice.assert_not_called()


if __name__=='__main__':unittest.main()
