"""CI smoke test for a frozen Pandora Paint build.

Launches the built executable headless (Qt "offscreen" platform) against a throw-away config dir
with diagnostic logging switched on, then waits for the app to log "main window shown". That proves
the bundle starts end-to-end - Python, PyQt6, numpy, moderngl and the bundled icons/fonts/wiki - not
just that PyInstaller produced a file. A crash, or a missing module/data file, fails the job and the
app's own log is printed.

It then has the frozen app download and load the ooz Oodle decoder (Automatic mode's Linux/macOS
path) through `PandoraPaint --game-source`.

It also checks the native pieces that PyInstaller has been known to drop are actually in the bundle
(Pillow's _imaging decoder, moderngl's extension, glcontext).

Usage: python smoke_test.py <path-to-executable> <bundle-dir>
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

TIMEOUT_S = 60


def check_bundle(bundle: pathlib.Path) -> list[str]:
    problems = []
    wanted = {
        "Pillow native decoder (_imaging)": "_imaging*",
        "moderngl extension (mgl)": "mgl*",
        "glcontext backend": "glcontext",
        "item_wiki.json": "item_wiki.json",
        "Bebas Neue font": "BebasNeue-Regular.ttf",
        "app icon": "pandora-paint-1024.png",
        "py7zr's native PPMd codec (extractor download)": "pyppmd",
    }
    for label, pattern in wanted.items():
        if not any(bundle.rglob(pattern)):
            problems.append(f"missing from bundle: {label} ({pattern})")
    return problems


def main() -> int:
    exe = pathlib.Path(sys.argv[1]).resolve()
    bundle = pathlib.Path(sys.argv[2]).resolve()
    if not exe.is_file():
        print(f"::error::executable not found: {exe}")
        return 1

    problems = check_bundle(bundle)
    for p in problems:
        print(f"::error::{p}")
    if problems:
        return 1

    cfg_dir = pathlib.Path(tempfile.mkdtemp(prefix="pp-smoke-"))
    export_dir = cfg_dir / "export"
    export_dir.mkdir()
    (cfg_dir / "config.json").write_text(
        json.dumps(
            {
                "logging": True,
                "settings": {"first_run_done": True, "export_prompted": True},
                "export": {"folder": str(export_dir)},
                "paths": {},
                "models": [],
            }
        ),
        encoding="utf-8",
    )
    log_file = cfg_dir / "pandorapaint.log"

    env = dict(os.environ)
    env.update(PANDORAPAINT_CONFIG_DIR=str(cfg_dir), PANDORAPAINT_DATA_DIR=str(cfg_dir / "data"),
               QT_QPA_PLATFORM="offscreen")
    proc = subprocess.Popen([str(exe)], env=env, cwd=str(cfg_dir))
    ok = False
    try:
        deadline = time.monotonic() + TIMEOUT_S
        while time.monotonic() < deadline:
            if log_file.exists() and "main window shown" in log_file.read_text(
                encoding="utf-8", errors="replace"
            ):
                ok = True
                break
            if proc.poll() is not None:
                print(f"::error::app exited early with code {proc.returncode}")
                break
            time.sleep(1)
        else:
            print(f"::error::app did not show its main window within {TIMEOUT_S}s")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=15)

    print("----- pandorapaint.log -----")
    print(log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else "(no log)")
    if not ok:
        return 1
    print("Smoke test passed: main window shown.")

    # Automatic mode inside the frozen app: download the ooz decoder exactly as a user's click
    # would, then load it (a native extension imported from outside the bundle). On Windows the
    # game's own Oodle DLL is normally used, but the ooz fallback must work there too.
    for cmd in (["download-decoder"], ["check-decoder"]):
        r = subprocess.run([str(exe), "--game-source", *cmd], env=env, cwd=str(cfg_dir),
                           capture_output=True, text=True, timeout=300)
        print("$ PandoraPaint --game-source %s -> exit %d\n%s%s"
              % (" ".join(cmd), r.returncode, r.stdout, r.stderr[-2000:]))
        if r.returncode != 0:
            print("::error::frozen app couldn't %s" % " ".join(cmd))
            return 1
    print("Smoke test passed: frozen app downloads and loads the Oodle decoder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
