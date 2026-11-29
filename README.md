# Pandora Paint
<img width="300" height="300" alt="pandora-paint-1024" src="https://github.com/user-attachments/assets/406a2c5c-5425-4b89-a238-bbcc35cac025" />

**A recolouring studio and item reference browser for *Avatar: Frontiers of Pandora* (Snowdrop engine) assets.**

Pandora Paint loads the game's Na'vi, Ikran, weapon and gear assets, lets you recolour and re-pattern them against a live, shader-accurate 3D preview, and ships with a searchable Item Wiki built from the game's own customization data. It works on files from **your own copy of the game** — fetched straight from your install, or extracted by you — and no game code or assets are distributed with it.

> ⚠️ **Unofficial fan project.** Not affiliated with, endorsed by, or supported by Ubisoft, Massive Entertainment, Lightstorm, or Disney. *Avatar: Frontiers of Pandora* and all related assets are the property of their respective owners. This tool only reads files from **your own** legally owned copy of the game.

---

## Table of contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
  - [Windows](#windows)
  - [macOS](#macos)
  - [Linux](#linux)
  - [From source (any OS)](#from-source-any-os)
- [First run: getting the game files](#first-run-getting-the-game-files)
- [Using Pandora Paint](#using-pandora-paint)
- [Where things are stored](#where-things-are-stored)
- [Building from source](#building-from-source)
- [Supported formats](#supported-formats)
- [Troubleshooting](#troubleshooting)
- [Project layout](#project-layout)
- [Credits](#credits)

---

## Features

### Game asset fetching
- **Quick Setup** fetches every file Pandora Paint can use straight from your installed game (Steam, Ubisoft Connect, Epic, or a Proton/Wine prefix) using [Tsaheylu Extractor](https://github.com/JasperZebra/Tsaheylu_Extractor)'s archive reader — no manual extraction needed.
- Fetched files are kept up to date automatically after game patches, and slot straight into the normal asset-folder workflow (every path stays editable).
- Prefer your own extracted files? Skip it and point the asset panels at them as before.

### Na'vi character recolouring
- Live GPU preview of the player Na'vi (head, body, hair, neural queue / *kuru*).
- Independent control of **skin**, **hair** (3-colour root → mid → tip gradient plus scalp cap), **eyes** (inner/outer iris, left and right independently), and **warpaint**.
- Shader-accurate colour maths ported line-for-line from the game's `px_character` / `px_eye` / `px_hair` shaders, so the preview matches in-game rendering.
- Hair rendered with authored strand tangents (sheen), alpha-blended lashes, and proper scalp-cap blending.

### Ikran (banshee) recolouring
- Recolour and re-pattern the banshee mount (head and body atlases), plus its gear.
- Pattern/coat controls with a live preview on the real mesh.

### Gear & camo
- Edit **Gear Camo** and **Gear Colour** palettes (`.rejuice`) in place.
- Per-region camo composition using the game's triplanar camo shader.

### Item Wiki
- Built-in, read-only reference browser for AFoP customization items: **Ikran**, **Na'vi**, **Weapons**, **Gear Camo**, and **Gear Colours**.
- Per-category tables with UI names, colour swatches, source `.blueitemtype` paths, base colours, and UIDs.
- **Export the entire wiki** as a `.zip` of CSV files (one per category sub-tab) from *Settings → Item Wiki*.

### Real-time 3D viewer
- Single shared **ModernGL** context (OpenGL 3.3 core).
- **SSAA** supersampling (the AA that actually cleans up alpha-tested hair/membrane cutouts), optional **FXAA**, and anisotropic texture filtering.
- **ACES** tonemapping, base + detail normal mapping, hair sheen, and alpha-discard cutouts.
- Adjustable display pose (e.g. the Na'vi tail curl).

### Presets, export & workflow
- **Save / Load** named presets per tab (Ikran and Na'vi).
- Export colour patterns (`.mcolorpattern`) and pattern controls (`.mpatterncontrol`).
- **Bake and export recoloured textures** per region.
- Remembers your asset folders and per-slot file overrides; configurable export folder with optional `blue/…` path replication.
- Dark UI with a customizable accent colour; frameless window that resizes from any edge.

---

## Requirements

- **Windows 10 or 11** (64-bit), **macOS 14 Sonoma** or newer, or a **64-bit Linux** with glibc 2.39+ (Ubuntu 24.04, Fedora 40, Arch/CachyOS or newer) for the pre-built downloads. Older systems can run from source.
- A GPU/driver with **OpenGL 3.3** or newer (Mesa on Linux, vendor drivers on Windows; every Mac that runs macOS 14).
- *Avatar: Frontiers of Pandora* installed (to fetch files automatically), **or** your own extracted asset files.
- An internet connection the first time you fetch (to download the extractor's archive reader, ~150 MB once, plus a small decoder on Linux/macOS).

The pre-built releases for **Windows, macOS and Linux** are self-contained and need **no Python install**. Running from source needs **Python 3.10+** and the packages in `requirements.txt` (`PyQt6`, `moderngl`, `numpy`, `Pillow`, `py7zr`).

Developed and tested on CachyOS / Arch Linux (Wayland, AMD RX 9070 XT / Mesa) and Windows 10/11.

---

## Installation

Download your build from the [**latest release**](https://github.com/SaintBaron/PandoraPaint/releases/latest). Every update gets a new version number (v1.1, v1.2, …); older versions stay on the [Releases](https://github.com/SaintBaron/PandoraPaint/releases) page. Nothing needs installing: each download is the complete app.

To check a download wasn't corrupted, put `SHA256SUMS.txt` from the same release next to it and run (in the download folder):

| OS | Command | Good result |
|---|---|---|
| Linux | `sha256sum -c --ignore-missing SHA256SUMS.txt` | `…: OK` |
| macOS | `shasum -a 256 -c --ignore-missing SHA256SUMS.txt` | `…: OK` |
| Windows (PowerShell) | `(Get-FileHash PandoraPaint-windows-x64.zip).Hash` | matches the line in `SHA256SUMS.txt` (case doesn't matter) |

### Windows

1. Download **`PandoraPaint-windows-x64.zip`**.
2. Right-click it → **Extract All…** — you'll get a **`PandoraPaint`** folder. (Running it from inside the zip without extracting won't work.)
3. Run **`PandoraPaint.exe`** inside that folder.

The first launch may show a **"Windows protected your PC"** SmartScreen prompt because the app is unsigned: click **More info → Run anyway**. Keep the `PandoraPaint` folder intact — the exe loads its resources from the `_internal` folder beside it — and make shortcuts to the exe rather than moving it out.

### macOS

1. Download **`PandoraPaint-macos-arm64.zip`** for Apple Silicon (M1 and later) or **`PandoraPaint-macos-x64.zip`** for Intel Macs. Not sure which? **Apple menu → About This Mac**: "Chip: Apple M…" means Apple Silicon, "Processor: Intel" means Intel.
2. Double-click the zip to unzip it (Safari may already have), and drag **`PandoraPaint.app`** into **Applications**.
3. Open it. The app isn't notarised by Apple, so the first launch is blocked with a warning — click **Done** (not Move to Trash), then:
   - **macOS 15 Sequoia and later:** open **System Settings → Privacy & Security**, scroll down to the message about PandoraPaint, click **Open Anyway**, and confirm with your password.
   - **macOS 14 Sonoma:** right-click (Control-click) the app → **Open** → **Open**.

   After that it opens normally. If macOS instead says the app **"is damaged and can't be opened"**, the download's quarantine flag is the cause; clear it with:
   ```bash
   xattr -dr com.apple.quarantine /Applications/PandoraPaint.app
   ```

### Linux

1. Download **`PandoraPaint-linux-x64.tar.gz`** and extract it:
   ```bash
   tar -xzf PandoraPaint-linux-x64.tar.gz
   ```
2. Run it:
   ```bash
   ./PandoraPaint/PandoraPaint
   ```
   (or double-click `PandoraPaint` inside the folder, if your file manager runs programs). Keep the folder together — the app loads its resources from `_internal` beside it.

The build is x64 only and needs glibc 2.39 or newer (Ubuntu 24.04+, Fedora 40+, Arch/CachyOS and similar); `ldd --version` shows yours on its first line. On older distros or ARM, run from source instead. If it fails with a Qt **xcb** plugin error, see [Troubleshooting](#troubleshooting).

### From source (any OS)

```bash
git clone https://github.com/SaintBaron/PandoraPaint.git
cd PandoraPaint
python -m venv venv
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install -r requirements.txt
venv/bin/python app.py
```

This needs [git](https://git-scm.com/) and Python 3.10+; without git, use **Code → Download ZIP** on GitHub and `cd` into the unzipped folder instead. Calling the venv's Python directly works in any shell (bash, zsh, fish) — no activation step needed.

On **Windows** (PowerShell), the python.org installer provides `py`:

```powershell
py -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe app.py
```

> Wayland users: PyQt6 auto-detects the platform. If you hit a platform-plugin error, force X11 with `env QT_QPA_PLATFORM=xcb venv/bin/python app.py`.

---

## First run: getting the game files

On first launch, **Quick Setup** asks whether you have [Tsaheylu Extractor](https://github.com/JasperZebra/Tsaheylu_Extractor) (Pandora Paint uses its archive reader to read the game):

| Choice | What happens |
|---|---|
| **Yes - I have Tsaheylu Extractor** | Choose the folder you extracted it to (the folder above or below it works too). Nothing is downloaded. |
| **No - download it for me** (default) | Downloads the extractor's official release (~150 MB, checked against a pinned fingerprint) and keeps only its archive reader (three small Python files, about 60 KB). |
| **No thanks - I'll set my asset folders myself** | Nothing is downloaded or fetched — point the asset panels at your own extracted files (see below). You can fetch later from **Settings → Game Assets**. |

With either of the first two, press **Save** and a progress window shows Pandora Paint:

1. finding your game install (Steam, Ubisoft Connect, Epic, or a Proton/Wine prefix — or the folder you chose; any folder inside the install works);
2. copying **every game file it can use** — the exact game bytes, laid out like an extractor export — into the **cache folder**;
3. setting that folder as the **Ikran / Na'vi / Camo asset folder** in Settings.

From there it's the usual workflow, and any folder or file in those panels can still be changed by hand. Afterwards:

- **Updates are automatic.** Each launch checks the game; after a patch, changed files are fetched again. Panels still pointing at the cache pick up the changes; anything you changed by hand is left alone.
- **Settings → Game Assets** has **Fetch now**, **Re-extract all**, **Clear cache** (removes only fetched files) and the game / extractor / cache folder pickers.
- **Oodle** (the game's compression) is handled for you: Windows uses the game's own DLL; on Linux and macOS, where that DLL can't load, setup quietly downloads [ooz](https://github.com/zao/pyooz), an open-source Oodle decoder (GPL-3, from PyPI, never bundled). Power users can set `source.oodle_path` in `config.json` to a native `liboo2core` instead.
- The same pipeline runs from a terminal — `python game_source.py status | setup | fetch | check-decoder | download-extractor | download-decoder`, or `PandoraPaint --game-source <command>` in a built app.

**Using your own extracted files instead:** in Settings, point each asset panel at your extracted folder:
- **Ikran Assets** — the banshee meshes/textures.
- **Na'vi Assets** — the player head/body/hair/kuru meshes and textures.
- **Camo / Colour** — the `gearcamo_colorpalettes.rejuice` / `gearcolorpalettes_vanity.rejuice` palettes.

---

## Using Pandora Paint

1. Switch to the **Na'vi** or **Ikran** tab, pick colours/patterns, and watch the live preview update.
2. **Save** a preset, or **export** the recoloured textures / colour pattern when you're happy.
3. Browse the **Item Wiki** tab for a reference of every customization item, or export it to CSV from *Settings → Item Wiki*.

Pandora Paint never modifies your game files — it reads them and writes new output to your chosen export folder.

---

## Where things are stored

| | Settings (`config.json`) | Fetched game files & downloads |
|---|---|---|
| **Windows** | `%APPDATA%\PandoraPaint` | `%LOCALAPPDATA%\PandoraPaint` (`Game Assets`, `deps`) |
| **macOS** | `~/Library/Application Support/PandoraPaint` | same folder (`Game Assets`, `deps`) |
| **Linux** | `~/.config/PandoraPaint` (`$XDG_CONFIG_HOME`) | `~/.local/share/PandoraPaint` (`$XDG_DATA_HOME`) |

The cache folder (`Game Assets`) can be moved in Quick Setup or *Settings → Game Assets*; it may be a folder you already keep assets in — Pandora Paint only ever manages the files it fetched. `PANDORAPAINT_CONFIG_DIR` and `PANDORAPAINT_DATA_DIR` override both locations (portable installs).

---

## Building from source

### Automated (GitHub Actions)

`.github/workflows/build.yml` builds Windows x64, macOS (Apple Silicon and Intel) and Linux x64 bundles with PyInstaller on every push to `main`, and launches each one to confirm it starts and contains its data files. Each push to `main` then publishes the four archives plus `SHA256SUMS.txt` as the next numbered release — **v1.1** first, then v1.2, v1.3 and so on (the highest existing `vX.Y` tag plus one). To jump to a new major version, create a tag such as `v2.0` yourself — via **Releases → Draft a new release**, or `git tag v2.0 && git push origin v2.0` — and the automatic numbers carry on from it (v2.1, v2.2, …). Re-running a workflow refreshes that commit's existing release rather than making a new number. Pull requests are built and tested but not released.

### Manually

Install PyInstaller into the same environment as the requirements, then run the same command the workflow uses (the `:` separator in `--add-data` works on every OS with PyInstaller 6+):

```bash
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onedir --windowed --name PandoraPaint \
  --icon icons/pandora-paint-1024.png \
  --add-data "icons:icons" --add-data "fonts:fonts" --add-data "item_wiki.json:." \
  --collect-all moderngl --collect-all glcontext --collect-submodules PIL \
  --hidden-import PyQt6.QtOpenGLWidgets \
  --exclude-module setuptools --exclude-module pkg_resources \
  --exclude-module _distutils_hack --exclude-module distutils \
  --exclude-module cffi --exclude-module pycparser \
  --exclude-module numpy.testing --exclude-module unittest \
  --exclude-module doctest --exclude-module asyncio \
  --exclude-module pydoc --exclude-module pydoc_data \
  --exclude-module pdb --exclude-module _pyrepl \
  --exclude-module yaml --exclude-module tkinter \
  app.py
```

The `--exclude-module` lines drop packages that only get pulled in by code Pandora Paint never runs (numpy's tests and examples, Python's help system); they make the build smaller and start faster but are optional.

On Windows, use `--icon icons\pandora-paint.ico` and replace the trailing `\` line continuations with `^` (cmd) or `` ` `` (PowerShell).

The result is in `dist/PandoraPaint/` (`dist/PandoraPaint.app` on macOS). Check it with the same smoke test CI runs:

```bash
python .github/scripts/smoke_test.py dist/PandoraPaint/PandoraPaint dist/PandoraPaint
```

(on Windows: `dist\PandoraPaint\PandoraPaint.exe dist\PandoraPaint`; on macOS: `dist/PandoraPaint.app/Contents/MacOS/PandoraPaint dist/PandoraPaint.app`).

---

## Supported formats

| Type | Formats |
|------|---------|
| Game archives (fetching) | Snowdrop **`.sdftoc` / `.sdfdata`** via Tsaheylu Extractor's reader; Oodle via the game's DLL or ooz |
| Meshes | Snowdrop **`.mmb`** skeletal meshes (versions 11–17, LOD0) |
| Textures (read) | **STF `.dds`** — pure-Python BC1/BC2/BC3/BC4/BC5/BC7 decoder; standard `.dds`, `.png` and other formats via Pillow |
| Palettes | Gear camo / colour **`.rejuice`** |
| Items & patterns | **`.blueitemtype`** colour items, **`.mbansheepatterndata`** pattern manifests |
| Presets / export | `.json` presets, **`.mcolorpattern`**, **`.mpatterncontrol`**, exported texture images |
| Reference data | `item_wiki.json` (the built-in Item Wiki) |

---

## Troubleshooting

**Fetching says the game wasn't found**
Choose the game folder in *Settings → Game Assets*. Any folder of the install works — the install itself, a pack (`rogue`), a folder inside one, or the folder that contains it. `python game_source.py status` (or `PandoraPaint --game-source status`) shows exactly what was found.

**Some files couldn't be fetched**
Pandora Paint lists which ones. Check your internet connection (the first fetch downloads the extractor's reader and, on Linux/macOS, the decoder) and try **Fetch now** again; **Re-extract all** rewrites every file.

**Linux: "could not load the Qt platform plugin xcb"**
Install the XCB cursor library — `libxcb-cursor0` on Debian/Ubuntu, `xcb-util-cursor` on Arch/CachyOS — or run under Wayland.

**macOS: "PandoraPaint can't be opened" / "Apple could not verify…"**
The app isn't notarised. On macOS 15+, allow it in **System Settings → Privacy & Security → Open Anyway**; on macOS 14, right-click it → **Open** → **Open**. If it says the app **"is damaged"**, run `xattr -dr com.apple.quarantine /Applications/PandoraPaint.app`.

**macOS: the app won't launch at all on an older Mac**
The downloads need macOS 14 Sonoma or newer. On older versions, run from source.

**"Pillow is required to load textures"**
Pillow isn't installed in the environment you're running/building from. Install it (`python -m pip install Pillow`) — and if it persists in a build, build inside a venv and call PyInstaller through that venv's Python so pip and PyInstaller share one interpreter. STF `.dds` textures load without Pillow; `.png`/other formats and texture export need it.

**Item Wiki tab is empty**
`item_wiki.json` failed to parse or wasn't found. Enable *Settings → Diagnostics* logging to see the exact path and reason. A common cause is a hand-edited `item_wiki.json` with **trailing commas**, which strict JSON rejects.

**Blank 3D viewport / OpenGL errors**
Make sure your driver exposes OpenGL 3.3+ (`glxinfo | grep "OpenGL version"` on Linux). In a self-made build, rebuild with `--collect-all moderngl --collect-all glcontext`.

**Slow start on Windows**
The first launch after downloading is the slowest: Windows Defender (and Smart App Control, if it's on) checks every DLL the first time it loads, and later launches are quicker. To see where the time goes, tick *Settings → Diagnostics → Enable diagnostic logging*, restart, then **Open file** — the `startup:` lines show how long after launch Qt, the splash, the modules and the main window were ready. Most of a long gap before `Qt ready` is Windows checking files before Pandora Paint's own code runs.

**Windows: "Smart App Control blocked an app that may be unsafe"**
Smart App Control only allows apps signed with a trusted certificate, and Pandora Paint's builds aren't signed yet. It has no per-app exception: the only option is to turn it off in **Windows Security → App & browser control → Smart App Control settings**, or run from source instead (see [Installation](#from-source-any-os)) — python.org's Python is signed, so that usually isn't blocked.

**Slow launch of a self-made build**
That's `--onefile` re-extracting itself each start. Build with `--onedir` (as above) for a near-instant launch.

---

## Project layout

```
app.py            entry point (window, theming, fonts, icon; --game-source passthrough)
main_window.py    main window, tabs, Settings, Quick Setup, Item Wiki tab, edge resizing
widgets.py        controls, asset panels, Save/Load bar, lazy texture loader
source_panel.py   Settings > Game Assets panel and the fetch progress popup
game_source.py    game asset fetching: game/extractor detection, downloads, archive index, cache
viewer.py         ModernGL renderer (Na'vi + Ikran), pose skinning
gl_shaders.py     GLSL shaders
mmb_loader.py     pure-numpy Snowdrop .mmb mesh reader
stf_dds.py        STF / DDS texture decoder
assets.py         config, asset resolution, resource paths
recolor_core.py   CPU-reference recolour maths (mirrors the GLSL), .blueitemtype items
patterns.py       .mcolorpattern / .mpatterncontrol / .mbansheepatterndata read/write
theme.py          accent colours and theming
wiki.py           Item Wiki data + rendering
copy_assets.py    helper: copy just the files Pandora Paint uses out of a full export
item_wiki.json    Item Wiki reference data
icons/  fonts/    bundled UI resources
.github/          build workflow and its test scripts
```

---

## Credits

- **Pandora Paint** by [SaintBaron](https://github.com/SaintBaron).
- Game archive reading by **[Tsaheylu Extractor](https://github.com/JasperZebra/Tsaheylu_Extractor)**'s `sdf_reader` / `sdf_toc` (JasperZebra, MIT licence) — used from your extractor folder or downloaded from its official release, not bundled.
- Oodle decompression on Linux/macOS by **ooz** ([powzix/ooz](https://github.com/powzix/ooz), Python bindings [pyooz](https://github.com/zao/pyooz), GPL-3) — downloaded on demand, not bundled.
- `.mmb` mesh format reverse-engineering adapted from the **AFoP Mesh Tool** (AlexPo, JasperZebra, J-Lyt, SaintBaron).
- Colour/shader behaviour derived from the game's own Snowdrop material shaders, reimplemented for previewing.
- **Bebas Neue** font by Dharma Type (SIL Open Font License 1.1).

*Pandora Paint is a fan-made asset tool and does not include or redistribute any* Avatar: Frontiers of Pandora *game content. All game assets and trademarks remain the property of their respective owners.*
