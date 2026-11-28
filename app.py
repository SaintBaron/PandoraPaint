"""Pandora Paint - AFoP Na'vi / banshee skin recolour editor with an OpenGL viewport.

Entry point. The UI widgets and styling live in widgets.py; the main window lives in
main_window.py. This module wires up the QApplication, fonts and stylesheet, then shows it.
"""

from __future__ import annotations
import sys
import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QSurfaceFormat, QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication

# app_icon lives in widgets.py so main_window can use it without importing this entry script a
# second time ("python app.py" runs it as __main__, so "from app import ..." re-executed it as a
# separate "app" module with its own icon cache).
from widgets import QSS, app_icon
from main_window import MainWindow
import assets
import logging
import theme

log = logging.getLogger("pandorapaint.app")


def _game_source_cli(args):
    """`PandoraPaint --game-source <command>`: the game_source command line inside a built app
    (status / fetch / setup / download-decoder / check-decoder ...). A windowed build has no
    console streams, so output goes nowhere there; the exit code still tells you the result."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    import game_source

    return game_source.main(args)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--game-source":
        sys.exit(_game_source_cli(sys.argv[2:]))
    assets.configure_logging()  # honour the saved logging toggle (off by default)
    log.info("Pandora Paint starting")

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(24)
    QSurfaceFormat.setDefaultFormat(fmt)

    # The app now hosts two QOpenGLWidgets (Banshee + Na'vi viewers). On X11/GLX, creating a
    # second widget's context without sharing can leave moderngl unable to detect a current
    # context in initializeGL ("glXGetCurrentContext: cannot detect OpenGL context"). Sharing
    # contexts across the app is Qt's supported way to run multiple QOpenGLWidgets. Must be set
    # before the QApplication is constructed.
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

    # Crisp UI at Windows 11 fractional display scaling (125% / 150% / 175%): use the exact scale
    # factor rather than Qt's default rounding, which would otherwise snap 150% up to 2x (oversized
    # UI) or 125% down to 1x (blurry). No effect at the integer scales typical on Linux. Must be set
    # before the QApplication is constructed.
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("PandoraPaint")
    # modern UI font with graceful fallbacks (Inter where present, then the platform's
    # newest system UI face). The QSS font-family carries the same preference list.
    _font = QFont()
    _font.setFamilies(
        [
            "Inter",
            "Inter Variable",
            "Segoe UI Variable Text",
            "Segoe UI",
            "Noto Sans",
            "DejaVu Sans",
        ]
    )
    app.setFont(_font)

    # Bundled UI face (SIL Open Font License - OFL.txt ships alongside): Bebas Neue Regular, used
    # for the tab bars and the collapsible Settings section headers. Register it and read back the
    # family name Qt assigns, then point the selectors at it - everything else stays on the Inter
    # stack set above.
    def _load_family(filename):
        try:
            path = assets.resource_path("fonts", filename)
            if os.path.isfile(path):
                fid = QFontDatabase.addApplicationFont(path)
                fams = QFontDatabase.applicationFontFamilies(fid) if fid != -1 else []
                return fams[0] if fams else None
        except Exception:  # never let a missing font abort startup
            pass
        return None

    # Only Bebas Neue Regular is injected (tab bars + the Settings 'dropdown' section headers);
    # everything else - group-box titles, comboboxes, asset headings, section sub-titles - uses
    # the Inter stack set via app.setFont() above.
    _bebas_regular = _load_family("BebasNeue-Regular.ttf")

    _extra = ""
    if _bebas_regular:
        _extra += (
            "\nQPushButton#sectiontoggle { font-family:'%s'; }"  # collapsible section headers
            "\nQTabBar::tab { font-family:'%s'; }"  # secondary / wiki tab rows
            "\nQListWidget#mainnav { font-family:'%s'; }"  # left section menu
            "\nQLabel#wordmark { font-family:'%s'; }"  # the 'Pandora Paint' wordmark
            "\nQProgressBar { font-family:'%s'; }"  # loading-bar number / % text
            % (
                _bebas_regular,
                _bebas_regular,
                _bebas_regular,
                _bebas_regular,
                _bebas_regular,
            )
        )
    theme.set_base_stylesheet(
        QSS + _extra
    )  # stashed so the Settings colour panel can re-apply live
    app.setStyleSheet(theme.apply(QSS + _extra))
    app.setWindowIcon(app_icon())

    win = MainWindow()
    win.show()
    log.info("main window shown")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
