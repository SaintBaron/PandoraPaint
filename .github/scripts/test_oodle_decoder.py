"""CI check that Automatic mode can decompress Oodle data on this OS.

Downloads the ooz decoder exactly the way the app does (game_source.download_ooz: pinned wheel,
verified, unpacked into the deps folder), loads it through game_source.load_oodle, and decodes the
fixture pages made by make_oodle_fixtures.py (one per Oodle codec). Fails on any mismatch.

Usage: python test_oodle_decoder.py <fixtures_dir>
"""

import hashlib
import json
import os
import pathlib
import struct
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["PANDORAPAINT_CONFIG_DIR"] = tempfile.mkdtemp(prefix="pp-ooz-")
os.environ["PANDORAPAINT_DATA_DIR"] = os.path.join(os.environ["PANDORAPAINT_CONFIG_DIR"], "data")

import game_source as gs  # noqa: E402


def main():
    fx = pathlib.Path(sys.argv[1])
    manifest = json.loads((fx / "manifest.json").read_text())
    print("wheel for this machine:", gs.ooz_wheel_key())
    print("installed to:", gs.download_ooz())
    backend = gs.load_oodle(game_dir="", extractor_dir="")
    print("decompressor:", backend.label)
    if "ooz" not in backend.label or "downloaded" not in backend.label:
        print("::error::expected the downloaded ooz decoder, got %s" % backend.label)
        return 1
    failed = 0
    for codec in manifest["codecs"]:
        blob = (fx / ("page." + codec)).read_bytes()
        size = struct.unpack_from("<Q", blob)[0]
        out = backend.decompress(blob[8:], size)
        ok = len(out) == manifest["size"] and hashlib.sha256(out).hexdigest() == manifest["sha256"]
        print("%-10s %s" % (codec, "ok" if ok else "MISMATCH"))
        if not ok:
            print("::error::%s page decoded wrongly" % codec)
            failed += 1
    try:  # a corrupt stream must raise, not crash or return garbage
        backend.decompress(b"\x00" * 64, manifest["size"])
        print("::error::corrupt input was accepted")
        failed += 1
    except ValueError:
        print("corrupt     rejected (ok)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
