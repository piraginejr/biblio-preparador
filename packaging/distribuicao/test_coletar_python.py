import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from coletar_python import collect, wheel_inventory

class WheelInventoryTests(unittest.TestCase):
    def test_vendored_metadata_does_not_look_like_second_wheel(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with zipfile.ZipFile(root/"fixture-1.0-py3-none-any.whl","w") as z:
                z.writestr("fixture-1.0.dist-info/METADATA","Name: fixture\nVersion: 1.0\nLicense-Expression: MIT\n")
                z.writestr("fixture/_vendor/other-2.0.dist-info/METADATA","Name: other\nVersion: 2.0\n")
            rows=wheel_inventory(root)
            self.assertEqual([(r["nome"],r["versao"]) for r in rows],[("fixture","1.0")])
    def test_multiple_root_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with zipfile.ZipFile(root/"fixture-1.0-py3-none-any.whl","w") as z:
                z.writestr("fixture-1.0.dist-info/METADATA","Name: fixture\nVersion: 1.0\n")
                z.writestr("other-2.0.dist-info/METADATA","Name: other\nVersion: 2.0\n")
            with self.assertRaises(ValueError):
                wheel_inventory(root)

    def test_windows_exige_apenas_opencv_headless(self):
        wheel = {"nome":"opencv-python-headless","versao":"5.1.0.95","artefato_sha256":"0"*64}
        with tempfile.TemporaryDirectory() as d, patch("coletar_python.run") as run, \
                patch("coletar_python.wheel_inventory",return_value=[wheel]):
            result = collect("python", Path(d)/"runtime", opencv_headless=True)
            self.assertIn("opencv-python-headless==5.1.0.95", result["resolucao"])
            self.assertNotIn("opencv-python==5.1.0.95", result["resolucao"])
            self.assertEqual(run.call_count, 3)

    def test_windows_bloqueia_duas_variantes_antes_do_pip_install(self):
        names = [{"nome":"opencv-python"},{"nome":"opencv-python-headless"}]
        with tempfile.TemporaryDirectory() as d, patch("coletar_python.run") as run, \
                patch("coletar_python.wheel_inventory",return_value=names):
            with self.assertRaisesRegex(ValueError,"exatamente uma"):
                collect("python", Path(d)/"runtime", opencv_headless=True)
            self.assertEqual(run.call_count, 1)
