"""Emit a deterministic AyakoCat gesture event as JSON."""

import json


GESTURE = {
    "kind": "gesture",
    "name": "palm",
    "at": 0.0,
    "confidence": 1.0,
    "target_id": "stub",
}


if __name__ == "__main__":
    print(json.dumps(GESTURE, separators=(",", ":")))
