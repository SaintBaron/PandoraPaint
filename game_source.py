"""
game_source.py - read Pandora Paint's assets straight from the installed game.

Fetching game files (Quick Setup, or Settings > Game Assets):

  Pandora Paint finds the game install, reads its SDF archives with Tsaheylu Extractor's reader
  and copies every file it can use - the exact game bytes, laid out exactly like an extractor
  export (blue/...) - into a cache folder the user chooses. That folder then becomes the asset
  folder of the Ikran / Na'vi / Camo panels, so everything downstream is the usual workflow; any
  path in those panels can still be changed by hand.

  Once a cache has been fetched, every launch keeps it in step with the game: a cheap size/mtime
  check, and only after a game patch the archive is re-read and changed files are copied again.
  Panels still pointing at the cache re-resolve from it; paths the user edited are left alone.

Archive reading is done by Tsaheylu Extractor's own reader modules (sdf_reader.py + sdf_toc.py,
MIT licence, (c) JasperZebra), loaded from either the user's extractor folder or a copy Pandora
Paint downloads from the official GitHub release (hash-pinned, only the reader modules are kept).
Nothing from the extractor is bundled with Pandora Paint.

Oodle (the game's compressor) is the one platform-specific piece:
  * Windows   the game's own oo2core_*_win64.dll (found automatically)
  * Linux/Mac the open-source ooz decoder, which Pandora Paint downloads on request (pinned
              pyooz wheel from PyPI, GPL-3, kept in the deps folder and never bundled), or a
              native liboo2core .so/.dylib you point at. A pip-installed pyooz also works.

Command line (handy for testing without the UI):
    python game_source.py status [--json]
    python game_source.py fetch [--force]
    python game_source.py download-extractor
    python game_source.py download-decoder
    python game_source.py setup              # downloads whatever is still missing
    python game_source.py check-decoder
In a built app the same commands run as:  PandoraPaint --game-source <command>
"""

from __future__ import annotations

import concurrent.futures
import ctypes
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import types

import assets

# Not used here: imported so a frozen (PyInstaller) build bundles the stdlib modules that the
# extractor's reader modules import - those are loaded from disk at runtime, so PyInstaller's
# import scan never sees them.
import argparse  # noqa: F401
import dataclasses  # noqa: F401
import pickle  # noqa: F401,S403
import struct  # noqa: F401
import time  # noqa: F401
import typing  # noqa: F401
import zlib  # noqa: F401

log = assets.get_logger("game_source")

# Every file is cached as the exact game bytes (the extractor's "raw" output) - Pandora Paint
# does all decoding itself. v1 caches held decoded text for some files, so they're re-extracted.
MANIFEST_VERSION = 2

# The extractor release Pandora Paint can download. Pinned by size + SHA-256 so a tampered or
# swapped asset is refused; bump these three together when moving to a newer release.
EXTRACTOR_RELEASE = {
    "version": "1.06",
    "url": "https://github.com/JasperZebra/Tsaheylu_Extractor/releases/download/v1.06/"
    "Tsaheylu_Extractor_v1.06.7z",
    "size": 157211898,
    "sha256": "b250fcade8d5eb58f6147273fe1e68c08e21b5e8795d00620c50443fb51ceb41",
    "page": "https://github.com/JasperZebra/Tsaheylu_Extractor/releases",
}
# The open-source Oodle decoder (ooz, via the pyooz wheels on PyPI) - what makes Automatic mode
# work on Linux and macOS, where the game's Oodle DLL can't load. Downloaded on request into the
# deps folder, never bundled (it's GPL-3). One stable-ABI wheel per platform works with any
# Python >= 3.8, frozen builds included. Pinned by URL + SHA-256 + size.
OOZ_RELEASE = {
    "version": "0.0.8",
    "project": "https://pypi.org/project/pyooz/0.0.8/",
    "source": "https://github.com/zao/pyooz",
    "wheels": {
        "macosx_10_9_universal2": (
            "https://files.pythonhosted.org/packages/79/a2/4d05fe3143bec2015905f2becacc41326da1d04488ddf3266abbba0bc514/pyooz-0.0.8-cp38-abi3-macosx_10_9_universal2.whl",
            "7fd7b26bf34a293e2414b6361c16c4dff80c3ba0494fb89e85024c5fd136af61", 110462),
        "manylinux_2_17_aarch64.manylinux2014_aarch64": (
            "https://files.pythonhosted.org/packages/fd/4d/cb6b157efdb2728c4ce93b1900292afc8659d71d5bf3675e8591138e5098/pyooz-0.0.8-cp38-abi3-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
            "193a87c7cd75f75890526503fe67d9160428e47086b42a3aaa092042b71cd406", 240348),
        "manylinux_2_17_x86_64.manylinux2014_x86_64": (
            "https://files.pythonhosted.org/packages/2f/47/b62dc161151e7835d1a8cbd295ae9f8f27a1bff261fdb098bf5eb1991181/pyooz-0.0.8-cp38-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
            "2359d5183388ec89561a3b2358c5533570da352d1e1af4290a932c8d0cf1ec9e", 226790),
        "musllinux_1_1_aarch64": (
            "https://files.pythonhosted.org/packages/9b/07/65a515f72a5c80f962e3858ac3430497e1cb729cd770ec8986a61482f12a/pyooz-0.0.8-cp38-abi3-musllinux_1_1_aarch64.whl",
            "a96e102b3c355dbc9e0203446c3f27108f22b95a6e863c6bfbd996eaa05c48a2", 790567),
        "musllinux_1_1_x86_64": (
            "https://files.pythonhosted.org/packages/31/8f/a41210ff522eb421fb7e6d7204d0eec8fc6aadaab5f2bb6d84b1a88609c0/pyooz-0.0.8-cp38-abi3-musllinux_1_1_x86_64.whl",
            "61e50be91d4188e0a24fabf8ccf17063610e572231335f6c673174a9afd5a419", 772649),
        "win_amd64": (
            "https://files.pythonhosted.org/packages/cf/5d/767b4cea8a864c558dad4df0ce3282abbc4d462dac415014bccd10605527/pyooz-0.0.8-cp38-abi3-win_amd64.whl",
            "9c0f22b8bec3277f807215a6256bdc6b77375e4d01067dfb580422c35b1d2d65", 39468),
        "win_arm64": (
            "https://files.pythonhosted.org/packages/e8/7d/abb711a5ea7f4df5069e76eac938a3acde704a983fd839f9b3ad4b4bea9b/pyooz-0.0.8-cp38-abi3-win_arm64.whl",
            "8b3aa6e87f993640ddf0d0f7969b807e3b205767f27c6b66bd15b5036b3a2ba6", 33817),
    },
}
READER_FILES = ("sdf_reader.py", "sdf_toc.py", "frozen_paths.py")
REQUIRED_READER_FILES = ("sdf_reader.py", "sdf_toc.py")
EXTRACTOR_LICENSE = """MIT License

Copyright (c) 2026 JasperZebra

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

PACK_TOC = ("sdf", "pc", "data", "sdf.sdftoc")
BASE_PACK = "rogue"  # the base game's archive set; DLC packs are dlc1, dlc2, ...
INDEX_VERSION = 1
MANIFEST_NAME = ".pandorapaint_source.json"
CAMO_NAMES = ("gearcamo_colorpalettes.rejuice", "gearcolorpalettes_vanity.rejuice")
IKRAN_EXT = {".mmb", ".dds", ".png", ".tga", ".mbansheepatterndata", ".mcolorpattern",
             ".mpatterncontrol"}
# Kept in the cached archive index (a broad superset of what is fetched, so tweaking the fetch
# rules never needs the slow archive decrypt again).
_INDEX_EXT = IKRAN_EXT | {".blueitemtype", ".rejuice"}
_INDEX_HINTS = ("characterart", "banshee", "detailnormals", "/dn_", "ch_dn_skin", "rejuice")


class SourceError(RuntimeError):
    """A problem the user can act on; the message is shown as-is in the UI."""


class Cancelled(RuntimeError):
    pass


# ============================================================================ settings
def settings():
    """The persisted cfg["source"] block, with defaults filled in."""
    s = dict(assets.load_config().get("source") or {})
    s.setdefault("game_dir", "")
    s.setdefault("extractor_dir", "")
    s.setdefault("oodle_path", "")  # no UI: chosen automatically (power users may set it)
    s.setdefault("cache_dir", "")
    return s


def update_settings(**changes):
    assets.update_config(lambda cfg: cfg.setdefault("source", {}).update(changes))


CACHE_FOLDER_NAME = "Game Assets"


def data_dir():
    """Per-user folder for Pandora Paint's DATA (fetched game files, downloaded reader/decoder) -
    the standard sibling of the config folder on each OS:
        Windows : %LOCALAPPDATA%\\PandoraPaint   (Local, not Roaming: GBs must not roam)
        macOS   : ~/Library/Application Support/PandoraPaint   (same folder as the config)
        Linux   : $XDG_DATA_HOME/PandoraPaint   (default ~/.local/share/PandoraPaint)
    PANDORAPAINT_DATA_DIR overrides it (portable installs, CI)."""
    override = os.environ.get("PANDORAPAINT_DATA_DIR")
    if override:
        return override
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or _home("AppData", "Local")
    elif sys.platform == "darwin":
        base = _home("Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or _home(".local", "share")
    return os.path.join(base, "PandoraPaint")


def default_cache_dir():
    """'Game Assets' in the per-user data folder (see data_dir)."""
    return os.path.join(data_dir(), CACHE_FOLDER_NAME)


def cache_exists(root=None):
    """True once a fetch has filled the cache - from then on every launch keeps it up to date."""
    return os.path.isfile(os.path.join(root or cache_dir(), MANIFEST_NAME))


def cache_dir():
    """Where fetched game files go (the panels' asset folder). May be a folder the user already
    uses for assets: the cache only ever manages the files it fetched itself."""
    return settings()["cache_dir"] or default_cache_dir()


def deps_dir():
    return os.path.join(data_dir(), "deps")


def managed_extractor_dir():
    return os.path.join(deps_dir(), "tsaheylu_extractor", EXTRACTOR_RELEASE["version"])


def managed_ooz_dir():
    return os.path.join(deps_dir(), "ooz", OOZ_RELEASE["version"])


def _legacy_deps_dir():
    """Where earlier builds kept downloads (inside the config folder); still honoured so an
    existing download isn't reported missing / fetched again."""
    return os.path.join(assets.config_dir(), "deps")


# ============================================================================ detection
def _home(*parts):
    return os.path.join(os.path.expanduser("~"), *parts)


def _realkey(p):
    try:
        return os.path.normcase(os.path.realpath(p))
    except OSError:
        return p


def _dedup(paths):
    seen, out = set(), []
    for p in paths:
        if not p:
            continue
        k = _realkey(p)
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def is_extractor_dir(d):
    return bool(d) and all(os.path.isfile(os.path.join(d, f)) for f in REQUIRED_READER_FILES)


def extractor_settings(d):
    """The extractor's own settings.json (afop_dir / oodle_dll / out_dir), or {}."""
    try:
        with open(os.path.join(d, "settings.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def find_extractor_dirs():
    """Valid extractor folders, best first: the configured one, Pandora Paint's downloaded copy,
    then any 'Tsaheylu*' folder (or its Tsaheylu_Extractor_x64 sub-folder) in the usual places."""
    cands = [resolve_extractor_dir(settings()["extractor_dir"]), managed_extractor_dir(),
             os.path.join(_legacy_deps_dir(), "tsaheylu_extractor", EXTRACTOR_RELEASE["version"])]
    roots = [_home("Desktop"), _home("Downloads"), _home("Documents"), _home()]
    if os.name == "nt":
        roots += [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]
    for r in roots:
        try:
            names = os.listdir(r) if r else []
        except OSError:
            continue
        for n in names:
            if "tsaheylu" not in n.lower():
                continue
            p = os.path.join(r, n)
            cands.append(p)
            try:
                cands += [os.path.join(p, c) for c in os.listdir(p) if "tsaheylu" in c.lower()]
            except OSError:
                pass
    return [d for d in _dedup(cands) if is_extractor_dir(d)]


def _ci_path(base, *parts):
    """base/parts..., matching each part case-insensitively when the exact name isn't there.
    Linux / macOS (case-sensitive) installs and Proton prefixes can differ in capitalisation from
    the Windows names the tools were written against; a mismatch must not read as 'not found'."""
    p = base
    for part in parts:
        exact = os.path.join(p, part)
        if os.path.exists(exact):
            p = exact
            continue
        try:
            match = next((n for n in os.listdir(p) if n.lower() == part.lower()), None)
        except OSError:
            return None
        if match is None:
            return None
        p = os.path.join(p, match)
    return p


def _pack_toc(folder):
    t = _ci_path(folder, *PACK_TOC)
    return t if t and os.path.isfile(t) else None


def game_packs(root):
    """[(pack, toc_path)] for an AFOP install root (<root>/<pack>/sdf/pc/data/sdf.sdftoc), base
    game first. A pack folder itself is accepted too. Names match case-insensitively."""
    if not root or not os.path.isdir(root):
        return []
    own = _pack_toc(root)
    if own:
        return [(os.path.basename(os.path.normpath(root)), own)]
    out = []
    try:
        names = os.listdir(root)
    except OSError:
        return []
    for n in names:
        sub_ = os.path.join(root, n)
        toc = _pack_toc(sub_) if os.path.isdir(sub_) else None
        if toc:
            out.append((n, toc))
    out.sort(key=lambda t: (t[0].lower() != BASE_PACK, t[0].lower()))
    return out


def resolve_game_dir(d):
    """The install root for whatever folder inside (or just above) the game the user picked:
    the root itself, a pack folder (rogue, dlc1), a folder inside a pack (sdf, sdf/pc/data), or
    the folder that contains the install (steamapps/common). '' if none of those fit."""
    if not d or not os.path.isdir(d):
        return ""
    cur = os.path.abspath(d)
    for _ in range(6):  # walk up from deep inside a pack: data -> pc -> sdf -> <pack> -> root
        packs = game_packs(cur)
        if packs:
            if _pack_toc(cur):  # a single pack folder: prefer its parent so DLC packs come too
                parent = os.path.dirname(cur)
                if len(game_packs(parent)) >= 1 and not _pack_toc(parent):
                    return parent
            return cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    try:  # one level down: the user picked the folder that holds the install
        for n in sorted(os.listdir(d)):
            c = os.path.join(d, n)
            if os.path.isdir(c) and game_packs(c) and not _pack_toc(c):
                return c
    except OSError:
        pass
    return ""


def is_game_dir(d):
    return bool(game_packs(d))


def resolve_extractor_dir(d):
    """The folder holding the extractor's reader for whatever the user picked: that folder, a
    sub-folder of it (tools/), or a folder containing it (the unzipped release wrapper)."""
    if not d or not os.path.isdir(d):
        return ""
    if is_extractor_dir(d):
        return d
    parent = os.path.dirname(os.path.abspath(d))
    if is_extractor_dir(parent):
        return parent
    try:
        for n in sorted(os.listdir(d)):
            c = os.path.join(d, n)
            if os.path.isdir(c) and is_extractor_dir(c):
                return c
    except OSError:
        pass
    return ""


def _steam_roots():
    if os.name == "nt":
        roots = [os.path.join(os.environ.get(v, ""), "Steam")
                 for v in ("ProgramFiles(x86)", "ProgramFiles")]
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.insert(0, winreg.QueryValueEx(k, "SteamPath")[0])
        except OSError:
            pass
        return roots
    if sys.platform == "darwin":
        return [_home("Library", "Application Support", "Steam")]
    return [_home(".local", "share", "Steam"), _home(".steam", "steam"), _home(".steam", "root"),
            _home(".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam")]


def _steam_libraries():
    libs = []
    for root in _steam_roots():
        if not root or not os.path.isdir(root):
            continue
        libs.append(root)
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        libs += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', text)]
    return _dedup(libs)


def _ubisoft_game_roots():
    rel = ("Ubisoft", "Ubisoft Game Launcher", "games")
    roots = []
    if os.name == "nt":
        roots.append(os.path.join(os.environ.get("ProgramFiles(x86)", ""), *rel))
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs") as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                        try:
                            roots.append(os.path.dirname(os.path.normpath(
                                winreg.QueryValueEx(sub, "InstallDir")[0])))
                        except OSError:
                            pass
        except OSError:
            pass
    else:  # Wine / Proton / Lutris / Heroic prefixes
        pfx = ["drive_c", "Program Files (x86)", *rel]
        roots += glob.glob(_home(".wine", *pfx))
        roots += glob.glob(_home("Games", "*", *pfx))
        for lib in _steam_libraries():
            roots += glob.glob(os.path.join(lib, "steamapps", "compatdata", "*", "pfx", *pfx))
    return roots


def find_game_dirs():
    """Every AFOP install found, best first: the configured folder, the extractor's own game
    folder, then Steam libraries, Ubisoft Connect (incl. Proton/Wine prefixes) and Epic."""
    cands = [resolve_game_dir(settings()["game_dir"])]
    for d in find_extractor_dirs():
        cands.append(resolve_game_dir(extractor_settings(d).get("afop_dir", "")))
    parents = [os.path.join(lib, "steamapps", "common") for lib in _steam_libraries()]
    parents += _ubisoft_game_roots()
    if os.name == "nt":
        parents.append(os.path.join(os.environ.get("ProgramFiles", ""), "Epic Games"))
    else:
        parents.append(_home("Games", "Heroic"))
    for par in parents:
        try:
            names = os.listdir(par) if par else []
        except OSError:
            continue
        # likely names first so the common case stops early; everything else is still checked
        names.sort(key=lambda n: not any(k in n.lower() for k in ("avatar", "pandora", "afop")))
        cands += [os.path.join(par, n) for n in names]
    out = [d for d in _dedup(cands) if d and is_game_dir(d)]
    return _dedup(out)


def current_game_dir():
    """The game folder: the saved one, else the first one found - which is then saved, so the
    (potentially slow) scan of every Steam library doesn't rerun on each status refresh."""
    saved = settings()["game_dir"]
    s = resolve_game_dir(saved)
    if s:
        if s != saved:
            update_settings(game_dir=s)
        return s
    found = find_game_dirs()
    if found:
        update_settings(game_dir=found[0])
        return found[0]
    return ""


def current_extractor_dir():
    found = find_extractor_dirs()
    return found[0] if found else ""


# ============================================================================ Oodle
class _CtypesOodle:
    """OodleLZ_Decompress from a native library (same call the extractor makes)."""

    def __init__(self, path):
        lib = ctypes.WinDLL(path) if os.name == "nt" else ctypes.CDLL(path)
        fn = lib.OodleLZ_Decompress
        fn.restype = ctypes.c_int64
        fn.argtypes = [ctypes.c_char_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int64,
                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                       ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_int64, ctypes.c_int]
        self._fn = fn
        self.label = "Oodle library: %s" % path

    def decompress(self, src, out_size):
        ob = ctypes.create_string_buffer(out_size)
        r = self._fn(src, len(src), ob, out_size, 1, 0, 0, None, 0, None, None, None, 0, 3)
        if r != out_size:
            raise ValueError("Oodle returned %d, expected %d" % (r, out_size))
        return ob.raw


class _OozOodle:
    """The open-source ooz decoder - Pandora Paint's downloaded copy, else a pip-installed pyooz.
    Decodes every Oodle LZ codec (Kraken / Mermaid / Selkie / Leviathan). ooz isn't hardened
    against malicious input; it only ever sees the user's own game archives."""

    _lock = threading.Lock()

    def __init__(self, folder=None):
        if folder is None:
            legacy = os.path.join(_legacy_deps_dir(), "ooz", OOZ_RELEASE["version"])
            folder = managed_ooz_dir() if is_ooz_dir(managed_ooz_dir()) or not is_ooz_dir(
                legacy) else legacy
        if is_ooz_dir(folder):
            mod = self._import_from(folder)
            self.label = "ooz %s (open-source Oodle decoder, downloaded)" % OOZ_RELEASE["version"]
        else:
            import ooz as mod  # noqa: PLC0415 - optional, pip install pyooz

            self.label = "ooz (open-source Oodle decoder, installed)"
        if not callable(getattr(mod, "decompress", None)):
            raise ImportError("the ooz module has no decompress()")
        self._ooz = mod

    @classmethod
    def _import_from(cls, folder):
        with cls._lock:
            prev = sys.modules.pop("ooz", None)
            saved = list(sys.path)
            try:
                sys.path.insert(0, folder)
                import ooz  # noqa: PLC0415

                if _realkey(os.path.dirname(ooz.__file__)) != _realkey(folder):
                    raise ImportError("picked up a different ooz: %s" % ooz.__file__)
                return ooz
            finally:
                sys.path[:] = saved
                if prev is not None:
                    sys.modules["ooz"] = prev

    def decompress(self, src, out_size):
        try:
            return self._ooz.decompress(bytes(src), out_size)
        except RuntimeError as e:  # ooz: "Could not decompress requested amount"
            raise ValueError("ooz: %s (%d bytes expected)" % (e, out_size)) from e


def is_ooz_dir(d):
    try:
        names = os.listdir(d) if d else ()
    except OSError:
        return False
    return any(n.startswith("ooz.") and n.endswith((".so", ".pyd")) for n in names)


def ooz_wheel_key():
    """The pyooz wheel tag for this machine, or None if there isn't one."""
    import platform

    mach = platform.machine().lower()
    if os.name == "nt":
        return {"amd64": "win_amd64", "x86_64": "win_amd64", "arm64": "win_arm64"}.get(mach)
    if sys.platform == "darwin":
        return "macosx_10_9_universal2"  # one fat binary for Apple Silicon + Intel
    if sys.platform.startswith("linux"):
        arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64",
                "arm64": "aarch64"}.get(mach)
        if arch is None:
            return None
        if platform.libc_ver()[0] != "glibc" and glob.glob("/lib/ld-musl-*"):
            return "musllinux_1_1_%s" % arch
        return "manylinux_2_17_{0}.manylinux2014_{0}".format(arch)
    return None


def _download(url, dest, size, sha256, progress=None, cancel=None, label="file"):
    """Stream url -> dest, verifying size + SHA-256; raises SourceError on any mismatch."""
    h = hashlib.sha256()
    got = 0
    import urllib.request  # here, not at module level: keeps ssl/socket off app startup

    req = urllib.request.Request(url, headers={"User-Agent": "PandoraPaint"})  # noqa: S310 - pinned https
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as out:  # noqa: S310
            total = int(r.headers.get("Content-Length") or size)
            while True:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
    except OSError as e:
        raise SourceError("Couldn't download the %s: %s" % (label, e)) from e
    if got != size or h.hexdigest() != sha256:
        raise SourceError("The downloaded %s didn't match the expected file (size %d, sha256 %s)."
                          " Nothing was installed." % (label, got, h.hexdigest()[:16]))


def download_ooz(progress=None, cancel=None, wheel_path=None):
    """Download and verify the pyooz wheel for this platform and unpack just the ooz extension into
    Pandora Paint's deps folder. Returns that folder. `wheel_path` uses a local .whl instead."""
    import platform
    import zipfile

    key = ooz_wheel_key()
    if key not in OOZ_RELEASE["wheels"]:
        raise SourceError("There's no prebuilt ooz decoder for this platform (%s %s)."
                          % (sys.platform, platform.machine()))
    url, sha, size = OOZ_RELEASE["wheels"][key]
    dest = managed_ooz_dir()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix="ooz-", dir=os.path.dirname(dest))
    try:
        whl = os.path.join(tmpdir, "pyooz.whl")
        if wheel_path:
            shutil.copyfile(wheel_path, whl)
            with open(whl, "rb") as f:
                h = hashlib.sha256(f.read()).hexdigest()
            if h != sha or os.path.getsize(whl) != size:
                raise SourceError("That wheel isn't the expected pyooz %s %s build."
                                  % (OOZ_RELEASE["version"], key))
        else:
            _download(url, whl, size, sha, progress, cancel, label="ooz decoder")
        stage = os.path.join(tmpdir, "stage")
        os.makedirs(stage)
        with zipfile.ZipFile(whl) as z:
            for info in z.infolist():
                name = info.filename
                parts = name.split("/")
                keep = (len(parts) == 1 and name.startswith("ooz.")) or (
                    parts[0] == "pyooz.libs" and len(parts) == 2 and parts[1])
                if not keep:
                    continue
                out = os.path.join(stage, *parts)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(info) as src, open(out, "wb") as f:
                    shutil.copyfileobj(src, f)
        if not is_ooz_dir(stage):
            raise SourceError("The ooz download had no decoder module in it.")
        with open(os.path.join(stage, "NOTICE.txt"), "w", encoding="utf-8") as f:
            f.write("ooz (pyooz %s) - open-source Oodle decompressor, GPL-3.0-or-later.\n"
                    "Downloaded by Pandora Paint from %s\nSource: %s\n"
                    % (OOZ_RELEASE["version"], OOZ_RELEASE["project"], OOZ_RELEASE["source"]))
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.replace(stage, dest)
        log.info("ooz %s (%s) installed -> %s", OOZ_RELEASE["version"], key, dest)
        return dest
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def needs_ooz(game_dir=None, extractor_dir=None):
    """True when no Oodle decompressor is usable here yet (so the ooz download is what's needed)."""
    try:
        load_oodle(game_dir, extractor_dir)
        return False
    except SourceError:
        return True


def _oodle_library_candidates(game_dir, extractor_dir):
    s = settings()
    cands = [s["oodle_path"]]
    if extractor_dir:
        cands.append(extractor_settings(extractor_dir).get("oodle_dll", ""))
    pat = "oo2core*_win64.dll" if os.name == "nt" else (
        "liboo2core*.dylib" if sys.platform == "darwin" else "liboo2core*.so*")
    if game_dir:
        cands += glob.glob(os.path.join(game_dir, pat)) + glob.glob(os.path.join(game_dir, "*", pat))
    if extractor_dir:
        cands += glob.glob(os.path.join(extractor_dir, pat))
        cands += glob.glob(os.path.join(extractor_dir, "tools", pat))
    return [c for c in _dedup(cands) if os.path.isfile(c)]


def load_oodle(game_dir=None, extractor_dir=None):
    """A decompressor with .decompress(src, out_size) and .label, or SourceError explaining why
    none could be loaded."""
    game_dir = game_dir if game_dir is not None else current_game_dir()
    extractor_dir = extractor_dir if extractor_dir is not None else current_extractor_dir()
    errors = []
    for path in _oodle_library_candidates(game_dir, extractor_dir):
        if os.name != "nt" and path.lower().endswith(".dll"):
            errors.append("%s is a Windows DLL" % os.path.basename(path))
            continue
        try:
            return _CtypesOodle(path)
        except (OSError, AttributeError) as e:
            errors.append("%s: %s" % (os.path.basename(path), e))
    try:
        return _OozOodle()
    except (ImportError, OSError) as e:
        if is_ooz_dir(managed_ooz_dir()):
            errors.append("downloaded ooz: %s" % e)
    if os.name == "nt":
        hint = ("The game's oo2core_9_win64.dll was not found. Set the game folder, or let "
                "Fetch now / `game_source.py setup` download the open-source decoder (ooz).")
    else:
        hint = ("The game's Oodle DLL is Windows-only: Fetch now (or `game_source.py setup`) "
                "downloads the open-source decoder (ooz) automatically.")
    if errors:
        hint += " (" + "; ".join(errors) + ")"
    raise SourceError(hint)


# ============================================================================ reader modules
class Reader:
    """Tsaheylu Extractor's sdf_toc / sdf_reader, imported in isolation from an extractor
    folder."""

    _cache = {}
    _lock = threading.Lock()

    def __init__(self, folder, toc, reader):
        self.folder, self.toc, self.reader = folder, toc, reader

    @classmethod
    def load(cls, folder):
        if not is_extractor_dir(folder):
            raise SourceError("No Tsaheylu Extractor reader found in %s" % folder)
        key = _realkey(folder)
        with cls._lock:
            if key in cls._cache:
                return cls._cache[key]
            names = ("frozen_paths", "sdf_toc", "sdf_reader")
            saved_mods = {n: sys.modules.get(n) for n in names}
            saved_path = list(sys.path)
            try:
                # sdf_reader asks frozen_paths where "the tool" lives and imports sdf_toc from
                # there. Inside a frozen Pandora Paint the real frozen_paths would answer "next to
                # PandoraPaint.exe", so give it a stub that points at the extractor folder.
                fp = types.ModuleType("frozen_paths")
                fp.IS_FROZEN, fp.TOOL_DIR = False, folder
                sys.modules["frozen_paths"] = fp
                toc = cls._import("sdf_toc", folder)
                sys.modules["sdf_toc"] = toc
                rdr = cls._import("sdf_reader", folder)
                for attr in ("SdfArchive", "Oodle", "toc_key"):
                    if not hasattr(rdr, attr):
                        raise SourceError(
                            "This Tsaheylu Extractor version's reader isn't supported "
                            "(sdf_reader.%s missing)." % attr)
            except SourceError:
                raise
            except Exception as e:  # noqa: BLE001
                log.exception("loading the extractor reader from %s failed", folder)
                raise SourceError("Couldn't load the extractor's archive reader: %s" % e) from e
            finally:
                # sdf_reader puts the extractor folder on sys.path; take it back off so the
                # extractor's own theme.py etc. can never shadow Pandora Paint's modules
                sys.path[:] = saved_path
                for n, m in saved_mods.items():
                    if m is None:
                        sys.modules.pop(n, None)
                    else:
                        sys.modules[n] = m
            r = cls(folder, toc, rdr)
            cls._cache[key] = r
            return r

    @staticmethod
    def _import(name, folder):
        spec = importlib.util.spec_from_file_location(
            "tsaheylu_" + name, os.path.join(folder, name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        # registered under a namespaced name (dataclasses look their module up in sys.modules)
        sys.modules[spec.name] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop(spec.name, None)
            raise
        return mod

    def open_archive(self, toc_path, oodle):
        """An SdfArchive that decompresses with `oodle` (ours) instead of loading the DLL."""
        rdr = self.reader
        with Reader._lock:
            orig = rdr.Oodle
            rdr.Oodle = lambda _path: oodle
            try:
                arc = rdr.SdfArchive(toc_path, None, cache_dir=os.path.join(cache_dir(), ".reader"))
            finally:
                rdr.Oodle = orig
        _case_insensitive_blobs(arc)
        return arc

    def make_asset(self, name, dds_index, slices):
        t = self.toc
        return t.Asset(name=name, hash=0, dds_index=dds_index, unk=0, data_slices=[
            t.DataSlice(decompressed_size=s[0], compressed_size=s[1], is_compressed=bool(s[2]),
                        is_oodle=bool(s[3]), is_encrypted=bool(s[4]), offset=s[5], index=s[6],
                        page_sizes=s[7])
            for s in slices])


def _case_insensitive_blobs(arc):
    """The reader names data files 'sdf-A-0000.sdfdata' (its Windows spelling) and only matches
    case-insensitively for localised files. On a case-sensitive filesystem a differently
    capitalised install would make every extraction fail although the data is there, so fall
    back to a case-insensitive lookup in the archive's folder."""
    orig = getattr(arc, "_blob", None)
    if orig is None:
        return
    listing = {}

    def _blob(idx):
        try:
            return orig(idx)
        except FileNotFoundError:
            if not listing:
                try:
                    listing.update({n.lower(): n for n in os.listdir(arc.data_dir)})
                except OSError:
                    raise
            letter = chr(ord("a") + idx // 1000)
            want = "sdf-%s-%04d" % (letter, idx)
            hit = listing.get(want + ".sdfdata")
            if hit is None:  # localised series: sdf-c-2006-<locale>.sdfdata, en-us preferred
                loc = sorted(n for n in listing if n.startswith(want + "-") and n.endswith(".sdfdata"))
                hit = next((listing[n] for n in loc if n.endswith("-en-us.sdfdata")),
                           listing[loc[0]] if loc else None)
            if hit is None:
                raise
            return os.path.join(arc.data_dir, hit)

    arc._blob = _blob


class _NoOodle:
    label = "none"

    def decompress(self, src, out_size):
        raise SourceError("No Oodle decompressor is available")


# ============================================================================ download
def download_extractor(progress=None, cancel=None, archive_path=None):
    """Download the pinned Tsaheylu Extractor release, verify it, and keep only its archive-reader
    modules (+ licence) in Pandora Paint's deps folder. Returns that folder.
    progress(done_bytes, total_bytes). `archive_path` uses an already-downloaded .7z instead."""
    rel = EXTRACTOR_RELEASE
    dest = managed_extractor_dir()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix="tsaheylu-", dir=os.path.dirname(dest))
    try:
        arc = archive_path or os.path.join(tmpdir, "extractor.7z")
        h = hashlib.sha256()
        if archive_path:
            with open(arc, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            size = os.path.getsize(arc)
        else:
            # _download verifies size + hash itself; the re-hash below is a cheap second check
            _download(rel["url"], arc, rel["size"], rel["sha256"], progress, cancel,
                      label="extractor")
            with open(arc, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            size = os.path.getsize(arc)
        if size != rel["size"] or h.hexdigest() != rel["sha256"]:
            raise SourceError(
                "The downloaded extractor didn't match the expected release (size %d, sha256 %s)."
                " Nothing was installed." % (size, h.hexdigest()[:16]))
        try:
            import py7zr
        except ImportError as e:
            raise SourceError("Extracting the download needs the py7zr package "
                              "(python -m pip install py7zr).") from e
        with py7zr.SevenZipFile(arc, "r") as z:
            targets = [n for n in z.getnames()
                       if n.count("/") <= 1 and n.rsplit("/", 1)[-1] in READER_FILES]
            if not any(t.endswith("sdf_reader.py") for t in targets):
                raise SourceError("The release archive has no sdf_reader.py - unsupported layout.")
            z.extract(path=os.path.join(tmpdir, "x"), targets=targets)
        stage = os.path.join(tmpdir, "stage")
        os.makedirs(stage)
        for t in targets:
            shutil.copy2(os.path.join(tmpdir, "x", *t.split("/")), stage)
        with open(os.path.join(stage, "LICENSE-Tsaheylu-Extractor.txt"), "w", encoding="utf-8") as f:
            f.write(EXTRACTOR_LICENSE)
        with open(os.path.join(stage, "source.json"), "w", encoding="utf-8") as f:
            json.dump({"version": rel["version"], "url": rel["url"], "sha256": rel["sha256"]}, f,
                      indent=2)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.replace(stage, dest)
        Reader._cache.pop(_realkey(dest), None)
        log.info("Tsaheylu Extractor %s reader installed -> %s", rel["version"], dest)
        return dest
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ============================================================================ archive index
def toc_id(toc_path):
    st = os.stat(toc_path)
    return "%d:%d" % (st.st_size, st.st_mtime_ns)


def _index_path(pack, toc_path):
    tag = hashlib.sha256(_realkey(toc_path).encode("utf-8")).hexdigest()[:12]
    return os.path.join(cache_dir(), ".index", "%s-%s.json" % (re.sub(r"\W", "_", pack), tag))


def _keep_in_index(name):
    low = name.lower()
    ext = os.path.splitext(low)[1]
    return ext in _INDEX_EXT and (ext in (".blueitemtype", ".rejuice")
                                  or any(h in low for h in _INDEX_HINTS))


def load_index(reader, pack, toc_path, progress=None, cancel=None):
    """{name: (dds_index, slices)} for the assets Pandora Paint might use from one pack, plus the
    pack's texture-header block. Rebuilt (slow: full archive decrypt + parse) only when the game's
    sdf.sdftoc changed; otherwise read back from the cache folder."""
    ident = toc_id(toc_path)
    ipath = _index_path(pack, toc_path)
    try:
        with open(ipath, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") == INDEX_VERSION and data.get("toc_id") == ident:
            with open(ipath[:-5] + ".dds", "rb") as f:
                return data["assets"], f.read()
    except (OSError, ValueError, KeyError):
        pass
    log.info("indexing %s (%s) - the game changed or this is the first run", pack, toc_path)
    arc = reader.open_archive(toc_path, _NoOodle())

    def _p(phase):
        def cb(done, total, sample=None):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            if progress:
                progress(phase, done, total)
        return cb

    arc.load(progress=_p("Decrypting %s archive table" % pack),
             parse_progress=_p("Reading %s archive table" % pack))
    out = {}
    for a in arc.assets:
        if not _keep_in_index(a.name):
            continue
        out[a.name] = [a.dds_index, [[s.decompressed_size, s.compressed_size, int(s.is_compressed),
                                      int(s.is_oodle), int(s.is_encrypted), s.offset, s.index,
                                      s.page_sizes] for s in a.data_slices]]
    os.makedirs(os.path.dirname(ipath), exist_ok=True)
    assets.atomic_write(ipath[:-5] + ".dds", bytes(arc.dds_block))
    assets.atomic_write(ipath, json.dumps({"version": INDEX_VERSION, "toc_id": ident,
                                           "toc": toc_path, "pack": pack, "assets": out}))
    log.info("indexed %s: kept %d of %d assets", pack, len(out), len(arc.assets))
    return out, bytes(arc.dds_block)


# ============================================================================ what to fetch
def safe_relpath(name):
    """Archive name -> relative path inside the cache, refusing anything that could escape it."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or re.match(r"^[A-Za-z]:", parts[0]):
        raise ValueError("unsafe archive path: %r" % name)
    if os.name == "nt":
        parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", p).rstrip(" .") or "_" for p in parts]
    return os.path.join(*parts)


_NAVI_MESH_DIRS = ("/player/head/", "/player/body/", "/player/hair/")


def select_assets(names, root):
    """Everything Pandora Paint can use, as archive names -> reason:
      * whatever the normal Ikran / Na'vi / camo resolvers pick from a full export (run over the
        game's own file list, so the defaults always come out exactly as in Manual use);
      * every alternative a panel's file picker could be pointed at: all banshee meshes,
        textures and pattern files, every player head / body / hair / kuru mesh, every Na'vi
        texture the classifiers recognise in the player tree (plus the rnf default skin and the
        detail-normal library), the decor extras, both camo palette files and all colour
        items (.blueitemtype)."""
    vpath = {}
    for n in names:
        try:
            vpath[os.path.join(root, safe_relpath(n))] = n
        except ValueError:
            continue
    files = list(vpath)
    picked = {}
    ik_slots, ik_models = assets.scan_folder(None, files=files)
    for p in list(ik_slots.values()) + list(ik_models):
        picked[vpath[p]] = "ikran"
    nv = assets.scan_navi_folder(root, files=files)
    for p in (nv.get("slots") or {}).values():
        if p in vpath:
            picked[vpath[p]] = "navi"
    for p, n in vpath.items():
        low = n.lower()
        base = os.path.basename(low)
        stem, ext = os.path.splitext(base)
        if base in CAMO_NAMES:
            picked[n] = "camo"
        elif ext == ".blueitemtype":
            picked.setdefault(n, "item")
        elif ext in IKRAN_EXT and ("banshee" in low or assets.classify(base)):
            picked.setdefault(n, "ikran")
        elif ext == ".mmb" and any(d in "/" + low for d in _NAVI_MESH_DIRS):
            picked.setdefault(n, "navi")
        elif ext in assets.NAVI_TEX_EXT and assets._classify_texture(stem) \
                and assets._nav_path_pref(p) == 0:
            picked.setdefault(n, "navi")
    return picked


# ============================================================================ fetch
def _read_manifest(root):
    try:
        with open(os.path.join(root, MANIFEST_NAME), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def cache_is_current(root=None, game_dir=None):
    """True when the cache was filled from exactly the game data installed now (stat only)."""
    root = root or cache_dir()
    m = _read_manifest(root)
    packs = game_packs(game_dir if game_dir is not None else current_game_dir())
    if not m or not packs:
        return False
    try:
        return (m.get("version") == MANIFEST_VERSION
                and m.get("packs") == {p: toc_id(t) for p, t in packs} and bool(m.get("files")))
    except OSError:
        return False


class Plan:
    """Everything a fetch needs, resolved up front so problems surface before any work."""

    def __init__(self, game_dir, packs, extractor_dir, reader, oodle):
        self.game_dir, self.packs = game_dir, packs
        self.extractor_dir, self.reader, self.oodle = extractor_dir, reader, oodle


def resolve(need_oodle=True):
    game = current_game_dir()
    if not game:
        raise SourceError("Couldn't find Avatar: Frontiers of Pandora. Set the game folder "
                          "(the one containing rogue/sdf/pc/data/sdf.sdftoc).")
    ext = current_extractor_dir()
    if not ext:
        raise SourceError("Pandora Paint reads the game with Tsaheylu Extractor's archive reader. "
                          "Choose your extractor folder, or click Download.")
    reader = Reader.load(ext)
    oodle = load_oodle(game, ext) if need_oodle else _NoOodle()
    return Plan(game, game_packs(game), ext, reader, oodle)


def fetch(progress=None, cancel=None, force=False, workers=4):
    """Bring the cache up to date with the installed game. progress(phase, done, total).
    Returns a summary dict. Files the cache no longer needs (that it created) are removed."""
    plan = resolve()
    root = cache_dir()
    os.makedirs(root, exist_ok=True)

    entries, archives, headers = {}, {}, {}
    for pack, toc in plan.packs:
        idx, dds = load_index(plan.reader, pack, toc, progress, cancel)
        headers[pack] = dds
        for name, ent in idx.items():
            entries.setdefault(name, (pack, toc, ent))  # base game wins over DLC duplicates
    wanted = select_assets(entries, root)
    if progress:
        progress("Selecting files", 1, 1)

    prev = _read_manifest(root)
    old = prev.get("files", {}) if not force and prev.get("version") == MANIFEST_VERSION else {}
    ids = {p: toc_id(t) for p, t in plan.packs}
    todo, files = [], {}
    for name in sorted(wanted):
        pack, toc, ent = entries[name]
        rel = safe_relpath(name)
        entry = [pack, ids[pack], name]
        if old.get(rel) == entry and os.path.isfile(os.path.join(root, rel)):
            files[rel] = entry
            continue
        todo.append((rel, name, pack, toc, ent, entry))

    def _archive(pack, toc):
        if pack not in archives:
            arc = plan.reader.open_archive(toc, plan.oodle)
            arc.dds_block = headers[pack]  # extract() only needs the header table, not the TOC
            archives[pack] = arc
        return archives[pack]

    for pack, toc in plan.packs:
        _archive(pack, toc)
    errors, done = [], [0]
    lock = threading.Lock()

    def _one(job):
        rel, name, pack, toc, ent, entry = job
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        arc = archives[pack]
        data = arc.extract(plan.reader.make_asset(name, ent[0], ent[1]))
        assets.atomic_write(os.path.join(root, rel), data)  # the exact game file, no conversion
        with lock:
            files[rel] = entry
            done[0] += 1
            if progress:
                progress("Extracting from the game", done[0], len(todo))

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = {pool.submit(_one, j): j for j in todo}
        for fut in concurrent.futures.as_completed(futs):
            try:
                fut.result()
            except Cancelled:
                for f in futs:
                    f.cancel()
                raise
            except Exception as e:  # noqa: BLE001 - keep going, report at the end
                rel = futs[fut][0]
                log.warning("couldn't extract %s: %s", rel, e)
                errors.append("%s: %s" % (rel, e))

    for rel in set(prev.get("files", {})) - set(files):
        try:  # only ever delete files this cache created
            os.remove(os.path.join(root, rel))
        except OSError:
            pass
    assets.atomic_write(os.path.join(root, MANIFEST_NAME), json.dumps(
        {"version": MANIFEST_VERSION, "game_dir": plan.game_dir, "packs": ids, "extractor": plan.extractor_dir,
         "files": files}, indent=1))
    counts = {}
    for why in wanted.values():
        counts[why] = counts.get(why, 0) + 1
    summary = {"root": root, "extracted": len(todo) - len(errors), "kept": len(files),
               "counts": counts, "errors": errors, "oodle": plan.oodle.label,
               "game_dir": plan.game_dir}
    log.info("game fetch: %s", {k: v for k, v in summary.items() if k != "errors"})
    return summary


def clear_cache():
    """Delete the files the cache fetched (and its index) - never anything else, because the cache
    folder may be one the user also keeps their own assets in. Emptied folders are pruned."""
    root = cache_dir()
    files = _read_manifest(root).get("files", {})
    for rel in files:
        p = os.path.join(root, rel)
        try:
            os.remove(p)
        except OSError:
            continue
        d = os.path.dirname(p)
        while _realkey(d) != _realkey(root):
            try:
                os.rmdir(d)  # only succeeds on an empty folder
            except OSError:
                break
            d = os.path.dirname(d)
    shutil.rmtree(os.path.join(root, ".index"), ignore_errors=True)
    shutil.rmtree(os.path.join(root, ".reader"), ignore_errors=True)
    try:
        os.remove(os.path.join(root, MANIFEST_NAME))
    except OSError:
        pass


def status():
    """Human-readable state of every piece fetching depends on."""
    game = current_game_dir()
    ext = current_extractor_dir()
    out = {"game_dir": game, "packs": [p for p, _t in game_packs(game)],
           "extractor_dir": ext, "reader": "", "oodle": "", "cache_dir": cache_dir(),
           "cache_current": False, "ready": False, "problems": []}
    if not game:
        out["problems"].append("game not found")
    if ext:
        try:
            Reader.load(ext)
            src = os.path.join(ext, "source.json")
            out["reader"] = "Tsaheylu Extractor" + (
                " %s (downloaded)" % EXTRACTOR_RELEASE["version"] if os.path.isfile(src) else "")
        except SourceError as e:
            out["problems"].append(str(e))
    else:
        out["problems"].append("extractor reader not found")
    try:
        out["oodle"] = load_oodle(game, ext).label
    except SourceError as e:
        out["problems"].append(str(e))
    out["cache_current"] = cache_is_current(game_dir=game)
    out["ready"] = not out["problems"]
    return out


# ============================================================================ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="game_source", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status", help="show what Automatic mode would use")
    st.add_argument("--json", action="store_true")
    fe = sub.add_parser("fetch", help="update the cache from the installed game")
    fe.add_argument("--force", action="store_true", help="re-extract every file")
    sub.add_parser("download-extractor", help="download Tsaheylu Extractor's reader")
    sub.add_parser("download-decoder", help="download the open-source Oodle decoder (ooz)")
    sub.add_parser("setup", help="download whatever Automatic mode is still missing")
    sub.add_parser("check-decoder", help="exit 0 if an Oodle decompressor loads on this machine")
    a = ap.parse_args(argv)

    def prog(phase, done, total):
        print("\r%-40s %d/%d" % (phase[:40], done, total), end="", file=sys.stderr, flush=True)

    try:
        if a.cmd == "status":
            s = status()
            print(json.dumps(s, indent=2) if a.json else "\n".join(
                "%-14s %s" % (k, v) for k, v in s.items()))
            return 0 if s["ready"] else 1
        if a.cmd == "download-extractor":
            print(download_extractor(progress=lambda d, t: prog("Downloading", d >> 20, t >> 20)))
            return 0
        if a.cmd == "download-decoder":
            print(download_ooz(progress=lambda d, t: prog("Downloading", d >> 10, t >> 10)))
            return 0
        if a.cmd == "check-decoder":
            print(load_oodle(game_dir="", extractor_dir="").label)
            return 0
        if a.cmd == "setup":
            if not current_extractor_dir():
                print(download_extractor(
                    progress=lambda d, t: prog("Downloading extractor", d >> 20, t >> 20)))
            if needs_ooz():
                print(download_ooz(
                    progress=lambda d, t: prog("Downloading decoder", d >> 10, t >> 10)))
            s = status()
            print(file=sys.stderr)
            print("ready" if s["ready"] else "still missing: " + "; ".join(s["problems"]))
            return 0 if s["ready"] else 1
        s = fetch(progress=prog, force=a.force)
        print(file=sys.stderr)
        print(json.dumps(s, indent=2))
        return 0 if not s["errors"] else 2
    except SourceError as e:
        print("error:", e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
