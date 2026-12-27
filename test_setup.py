import sys
import unittest
from pathlib import Path


class SetupTest(unittest.TestCase):
    def test_prerequisites(self):
        self.assertEqual(sys.version_info[:2], (3, 12))
        for file in ("README.md", "AGENTS.md"):
            self.assertIn("QueueWatch", Path(file).read_text(encoding="utf-8"))
