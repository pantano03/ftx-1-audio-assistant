"""Hardware-free regressions; real voice/NPU tests run on the development unit."""
import sys, types, unittest
from pathlib import Path
from unittest.mock import Mock
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
sys.modules['piper']=types.SimpleNamespace(PiperVoice=types.SimpleNamespace(load=Mock(return_value=Mock())))
result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover(str(root),pattern='test_*.py'))
raise SystemExit(not result.wasSuccessful())
