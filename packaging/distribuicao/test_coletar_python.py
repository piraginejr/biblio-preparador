import tempfile
import unittest
import zipfile
from pathlib import Path
from coletar_python import wheel_inventory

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
