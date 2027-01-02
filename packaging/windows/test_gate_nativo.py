"""Teste real da guarda de atualização no Windows; usa apenas pasta temporária."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from operacao import gate

@unittest.skipUnless(os.name=="nt","requer Win32 nativo")
class NativeGate(unittest.TestCase):
    def test_other_process_blocked_and_released(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            code="from pathlib import Path; from operacao import gate; import sys;\nwith gate(Path(sys.argv[1])): print('livre')"
            args=[sys.executable,"-B","-c",code,d]
            with gate(root):
                r=subprocess.run(args,cwd=Path(__file__).parent,capture_output=True,text=True,timeout=15)
                self.assertNotEqual(r.returncode,0)
                self.assertIn("Motor em uso",r.stderr)
            r=subprocess.run(args,cwd=Path(__file__).parent,capture_output=True,text=True,timeout=15)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn("livre",r.stdout)
