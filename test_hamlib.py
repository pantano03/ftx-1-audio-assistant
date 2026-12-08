import unittest
from unittest.mock import patch
from hamlib_adapter import Hamlib, find_model, catalog

class HamlibTests(unittest.TestCase):
    def test_voice_model_matching_is_unique(self):
        data=[dict(model_id=3073,maker='Icom',model='IC-7300'),
              dict(model_id=2014,maker='Kenwood',model='TS-590SG')]
        with patch('hamlib_adapter.catalog',return_value=data):
            self.assertEqual(find_model('Icom seven three zero zero')['model_id'],3073)
            self.assertEqual(find_model('Kenwood TS 590 S G')['model_id'],2014)
            self.assertIsNone(find_model('some radio'))

    def test_no_transmit_or_raw_command_api(self):
        rig=Hamlib()
        for command,args in [('set_ptt',(1,)),('send_cmd',('TX1;',)),
                             ('set_func',('TUNER',1)),('set_level',('VOXGAIN',1)),
                             ('set_freq',('14000000\nT 1',))]:
            with self.subTest(command=command),self.assertRaises(ValueError):rig.call(command,*args)

    def test_watt_conversion_must_round_trip_before_setting(self):
        rig=Hamlib()
        current=dict(power_supported=True,frequency=14250000,hamlib_mode='USB')
        with patch.object(rig,'number',side_effect=[1.0,100000]):
            with self.assertRaises(ValueError):rig.validate('power',200,current)
        with patch.object(rig,'number',side_effect=[.1,10000]):
            self.assertEqual(rig.validate('power',10,current),.1)

if __name__=='__main__':unittest.main()
