"""Pandora Paint - AFoP Na'vi / banshee skin recolour editor with an OpenGL viewport.

Entry point. The UI widgets and styling live in widgets.py; the main window lives in
main_window.py. This module wires up the QApplication, fonts and stylesheet, then shows it.
"""

from __future__ import annotations
import sys
import os
import time

_T0 = time.perf_counter()  # as early as possible: startup timings are measured from here

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPixmap, QSurfaceFormat
from PyQt6.QtWidgets import QApplication, QLabel

# Only light modules here: the heavy ones (numpy, moderngl, widgets, main_window) are imported in
# main() after the splash screen is up, so something appears on screen as early as possible.
# (app_icon lives in widgets.py so main_window can use it without importing this entry script a
# second time - "python app.py" runs it as __main__, so "from app import ..." would re-execute it.)
import assets
import logging
import theme

log = logging.getLogger("pandorapaint.app")


def _process_age_ms():
    """Milliseconds since this process was created (so the startup log includes the time spent
    before Python ran: the frozen app's bootloader, DLL loading, antivirus scans). None where the
    OS doesn't tell us cheaply (macOS)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
            k32.GetSystemTimeAsFileTime.argtypes = [ctypes.POINTER(wintypes.FILETIME)]
            created, ex, kern, user, now = (wintypes.FILETIME() for _ in range(5))
            if not k32.GetProcessTimes(k32.GetCurrentProcess(), ctypes.byref(created),
                                       ctypes.byref(ex), ctypes.byref(kern), ctypes.byref(user)):
                return None
            k32.GetSystemTimeAsFileTime(ctypes.byref(now))

            def ft(f):
                return (f.dwHighDateTime << 32) | f.dwLowDateTime  # 100 ns units

            return (ft(now) - ft(created)) / 10_000
        if sys.platform.startswith("linux"):
            with open("/proc/self/stat", encoding="ascii") as f:
                start_ticks = int(f.read().rsplit(")", 1)[1].split()[19])  # field 22: starttime
            with open("/proc/uptime", encoding="ascii") as f:
                uptime = float(f.read().split()[0])
            return (uptime - start_ticks / os.sysconf("SC_CLK_TCK")) * 1000
    except Exception:  # noqa: BLE001 - timing is diagnostics only
        pass
    return None


_PRE_PYTHON_MS = _process_age_ms()  # process start -> this module running


def _since_start(label):
    """Log a startup milestone as ms since process start (or since app.py began, on macOS)."""
    t = (time.perf_counter() - _T0) * 1000
    if _PRE_PYTHON_MS is not None:
        log.info("startup: %-26s %6.0f ms after launch", label, _PRE_PYTHON_MS + t)
    else:
        log.info("startup: %-26s %6.0f ms after app.py started", label, t)


def _make_splash():
    """A small dark card with the logo, shown while the main window is built. Pure Qt + one PNG,
    so it can appear before numpy / OpenGL / the UI modules are even imported."""
    w, h = 320, 300
    card = QPixmap(w, h)
    card.fill(QColor("#0B0D11"))  # the main window's background (widgets.QSS)
    logo = QPixmap(assets.resource_path("icons", "pandora-paint-1024.png"))
    p = QPainter(card)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if not logo.isNull():
        side = 200
        p.drawPixmap((w - side) // 2, 34, side, side, logo)
    p.setPen(QColor(theme.accent_active()))
    p.drawRect(0, 0, w - 1, h - 1)
    p.setPen(QColor("#9AA4AE"))
    f = QFont()
    f.setPointSize(10)
    p.setFont(f)
    p.drawText(0, 244, w, 40, Qt.AlignmentFlag.AlignCenter, "Loading\u2026")
    p.end()
    # A plain frameless label rather than QSplashScreen: QSplashScreen.show() and .finish() each
    # block for up to a second waiting for the window manager to confirm the window is exposed.
    splash = QLabel()
    splash.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
    splash.setPixmap(card)
    splash.resize(card.size())
    screen = QApplication.primaryScreen()
    if screen is not None:  # centred (Wayland compositors place it themselves)
        geo = screen.availableGeometry()
        splash.move(geo.center().x() - w // 2, geo.center().y() - h // 2)
    return splash


class _FirstExpose(QObject):
    """When the main window is first on screen (its native window exposed): log it and close the
    splash."""

    def __init__(self, parent, splash):
        super().__init__(parent)
        self._splash = splash

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Expose and obj.isExposed():
            obj.removeEventFilter(self)
            QTimer.singleShot(0, self._done)
        return False

    def _done(self):
        _since_start("main window on screen")
        if self._splash is not None:
            self._splash.close()  # main() keeps the object alive; closing just hides it
            self._splash = None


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
    _since_start("Qt ready")
    splash = None
    try:
        splash = _make_splash()
        splash.show()
        splash.repaint()
        app.processEvents()  # paint it now - the next steps keep the event loop busy
        _since_start("splash shown")
    except Exception:  # noqa: BLE001 - a splash problem must never stop the app starting
        log.exception("splash screen failed")
        splash = None

    from widgets import QSS, app_icon  # heavy: numpy, the UI modules
    from main_window import MainWindow

    _since_start("modules imported")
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
    _since_start("main window built")
    win.show()
    log.info("main window shown")
    handle = win.windowHandle()
    if handle is not None:
        handle.installEventFilter(_FirstExpose(win, splash))  # closes the splash once on screen
    elif splash is not None:
        QTimer.singleShot(0, splash.close)
    # Safety net: never leave the splash up (e.g. a platform that sends no expose event).
    if splash is not None:
        QTimer.singleShot(10_000, lambda: splash.isVisible() and splash.close())
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
