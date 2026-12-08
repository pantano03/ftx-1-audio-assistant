import hashlib,json,os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from recognition_engine import transcribe,_verified_model

class BackendTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  self.model=self.root/'acceleration/models/base.en-encoder-30s.rknn'
  self.model.parent.mkdir(parents=True)
  self.model.write_bytes(b'verified-fixture')
  (self.model.parent/'manifest.json').write_text(json.dumps({'context':1500,'quantization':False,'sha256':hashlib.sha256(self.model.read_bytes()).hexdigest()}))
  (self.model.parent/'weights-verified.json').write_text(json.dumps({'exact_weight_match':True}))
  self.calls=[];_verified_model.cache_clear()
 def tearDown(self):self.tmp.cleanup()
 def fake_run(self,args,**kw):
  self.calls.append((args,kw))
  return subprocess.CompletedProcess(args,0,'read frequency','RKNN encoder active: full context\nRKNN encoder inference: 100 ms, status OK')
 def test_verified_npu_preserves_context_and_prompt(self):
  text,backend,error=transcribe(self.root,'clip.wav',1500,'test prompt',backend='rknn',run=self.fake_run)
  self.assertEqual((text,backend,error),('read frequency','rknn-encoder',None))
  args,kw=self.calls[0]
  self.assertIn('build-rknn',args[0]);self.assertEqual(args[args.index('-ac')+1],'1500')
  self.assertEqual(args[args.index('--prompt')+1],'test prompt')
 def test_failure_retries_original_cpu_without_npu_environment(self):
  def run(args,**kw):
   self.calls.append((args,kw))
   if 'build-rknn' in args[0]:raise subprocess.CalledProcessError(1,args)
   return subprocess.CompletedProcess(args,0,'read power','')
  with patch.dict(os.environ,{'FTX_RKNN_ENCODER':'stale'}):
   text,backend,error=transcribe(self.root,'clip.wav',1500,'prompt',backend='rknn',run=run)
  self.assertEqual((text,backend),('read power','cpu'));self.assertTrue(error)
  self.assertEqual(len(self.calls),2);self.assertNotIn('FTX_RKNN_ENCODER',self.calls[-1][1]['env'])
 def test_corrupt_model_never_runs_accelerated_binary(self):
  self.model.write_bytes(b'corrupted')
  text,backend,error=transcribe(self.root,'clip.wav',1500,'prompt',backend='rknn',run=self.fake_run)
  self.assertEqual(backend,'cpu');self.assertIn('checksum',error);self.assertEqual(len(self.calls),1)
  self.assertNotIn('build-rknn',self.calls[0][0][0])
 def test_silent_npu_fallback_not_reported_as_acceleration(self):
  def run(args,**kw):
   self.calls.append((args,kw));return subprocess.CompletedProcess(args,0,'read mode','')
  text,backend,error=transcribe(self.root,'clip.wav',1500,'prompt',backend='rknn',run=run)
  self.assertEqual(backend,'cpu');self.assertIn('not verified',error);self.assertEqual(len(self.calls),2)

if __name__=='__main__':unittest.main()
