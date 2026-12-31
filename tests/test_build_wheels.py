"""tools/build_wheels.py: the platform wheels that carry aiset-floor (no Go needed here)."""

import base64
import csv
import hashlib
import importlib.util
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_wheels", ROOT / "tools" / "build_wheels.py")
build_wheels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_wheels)

INFO = "aiset_cli-1.2.3.dist-info"
SCRIPT = "aiset_cli-1.2.3.data/scripts/aiset-floor"


class PlatformWheel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pure = Path(tmp.name) / "aiset_cli-1.2.3-py3-none-any.whl"
        with zipfile.ZipFile(self.pure, "w") as z:
            z.writestr("aiset/__init__.py", "")
            z.writestr(f"{INFO}/licenses/LICENSE", "MIT")
            z.writestr(f"{INFO}/METADATA", "Name: aiset-cli\nVersion: 1.2.3\nLicense-File: LICENSE\n\nReadme\n")
            z.writestr(f"{INFO}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            z.writestr(f"{INFO}/RECORD", "")
        tags = build_wheels.TARGETS["linux", "amd64"]
        self.wheel = build_wheels.platform_wheel(self.pure, tags, "aiset-floor", b"\x7fELF", b"notices")
        with zipfile.ZipFile(self.wheel) as z:
            self.files = {i.filename: z.read(i) for i in z.infolist()}
            self.modes = {i.filename: i.external_attr >> 16 for i in z.infolist()}

    def test_tags_match_the_file_name(self):
        platforms = self.wheel.stem.split("-")[-1].split(".")
        lines = self.files[f"{INFO}/WHEEL"].decode().splitlines()
        self.assertEqual([f"Tag: py3-none-{p}" for p in platforms], [x for x in lines if x.startswith("Tag:")])
        self.assertIn("Root-Is-Purelib: false", lines)

    def test_the_program_is_an_executable_script(self):
        self.assertEqual(self.files[SCRIPT], b"\x7fELF")
        self.assertEqual(self.modes[SCRIPT], 0o100755)
        self.assertEqual(self.modes["aiset/__init__.py"], 0o100644)

    def test_record_lists_every_file_with_its_hash(self):
        rows = {path: (digest, size) for path, digest, size in csv.reader(io.StringIO(self.files[f"{INFO}/RECORD"].decode()))}
        self.assertEqual(set(rows), set(self.files))
        self.assertEqual(rows.pop(f"{INFO}/RECORD"), ("", ""))
        for path, (digest, size) in rows.items():
            want = base64.urlsafe_b64encode(hashlib.sha256(self.files[path]).digest()).rstrip(b"=").decode()
            self.assertEqual((digest, int(size)), (f"sha256={want}", len(self.files[path])), path)

    def test_every_licence_in_the_metadata_is_shipped(self):
        metadata = self.files[f"{INFO}/METADATA"].decode()
        named = [line.split(": ")[1] for line in metadata.splitlines() if line.startswith("License-File:")]
        self.assertEqual(named, ["LICENSE", build_wheels.LICENSES])
        for name in named:
            self.assertIn(f"{INFO}/licenses/{name}", self.files)


if __name__ == "__main__":
    unittest.main()
