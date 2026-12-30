"""Check the deterministic gesture asset used by the stub branch."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


STUB = Path(__file__).parent / "fixtures" / "gesture_stub.py"
EXPECTED = {
    "kind": "gesture",
    "name": "palm",
    "at": 0.0,
    "confidence": 1.0,
    "target_id": "stub",
}


class CatAssetGateTests(unittest.TestCase):
    def test_gesture_stub_emits_fixed_json(self):
        result = subprocess.run(
            [sys.executable, "-B", str(STUB)],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(json.loads(result.stdout), EXPECTED)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
