"""Download the official MediaPipe short-range face detector model.

This script is intentionally manual. The application never downloads model
assets during normal startup.

Source:
https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "models" / "blaze_face_short_range.tflite"


def download_model(output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(MODEL_URL, timeout=120) as response:
        output_path.write_bytes(response.read())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Destination path. Defaults to {DEFAULT_OUTPUT}",
    )
    args = parser.parse_args()
    download_model(args.output)
    print(f"Downloaded MediaPipe face detector model to {args.output}")


if __name__ == "__main__":
    main()
