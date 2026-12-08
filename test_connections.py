import sys
import types
import tempfile
import unittest
from pathlib import Path
sys.modules.setdefault('serial',types.SimpleNamespace(Serial=None,SerialException=OSError))
from radio_connection import Connections

class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=Path(self.folder.name)/'profiles.json'
        self.usb={'radio-A':dict(port='radio-A',auto_probe=True)}
        self.answer='ID0840;';self.rate=38400;self.calls=[];self.events=[];self.selected=None
        self.busy=False
        self.manager=self.make()
    def tearDown(self):self.folder.cleanup()
    def identify(self,port,baud):
        self.calls.append((port,baud))
        return self.answer if baud==self.rate else None
    def select(self,profile):self.selected=profile
    def make(self):
        return Connections(self.path,self.select,lambda:{'frequency':14250000},
            lambda *event:self.events.append(event),busy=lambda:self.busy,
            devices=lambda:self.usb,identify=self.identify)

    def test_remembers_baud_and_rechecks_identity_on_reconnect(self):
        self.rate=115200
        self.manager.tick(0)
        self.assertEqual(self.events[-1][0],'connected')
        self.usb={};self.manager.tick(.5)
        self.assertEqual(self.events[-1][2],'Radio disconnected.')
        self.usb={'radio-A':dict(port='radio-A',auto_probe=True)}
        self.manager=self.make();self.calls.clear()
        self.manager.tick(1)
        self.assertEqual(self.calls[0],('radio-A',115200))
        self.assertEqual(self.manager.online['identification'],'ID0840;')

    def test_unknown_model_but_verified_protocol_is_called_radio(self):
        self.answer='ID9999;'
        self.manager.tick(0)
        self.assertEqual(self.events[-1][2],'Radio connected.')
        self.assertEqual(self.selected['driver'],'yaesu_ascii')

    def test_unknown_device_is_not_sprayed_with_protocols(self):
        self.usb={'generic':dict(port='generic',auto_probe=False)}
        self.manager.tick(0)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.events[-1][0],'unknown')
        count=len(self.events)
        self.manager.tick(4)
        self.assertEqual(len(self.events),count)

    def test_manual_family_choice_enables_bounded_identification(self):
        self.usb={'generic':dict(port='generic',auto_probe=False)}
        self.manager.tick(0)
        self.manager.specify_model('Yaesu FTX one F')
        self.manager.tick(1)
        self.assertEqual(self.events[-1][0],'connected')

    def test_shared_bridge_does_not_prove_remembered_model(self):
        self.manager.tick(0)
        self.manager=self.make();self.answer=None
        self.manager.tick(1)
        self.assertIsNone(self.manager.online)

    def test_disconnect_is_detected_even_while_recording(self):
        self.manager.tick(0)
        self.busy=True;self.usb={}
        self.manager.tick(.5)
        self.assertIsNone(self.selected)
        self.assertEqual(self.events[-1][0],'disconnected')

    def test_idle_heartbeat_detects_nonresponsive_radio_without_spam(self):
        self.manager.tick(0);self.answer=None
        self.manager.tick(3);self.assertIsNotNone(self.manager.online)
        self.manager.tick(6);self.assertIsNone(self.manager.online)
        self.assertEqual(self.events[-1][0],'disconnected')

    def test_unverified_read_schema_does_not_enable_control(self):
        self.manager.validate=lambda:(_ for _ in ()).throw(ValueError('wrong schema'))
        self.manager.tick(0)
        self.assertIsNone(self.manager.online)
        self.assertIsNone(self.selected)

    def test_discovery_yields_after_button_press_instead_of_scanning_all_bauds(self):
        def identify(port,baud):
            self.calls.append((port,baud))
            self.busy=True
            return None
        self.manager.identify=identify
        self.manager.tick(0)
        self.assertEqual(len(self.calls),1)
        self.assertIsNone(self.manager.online)
        self.assertEqual(self.events,[])

    def test_remembered_radio_gets_startup_retry_before_baud_sweep_or_model_prompt(self):
        self.manager.tick(0)
        self.manager=self.make();self.calls.clear();self.events.clear()
        self.answer=None
        self.manager.tick(0)
        self.assertEqual(self.calls,[('radio-A',38400)])
        self.assertEqual(self.events,[])
        self.answer='ID0840;'
        self.manager.tick(1)
        self.assertEqual(self.events[-1][0],'connected')

    def test_heartbeat_uses_existing_session_instead_of_reopening_probe(self):
        self.manager.tick(0);self.calls.clear()
        self.manager.heartbeat=lambda:'ID0840;'
        self.manager.tick(3)
        self.assertEqual(self.calls,[])
        self.assertIsNotNone(self.manager.online)

if __name__=='__main__':unittest.main()
