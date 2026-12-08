import sys
import types
import unittest
from unittest.mock import patch
sys.modules.setdefault('serial',types.SimpleNamespace(Serial=None,SerialException=OSError))
import cat_radio as cat

class Port:
    def __init__(self):self.writes=[];self.frames=[]
    def reset_input_buffer(self):pass
    def flush(self):pass
    def write(self,data):self.writes.append(data)
    def read_until(self,*args,**kwargs):return self.frames.pop(0) if self.frames else b''
    def open(self):pass
    def close(self):pass

class CatReadTests(unittest.TestCase):
    def test_partial_usb_reply_is_not_lost(self):
        port=Port();port.frames=[b'ID0',b'840;']
        self.assertEqual(cat.read_reply(port,'ID;',r'ID0840')[0],'ID0840')
        self.assertEqual(len(port.writes),1)

    def test_lost_read_reply_is_retried(self):
        port=Port()
        port.read_until=lambda *args,**kwargs:b'ID0840;' if len(port.writes)>1 else b''
        with patch.object(cat.time,'monotonic',side_effect=[0,.1,.2,.3,.4]),patch.object(cat.time,'sleep'):
            self.assertEqual(cat.read_reply(port,'ID;',r'ID0840',timeout=.15)[0],'ID0840')
        self.assertEqual(port.writes,[b'ID;',b'ID;'])

    def test_rejected_query_fails_immediately_without_retrying(self):
        port=Port();port.frames=[b'?;']
        with self.assertRaisesRegex(ValueError,'rejected'):cat.read_reply(port,'AG1;',r'AG1\d{3}')
        self.assertEqual(len(port.writes),1)

    def test_read_retry_cannot_send_setting_commands(self):
        port=Port()
        with self.assertRaises(ValueError):cat.read_reply(port,'TX1;',r'.*')
        self.assertEqual(port.writes,[])

    def test_swr_uses_only_reads_and_requires_local_rf_through_sample(self):
        profile = dict(driver='ftx1', identification='ID0840;')
        for tx, meters, expected, queries in (
            (0, [], (False, None), [b'ID;', b'TX;']),
            (1, [], (True, None), [b'ID;', b'TX;']),
            (2, [b'RM5000000;', b'TX2;'], (True, None),
             [b'ID;', b'TX;', b'RM5;', b'TX;']),
            (2, [b'RM5010000;', b'RM6065000;', b'TX2;'], (True, 65),
             [b'ID;', b'TX;', b'RM5;', b'RM6;', b'TX;']),
            (2, [b'RM5010;', b'RM6065;', b'TX0;'], (False, None),
             [b'ID;', b'TX;', b'RM5;', b'RM6;', b'TX;']),
        ):
            with self.subTest(tx=tx, meters=meters):
                port = Port()
                port.frames = [b'ID0840;', f'TX{tx};'.encode(), *meters]
                with patch.object(cat, 'ACTIVE_PROFILE', profile), \
                     patch.object(cat, 'selected_ports', return_value=['test']), \
                     patch.object(cat, 'native_connection', return_value=port):
                    self.assertEqual(cat.swr_sample('test'), expected)
                self.assertEqual(port.writes, queries)

    def test_final_gain_readback_must_match_not_just_initial_acknowledgment(self):
        port=Port();port.main_reads=0
        def write(data):
            port.writes.append(data)
            if data==b'ID;':port.frames=[b'ID0840;']
            elif data==b'AG0;':
                port.main_reads+=1
                port.frames=[b'AG0255;' if port.main_reads==1 else b'AG0000;']
            elif data==b'AG1;':port.frames=[b'AG1000;']
        port.write=write
        with patch.object(cat,'ACTIVE_PROFILE',{}),patch.object(cat,'ACTIVE_ENABLED',True), \
             patch.object(cat,'ACTIVE_PORT',None),patch.object(cat.glob,'glob',return_value=['test']), \
             patch.object(cat.serial,'Serial',return_value=port):
            with self.assertRaisesRegex(ValueError,'Final receiver audio readback'):
                cat.receiver_audio({'0':255})

    def test_configured_native_session_is_reused_and_closed_on_disconnect(self):
        class Session(Port):
            is_open=False
            def open(self):
                self.asserted=(self.dtr,self.rts)
                self.is_open=True
            def close(self):self.is_open=False
            def write(self,data):
                self.writes.append(data)
                self.frames=[{b'ID;':b'ID0840;',b'AG0;':b'AG0025;',b'AG1;':b'AG1000;'}[data]]
        port=Session()
        profile=dict(port='test',baud=38400,driver='ftx1',identification='ID0840;')
        with patch.object(cat,'ACTIVE_PROFILE',profile),patch.object(cat,'ACTIVE_PORT','test'), \
             patch.object(cat,'ACTIVE_ENABLED',True),patch.object(cat,'NATIVE_SERIAL',None), \
             patch.object(cat,'NATIVE_KEY',None),patch.object(cat.serial,'Serial',return_value=port) as factory:
            self.assertEqual(cat.ping(),'ID0840;')
            self.assertEqual(cat.ping(),'ID0840;')
            self.assertEqual(cat.receiver_audio()['gains']['0'],25)
            self.assertEqual(factory.call_count,1)
            self.assertEqual(port.asserted,(False,False))
            cat.configure(None)
            self.assertFalse(port.is_open)

if __name__=='__main__':unittest.main()
