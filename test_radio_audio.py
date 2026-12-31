import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
import types
sys.modules.setdefault('serial',types.SimpleNamespace(Serial=None))
from radio_audio import RadioAudio
from storage import save_json

class Receiver:
    def __init__(self):
        self.gains={'0':120,'1':45}
        self.port='radio-A'
        self.fail_mute=False
        self.fail_restore=False
        self.writes=[]
    def __call__(self,gains=None,expected_port=None):
        if expected_port is not None and expected_port!=self.port:raise ValueError('wrong radio')
        if gains:
            self.writes.append(dict(gains))
            if self.fail_restore and any(gains.values()):raise ValueError('disconnected')
            for key,value in gains.items():
                self.gains[key]=value
                if self.fail_mute and value==0:
                    self.fail_mute=False
                    raise ValueError('partial mute')
        return dict(port=self.port,gains=dict(self.gains))

class RadioAudioTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.journal=Path(self.folder.name)/'recover.json'
        self.receiver=Receiver()
        self.patch=patch('radio_audio.receiver_audio',self.receiver)
        self.patch.start()
        self.audio=RadioAudio(self.journal,lambda _:None)
    def tearDown(self):
        self.patch.stop();self.folder.cleanup()

    def test_nested_sessions_restore_only_after_last_speech(self):
        with self.audio.quiet():
            self.assertTrue(self.journal.exists())
            self.assertEqual(self.receiver.gains,{'0':0,'1':0})
            with self.audio.quiet():pass
            self.assertEqual(self.receiver.gains,{'0':0,'1':0})
        self.assertEqual(self.receiver.gains,{'0':120,'1':45})
        self.assertFalse(self.journal.exists())

    def test_exception_always_restores(self):
        with self.assertRaises(RuntimeError):
            with self.audio.quiet():raise RuntimeError('playback failed')
        self.assertEqual(self.receiver.gains,{'0':120,'1':45})

    def test_crash_recovery_and_replaced_radio(self):
        save_json(self.journal,self.receiver())
        self.receiver.gains={'0':0,'1':0}
        self.receiver.port='radio-B'
        with self.assertRaises(ValueError):self.audio.recover()
        self.assertTrue(self.journal.exists())
        self.assertEqual(self.receiver.writes,[])
        self.receiver.port='radio-A'
        RadioAudio(self.journal).recover()
        self.assertEqual(self.receiver.gains,{'0':120,'1':45})

    def test_partial_mute_is_rolled_back(self):
        self.receiver.fail_mute=True
        with self.audio.quiet():pass
        self.assertEqual(self.receiver.gains,{'0':120,'1':45})
        self.assertFalse(self.journal.exists())

    def test_failed_restore_keeps_journal_for_retry(self):
        with self.audio.quiet():self.receiver.fail_restore=True
        self.assertTrue(self.journal.exists())
        self.receiver.fail_restore=False
        self.audio.recover()
        self.assertEqual(self.receiver.gains,{'0':120,'1':45})

    def test_manual_volume_change_is_preserved(self):
        with self.audio.quiet():self.receiver.gains['0']=80
        self.assertEqual(self.receiver.gains,{'0':80,'1':45})

    def test_already_silent_receivers_do_not_get_redundant_writes(self):
        self.receiver.gains={'0':0,'1':0}
        with self.audio.quiet():self.assertFalse(self.journal.exists())
        self.assertEqual(self.receiver.writes,[])

    def test_silent_sub_receiver_does_not_get_redundant_mute_write(self):
        self.receiver.gains={'0':120,'1':0}
        with self.audio.quiet():self.assertEqual(self.receiver.writes,[{'0':0}])
        self.assertEqual(self.receiver.gains,{'0':120,'1':0})

if __name__=='__main__':unittest.main()
