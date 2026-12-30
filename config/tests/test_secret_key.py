import stat
import tempfile
from pathlib import Path
from unittest import TestCase

from config.secret_key import load_or_create_secret_key


class SecretKeyTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "secret_key"

    def test_created_once_and_private(self):
        key = load_or_create_secret_key(self.path)
        self.assertGreaterEqual(len(key), 50)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(load_or_create_secret_key(self.path), key)

    def test_empty_file_is_an_error(self):
        self.path.touch()
        with self.assertRaisesRegex(RuntimeError, "is empty"):
            load_or_create_secret_key(self.path)
