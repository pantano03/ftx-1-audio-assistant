"""Hardware-free transaction, recovery and RF-interlock checks."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from field_tuning import FieldTuning
import test_settings  # noqa: F401 - installs the hardware-free harness
import app,cat_radio as cat

class FieldTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'session.json'
  self.current=dict(frequency=14250000,mode=cat.MODES['2'],power=6,power_unit='field head',radio_port='test-if00')
  self.identity=dict(driver='ftx1',identification='ID0840;',port='test-if00',minimum_power=5)
  self.writes=[];self.transmitting=False;self.fail=None
  self.session=FieldTuning(self.path,self.read,self.validate,self.context,cat.MODES)
 def tearDown(self):self.tmp.cleanup()
 def context(self):
  if self.transmitting:raise ValueError('Release the key')
  return dict(self.identity)
 def validate(self,action,value,current):
  if action=='frequency' and 30000<=value<=470000000:return
  if action=='mode' and value in cat.MODES:return
  if action=='power' and 5<=value<=(10 if current['power_unit']=='field head' else 100):return
  raise ValueError('Unsupported setting')
 def read(self,change=None,expected=None):
  if change:
   self.assertTrue(self.path.exists(),'journal must precede first write')
   self.assertEqual(self.current,expected)
   action,value=change;self.validate(action,value,self.current)
   self.writes.append(change)
   self.current[action]=cat.MODES[value] if action=='mode' else value
   if self.fail==action:raise ValueError('Readback unavailable after write')
  return dict(self.current)
 def start(self):return self.session.start(self.session.plan_start())
 def test_usb_offset_minimum_and_exact_restore(self):
  original=dict(self.current);plan=self.session.plan_start()
  self.assertFalse(self.path.exists());self.assertEqual(plan['target']['frequency'],14245000)
  self.assertEqual(plan['target']['power'],5)
  self.start();self.assertEqual(self.writes[0],('power',5));self.assertEqual(self.current['mode'],cat.MODES['3'])
  self.session.finish(self.session.plan_finish())
  self.assertEqual(self.current,original);self.assertFalse(self.path.exists())
  self.assertEqual(self.writes[-1],('power',6))
 def test_lsb_offset_other_direction(self):
  self.current['mode']=cat.MODES['1']
  self.assertEqual(self.session.plan_start()['target']['frequency'],14255000)
 def test_amplifier_has_same_absolute_minimum(self):
  self.current.update(power_unit='amplifier',power=80)
  self.assertEqual(self.session.plan_start()['target']['power'],5)
 def test_repeat_start_cannot_overwrite_original(self):
  self.start();saved=self.path.read_bytes()
  with self.assertRaises(ValueError):self.session.plan_start()
  self.assertEqual(self.path.read_bytes(),saved)
 def test_mode_change_frequency_shift_and_power_recall_are_corrected(self):
  original=dict(self.current)
  normal_read=self.read
  def shifted(change=None,expected=None):
   result=normal_read(change,expected)
   if change and change[0]=='mode':
    self.current['frequency']+=700
    self.current['power']=9
    result=dict(self.current)
   return result
  self.session.read=shifted
  self.start()
  self.assertEqual(self.current['frequency'],14245000)
  self.assertEqual(self.current['power'],5)
  self.session.finish(self.session.plan_finish())
  self.assertEqual(self.current,original)
 def test_changed_baseline_no_writes_or_journal(self):
  plan=self.session.plan_start();self.current['frequency']+=1000
  with self.assertRaises(ValueError):self.session.start(plan)
  self.assertFalse(self.writes);self.assertFalse(self.path.exists())
 def test_keyed_radio_refuses_start_and_restore(self):
  self.transmitting=True
  with self.assertRaises(ValueError):self.session.plan_start()
  self.transmitting=False;self.start();self.transmitting=True
  with self.assertRaises(ValueError):self.session.plan_finish()
  self.assertTrue(self.path.exists())
 def test_power_below_verified_minimum_not_increased(self):
  self.current['power']=1
  with self.assertRaises(ValueError):self.session.plan_start()
  self.assertFalse(self.writes)
 def test_offset_out_of_range_refused(self):
  self.current['frequency']=30000
  with self.assertRaises(ValueError):self.session.plan_start()
 def test_restart_and_uncertain_write_restore(self):
  original=dict(self.current);self.fail='mode'
  with self.assertRaises(ValueError):self.start()
  self.assertTrue(self.path.exists());self.fail=None
  recovered=FieldTuning(self.path,self.read,self.validate,self.context,cat.MODES)
  recovered.finish(recovered.plan_finish())
  self.assertEqual(self.current,original);self.assertFalse(self.path.exists())
 def test_failed_restore_retains_journal_for_new_confirmation(self):
  self.start();self.fail='frequency'
  with self.assertRaises(ValueError):self.session.finish(self.session.plan_finish())
  self.assertTrue(self.path.exists());self.fail=None
  self.session.finish(self.session.plan_finish());self.assertFalse(self.path.exists())
 def test_wrong_radio_refuses_restore(self):
  self.start();self.identity['port']='another-radio'
  with self.assertRaises(ValueError):self.session.plan_finish()
  self.assertTrue(self.path.exists())
 def test_manual_change_before_finish_confirmation_requires_new_proposal(self):
  self.start();plan=self.session.plan_finish();self.current['frequency']+=1000
  with self.assertRaises(ValueError):self.session.finish(plan)
  self.assertTrue(self.path.exists())
 def test_exact_voice_commands_and_no_compound_commands(self):
  for phrase,expected in [('start field tuning','start field tuning'),('finish tuning','finish tuning')]:
   self.assertEqual(app.parse(phrase),(expected,None))
  for phrase in ['do not start field tuning','start field tuning and transmit','finish tuning and set power ten watts']:
   with self.assertRaises(ValueError):app.parse(phrase)
 def test_voice_proposals_require_confirmation_cancel_preserves_session(self):
  with patch.object(app,'TUNING',self.session),patch.object(app,'speak'):
   app.command('start field tuning');self.assertFalse(self.writes)
   app.command('cancel');self.assertFalse(self.path.exists())
   app.command('start field tuning');app.command('confirm');self.assertTrue(self.session.active)
   with self.assertRaises(ValueError):app.command('set power five watts')
   app.command('finish tuning');app.command('cancel');self.assertTrue(self.session.active)
   app.command('finish tuning');app.command('confirm');self.assertFalse(self.session.active)
  app.STATE['pending']=None

class InterlockTests(unittest.TestCase):
 def test_only_queries_and_refuse_transmit_split_or_sub(self):
  profile={'driver':'ftx1','identification':'ID0840;'}
  for tx,split,sub in [('0','0','0'),('1','0','0'),('2','0','0'),('0','1','0'),('0','0','1')]:
   class Connection:
    def __init__(self):self.sent=[]
    def reset_input_buffer(self):pass
    def write(self,data):self.command=data.decode();self.sent.append(self.command)
    def flush(self):pass
    def read_until(self,*args,**kw):return {'ID;':b'ID0840;','TX;':('TX'+tx+';').encode(),'ST;':('ST'+split+';').encode(),'FT;':('FT'+sub+';').encode()}[self.command]
   conn=Connection()
   with patch.object(cat,'ACTIVE_PROFILE',profile),patch.object(cat,'selected_ports',return_value=['test-if00']),patch.object(cat,'native_connection',return_value=conn),patch.object(cat,'release_native'):
    if (tx,split,sub)==('0','0','0'):self.assertEqual(cat.tuning_context()['minimum_power'],5)
    else:
     with self.assertRaises(ValueError):cat.tuning_context()
   self.assertTrue(set(conn.sent)<= {'ID;','TX;','ST;','FT;'})
 def test_unverified_profile_refused_without_serial_access(self):
  with patch.object(cat,'ACTIVE_PROFILE',{'driver':'hamlib'}),patch.object(cat,'native_connection') as opened:
   with self.assertRaises(ValueError):cat.tuning_context()
   opened.assert_not_called()

if __name__=='__main__':unittest.main()
