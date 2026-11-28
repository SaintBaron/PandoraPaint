"""Build ooz's command-line compressor from the pinned pyooz source and compress one 64 KB page
(the SDF archives' page size) with each Oodle LZ codec. Writes <out>/page.<codec> files in the
ooz CLI format (u64 little-endian unpacked size + raw stream) and <out>/manifest.json with the
expected SHA-256 of the original page. Linux CI only (needs g++).

Usage: python make_oodle_fixtures.py <out_dir>
"""

import hashlib
import json
import os
import pathlib
import random
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

SDIST_URL = ("https://files.pythonhosted.org/packages/97/95/025dc21dbfe92855d6ab7b3c960159a682f647"
             "f71ac748714f0512695af6/pyooz-0.0.8.tar.gz")
SDIST_SHA256 = "98916331773493764483bc6448c9c6166bf2440939abe77cd140509038cc3adf"
CODECS = ("kraken", "mermaid", "selkie", "leviathan")
# ooz's file-system / Path of Exile helpers aren't needed for the compressor
SKIP = {"bun_extract_file.cpp", "validate.cpp", "ggpk_vfs.cpp", "stdafx.cpp", "utf.cpp",
        "bun.cpp", "fnv.cpp"}


def page():
    r = random.Random(41)
    words = [bytes(r.choice(b"abcdefghijklmnop") for _ in range(r.randint(2, 9))) for _ in range(300)]
    buf = bytearray()
    while len(buf) < 65536:
        if r.random() < 0.8:
            buf += r.choice(words) + b" "
        else:
            buf += bytes(r.getrandbits(8) for _ in range(r.randint(1, 12)))
    return bytes(buf[:65536])


def main():
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    work = pathlib.Path(tempfile.mkdtemp())
    tgz = work / "pyooz.tar.gz"
    urllib.request.urlretrieve(SDIST_URL, tgz)  # noqa: S310 - pinned https URL
    if hashlib.sha256(tgz.read_bytes()).hexdigest() != SDIST_SHA256:
        sys.exit("pyooz source tarball hash mismatch")
    with tarfile.open(tgz) as t:
        t.extractall(work, filter="data")
    src = work / "pyooz-0.0.8" / "ooz" / "dep" / "ooz"
    cpp = sorted(str(p) for p in src.glob("*.cpp") if p.name not in SKIP)
    exe = work / "ooz"
    subprocess.run(["g++", "-O2", "-std=c++17", "-w", "-DSIMDE_ENABLE_NATIVE_ALIASES",
                    "-I", str(src / "simde"), "-o", str(exe), *cpp], check=True)
    data = page()
    raw = work / "page.bin"
    raw.write_bytes(data)
    manifest = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "codecs": []}
    for c in CODECS:
        dst = out / ("page." + c)
        subprocess.run([str(exe), "-z", "--" + c, "-f", str(raw), str(dst)], check=True)
        print("%-10s %6d -> %6d bytes" % (c, len(data), dst.stat().st_size))
        manifest["codecs"].append(c)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    os.umask(0o022)
    sys.exit(main())
