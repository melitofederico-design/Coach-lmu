"""Download the Italian voice "Paola" for Piper into coach_lmu/voices (build and development only).

The app itself never downloads anything. Revision and checksums are pinned.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

REVISION = "b35e8d70c72a6e090b48d2886a80bce91d8a9593"
BASE = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REVISION}/it/it_IT/paola/medium/"
FILES = {
    "it_IT-paola-medium.onnx": "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20",
    "it_IT-paola-medium.onnx.json": "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa",
}
TARGET = Path(__file__).resolve().parent.parent / "coach_lmu" / "voices"


def main() -> int:
    TARGET.mkdir(exist_ok=True)
    for name, sha in FILES.items():
        path = TARGET / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
            print(f"{name}: ok")
            continue
        with urllib.request.urlopen(BASE + name, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            print(f"{name}: wrong checksum, not saved", file=sys.stderr)
            return 1
        path.write_bytes(data)
        print(f"{name}: downloaded ({len(data) / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
