from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from clearanswer.safe_paths import scoped_file


class ScopedFileTests(TestCase):
    def test_accepts_bundled_style_filename(self):
        directory = Path("outputs")
        self.assertEqual(
            scoped_file(directory, "case_01__worker_skill.json"),
            directory / "case_01__worker_skill.json",
        )

    def test_rejects_nonportable_names(self):
        invalid_names = ("", "space name.json", "CON.json", "not/one/file.json", "name:stream.json")
        for name in invalid_names:
            with self.subTest(name=name), self.assertRaises(ValueError):
                scoped_file(Path("outputs"), name)

    def test_refuses_symbolic_links(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            link = root / "case_01.json"
            try:
                link.symlink_to(root / "other.json")
            except (NotImplementedError, OSError):
                self.skipTest("Symbolic links not available on this platform")
            with self.assertRaises(ValueError):
                scoped_file(root, link.name)
