"""Settings > Game Assets: fetch the game files Pandora Paint uses, with Tsaheylu Extractor.

Fetching copies every usable file (exact game bytes, laid out like an extractor export) into the
cache folder and points the Ikran / Na'vi / Camo asset panels at it - from then on it is the usual
asset-folder workflow, and every path in those panels stays editable. Once a cache exists, every
launch keeps it up to date with the game. The Oodle decoder some platforms need is fetched
silently as part of setup. All slow work runs on the thread pool."""

from __future__ import annotations

import html
import os
import threading

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import assets
import game_source as gs

log = assets.get_logger("source_panel")

_OK, _BAD, _DIM = "#5BD38A", "#FF8A80", "#8A93A3"


class _Signals(QObject):
    progress = pyqtSignal(str, int, int)
    done = pyqtSignal(object)
    failed = pyqtSignal(str, bool)  # message, cancelled


class _Job(QRunnable):
    def __init__(self, fn, signals):
        super().__init__()
        self.fn, self.sig = fn, signals

    def run(self):
        try:
            self.sig.done.emit(self.fn())
        except gs.Cancelled:
            self.sig.failed.emit("Cancelled.", True)
        except gs.SourceError as e:
            self.sig.failed.emit(str(e), False)
        except Exception as e:  # noqa: BLE001
            log.exception("game asset job failed")
            self.sig.failed.emit("Unexpected error: %s" % e, False)


def extractor_download_text():
    """What the extractor download is (shared with Quick Setup)."""
    rel = gs.EXTRACTOR_RELEASE
    return ("Tsaheylu Extractor %s from its official GitHub release (~%d MB download; only its "
            "archive reader, a few hundred KB, is kept)" % (rel["version"], rel["size"] >> 20))


def _is_decoder_problem(msg):
    return "oodle" in msg.lower() or "ooz" in msg.lower()


def missing_text(st):
    """What still blocks fetching, in plain words (for message boxes)."""
    out = []
    if not st["game_dir"]:
        out.append("\u2022 The game folder - choose it in Settings > Game Assets.")
    if not st["extractor_dir"]:
        out.append("\u2022 Tsaheylu Extractor - choose your extractor folder, or use Fetch now "
                   "to download it.")
    if st["extractor_dir"] and not st["oodle"]:
        out.append("\u2022 A component for reading the game's archives couldn't be set up. "
                   "Check your internet connection and try Fetch now again.")
    for p in st["problems"]:
        if p not in ("game not found", "extractor reader not found") \
                and not _is_decoder_problem(p):
            out.append("\u2022 " + p)
    return "\n".join(out) or "\u2022 The game folder."


class _ProgressPopup(QDialog):
    """The Settings progress bar in a popup, so a fetch started from Quick Setup is visible."""

    def __init__(self, parent, on_cancel):
        super().__init__(parent)
        self.setWindowTitle("Fetching game assets")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)
        msg = QLabel("Getting your game files ready. This can take a few minutes the first time.")
        msg.setWordWrap(True)
        v.addWidget(msg)
        self.lbl = QLabel()
        self.lbl.setObjectName("legend")
        v.addWidget(self.lbl)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(on_cancel)
        row.addWidget(cancel)
        v.addLayout(row)
        self._on_cancel = on_cancel

    def reject(self):  # Esc / window close = cancel the job; the popup closes when it stops
        self._on_cancel()


class GameSourcePanel(QWidget):
    """on_fetched(root, repoint): the cache at `root` is ready. repoint=True (a fetch the user
    started): make it every panel's asset folder. repoint=False (the launch-time refresh): only
    re-resolve panels that still point at it. repoint=<old folder> (the cache was moved): move
    the panels that pointed at the old folder."""

    def __init__(self, on_fetched, parent=None):
        super().__init__(parent)
        self.on_fetched = on_fetched
        self._cancel = None
        self._popup = None
        self._sig = None  # keep the running job's signal object alive

        v = QVBoxLayout(self)
        v.setContentsMargins(2, 6, 2, 2)
        v.setSpacing(8)

        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.status_lbl)

        self.game_edit = self._path_row(v, "Game folder", "Detected automatically",
                                        [("Browse", self._browse_game), ("Detect", self._detect_game)])
        self.ext_edit = self._path_row(
            v, "Tsaheylu Extractor", "Detected automatically",
            [("Browse", self._browse_extractor), ("Download", self._download_extractor)])
        self.cache_edit = self._path_row(v, "Cache folder", "",
                                         [("Open", self._open_cache), ("Change", self._change_cache)])

        arow = QHBoxLayout()
        self.fetch_btn = QPushButton("Fetch now")
        self.fetch_btn.setObjectName("accent")
        self.fetch_btn.setToolTip(
            "Fetch every game file Pandora Paint can use into the cache folder and set it as the "
            "asset folder below. Only files that changed in the game are copied again. If the "
            "extractor isn't set up yet you'll be offered the download.")
        self.fetch_btn.clicked.connect(self._fetch_clicked)
        self.force_btn = QPushButton("Re-extract all")
        self.force_btn.setToolTip("Copy every file from the game again, even unchanged ones.")
        self.force_btn.clicked.connect(lambda: self.fetch(force=True, user=True))
        self.clear_btn = QPushButton("Clear cache")
        self.clear_btn.setToolTip(
            "Delete the files Pandora Paint fetched into the cache folder (nothing else in that "
            "folder is touched).")
        self.clear_btn.clicked.connect(self._clear_cache)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel_job)
        self.cancel_btn.hide()
        for b in (self.fetch_btn, self.force_btn, self.clear_btn, self.cancel_btn):
            arow.addWidget(b)
        arow.addStretch(1)
        v.addLayout(arow)
        # progress text sits in a label above the bar (as in the app's scan dialog): the theme draws
        # bar text dark, which is unreadable over the unfilled part
        self.bar_lbl = QLabel()
        self.bar_lbl.setObjectName("legend")
        self.bar_lbl.hide()
        v.addWidget(self.bar_lbl)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        v.addWidget(self.bar)

        note = QLabel(
            "Fetching copies every game file Pandora Paint can use into the cache folder, laid "
            "out exactly like a Tsaheylu Extractor export, and sets it as the asset folder below. "
            "You can still change any folder or file there by hand. Once fetched, the cache is "
            "kept up to date with the game every time Pandora Paint starts. The archives are read "
            "with Tsaheylu Extractor's reader (MIT, by JasperZebra): your extractor folder, or a "
            "download of just the reader from the official release. Downloads are checked "
            "against a pinned fingerprint; your game files are never modified.")
        note.setObjectName("legend")
        note.setWordWrap(True)
        v.addWidget(note)
        self.update_status()

    # ------------------------------------------------------------------ helpers
    def _path_row(self, layout, label, placeholder, buttons):
        row = QHBoxLayout()
        row.setSpacing(6)
        lbl = QLabel(label)
        lbl.setFixedWidth(128)
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText(placeholder)
        row.addWidget(lbl)
        row.addWidget(edit, 1)
        for text, fn in buttons:
            b = QPushButton(text)
            b.setFixedWidth(84)
            b.clicked.connect(fn)
            row.addWidget(b)
        layout.addLayout(row)
        return edit

    def busy(self):
        return self._cancel is not None

    def update_status(self):
        st = gs.status()
        s = gs.settings()
        self.game_edit.setText(s["game_dir"] or st["game_dir"])
        self.game_edit.setToolTip(st["game_dir"] or "Not found")
        self.ext_edit.setText(s["extractor_dir"] or st["extractor_dir"])
        self.ext_edit.setToolTip(st["extractor_dir"] or "Not found")
        self.cache_edit.setText(st["cache_dir"])
        self.cache_edit.setToolTip(st["cache_dir"])

        def item(ok, text):
            return '<span style="color:%s">%s</span> %s' % (
                _OK if ok else _BAD, "✔" if ok else "✘", html.escape(text))
        packs = ", ".join(st["packs"]) if st["packs"] else ""
        lines = [
            item(bool(st["game_dir"]), "Game: " + (
                "%s (%s)" % (st["game_dir"], packs) if st["game_dir"] else "not found")),
            item(bool(st["reader"]), "Tsaheylu Extractor: " + (
                st["reader"] or "not set up - choose your folder, or Fetch now offers the download")),
        ]
        if st["game_dir"]:
            lines.append(item(st["cache_current"], "Cache: " + (
                "fetched and up to date with the game" if st["cache_current"]
                else "not fetched yet / game updated - click Fetch now")))
        problems = [p for p in st["problems"]
                    if p not in ("game not found", "extractor reader not found")
                    and not _is_decoder_problem(p)]
        if problems:
            lines.append('<span style="color:%s">%s</span>' % (
                _DIM, "<br>".join(html.escape(p) for p in problems)))
        self.status_lbl.setText("<br>".join(lines))
        self._sync_buttons(st)
        return st

    def _sync_buttons(self, st=None):
        busy = self.busy()
        if st is not None:
            self._has_game, self._ready = bool(st["game_dir"]), st["ready"]
        self.fetch_btn.setEnabled(not busy and getattr(self, "_has_game", False))
        self.force_btn.setEnabled(not busy and getattr(self, "_ready", False))
        self.clear_btn.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.bar.setVisible(busy)
        self.bar_lbl.setVisible(busy)

    # ------------------------------------------------------------------ launch
    def startup(self):
        """At launch: once a cache has been fetched, keep it in step with the game - refresh it if
        the game was patched, then re-resolve the panels that still point at it."""
        if not gs.cache_exists():
            return
        st = self.update_status()
        if not st["game_dir"] or st["cache_current"]:
            return
        missing_decoder = not st["oodle"] and gs.ooz_wheel_key() in gs.OOZ_RELEASE["wheels"]
        if st["extractor_dir"] and (st["ready"] or missing_decoder):
            self.run_setup(False, missing_decoder, then_fetch=True, confirm=False, user=False,
                           repoint=False)

    # ------------------------------------------------------------------ background jobs
    def _run(self, title, fn, on_done, user):
        self._cancel = threading.Event()
        sig = _Signals()
        self._sig = sig
        self._sync_buttons()

        def show(text, done=0, total=0):
            pairs = [(self.bar_lbl, self.bar)]
            if self._popup is not None:
                pairs.append((self._popup.lbl, self._popup.bar))
            for lbl, bar in pairs:
                lbl.setText(text)
                if total > 0:
                    bar.setRange(0, total)
                    bar.setValue(min(done, total))
                else:
                    bar.setRange(0, 0)  # busy indicator

        show(title)

        def prog(phase, done, total):
            show("%s  %s / %s" % (phase, format(done, ","), format(total, ",")) if total > 0
                 else phase, done, total)

        def done(result):
            self._finish()
            on_done(result)

        def failed(msg, cancelled):
            self._finish()
            self._close_popup()
            if user and not cancelled:
                QMessageBox.warning(self, "Game assets", msg)
            log.info("game asset job ended: %s", msg)

        sig.progress.connect(prog)
        sig.done.connect(done)
        sig.failed.connect(failed)
        QThreadPool.globalInstance().start(_Job(lambda: fn(self._cancel, sig.progress.emit), sig))

    def _finish(self):
        self._cancel = None
        self.update_status()

    def _cancel_job(self):
        if self._cancel is not None:
            self._cancel.set()

    def _open_popup(self):
        if self._popup is None:
            self._popup = _ProgressPopup(self.window(), self._cancel_job)
            self._popup.setWindowModality(Qt.WindowModality.WindowModal)
        self._popup.show()

    def _close_popup(self):
        if self._popup is not None:
            self._popup.hide()
            self._popup.deleteLater()
            self._popup = None

    def fetch(self, force=False, user=True, repoint=True):
        """Fetch into the cache folder, then hand it to the asset panels (see on_fetched)."""
        if self.busy():
            return

        def work(cancel, emit):
            return gs.fetch(progress=lambda p, d, t: emit(p, d, t), cancel=cancel, force=force)

        def done(summary):
            self._close_popup()
            if summary.get("errors"):
                QMessageBox.warning(
                    self, "Game assets",
                    "%d file(s) couldn't be read from the game; the rest are ready.\n\n%s" % (
                        len(summary["errors"]), "\n".join(summary["errors"][:8])))
            self.on_fetched(summary["root"], repoint)

        self._run("Reading the game…", work, done, user)

    def run_setup(self, want_reader, want_ooz, then_fetch=True, confirm=True, user=True,
                  repoint=True, popup=False):
        """Download what's missing, then fetch. Only the extractor download is ever asked about
        (and not at all when the user already agreed in Quick Setup); the decoder some platforms
        need is an implementation detail and is fetched silently."""
        if self.busy():
            return
        if want_ooz and gs.ooz_wheel_key() not in gs.OOZ_RELEASE["wheels"]:
            want_ooz = False  # nothing to download here; the fetch reports the real problem
        if popup and (want_reader or want_ooz or (then_fetch and gs.status()["ready"])):
            self._open_popup()  # stays up through download + fetch; closes when the work ends
        if not (want_reader or want_ooz):
            if then_fetch:
                st = gs.status()
                if st["ready"]:
                    self.fetch(force=False, user=user, repoint=repoint)
                elif user:
                    QMessageBox.information(
                        self, "Game assets",
                        "Before fetching, Pandora Paint still needs:\n\n" + missing_text(st))
            return
        if confirm and want_reader and not self._confirm_download():
            self._close_popup()
            return

        def work(cancel, emit):
            out = {}
            if want_reader:
                out["reader"] = gs.download_extractor(
                    progress=lambda d, t: emit("Downloading extractor (MB)", d >> 20, t >> 20),
                    cancel=cancel)
            if want_ooz:
                out["ooz"] = gs.download_ooz(
                    progress=lambda d, t: emit("Downloading decoder (KB)", d >> 10, t >> 10),
                    cancel=cancel)
                gs.load_oodle()  # prove it loads now, not halfway through a fetch
            return out

        def done(out):
            if "reader" in out:
                gs.update_settings(extractor_dir=out["reader"])
            st = self.update_status()
            if then_fetch and st["ready"]:
                self.fetch(force=False, user=user, repoint=repoint)
                return
            self._close_popup()
            if then_fetch and user:
                QMessageBox.information(
                    self, "Game assets",
                    "Downloaded. Before fetching, Pandora Paint still needs:\n\n"
                    + missing_text(st))

        self._run("Downloading…", work, done, user)

    def _confirm_download(self):
        rel = gs.EXTRACTOR_RELEASE
        buttons = (QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Open
                   | QMessageBox.StandardButton.Cancel)
        box = QMessageBox(QMessageBox.Icon.Question, "Download Tsaheylu Extractor",
                          "Pandora Paint reads the game with Tsaheylu Extractor. Download:\n\n%s"
                          "\n\nThe download is checked against a pinned fingerprint before it's "
                          "used." % extractor_download_text(), buttons, self)
        box.button(QMessageBox.StandardButton.Open).setText("Open extractor page")
        ans = box.exec()
        if ans == QMessageBox.StandardButton.Open:
            QDesktopServices.openUrl(QUrl(rel["page"]))
            return False
        return ans == QMessageBox.StandardButton.Yes

    def _download_extractor(self):
        self.run_setup(True, gs.needs_ooz(), then_fetch=False)

    def _fetch_clicked(self):
        st = gs.status()
        self.run_setup(not st["extractor_dir"], not st["oodle"], then_fetch=True)

    # ------------------------------------------------------------------ path buttons
    def _changed(self, **kw):
        gs.update_settings(**kw)
        self.update_status()

    def _browse_game(self):
        d = QFileDialog.getExistingDirectory(self, "Choose the Avatar: Frontiers of Pandora folder",
                                             self.game_edit.text())
        if not d:
            return
        root = gs.resolve_game_dir(d)  # accepts the install, a pack, or a folder inside one
        if not root:
            QMessageBox.information(
                self, "Not the game folder",
                "That folder doesn't contain the game's archives (expected "
                "rogue/sdf/pc/data/sdf.sdftoc inside it).")
            return
        self._changed(game_dir=root)

    def _detect_game(self):
        gs.update_settings(game_dir="")
        found = gs.find_game_dirs()
        if not found:
            QMessageBox.information(self, "Game not found",
                                    "Couldn't find the game automatically - use Browse.")
        self._changed(game_dir=found[0] if found else "")

    def _browse_extractor(self):
        d = QFileDialog.getExistingDirectory(self, "Choose your Tsaheylu Extractor folder",
                                             self.ext_edit.text())
        if not d:
            return
        d = gs.resolve_extractor_dir(d)  # also accepts its tools/ folder or the release wrapper
        if not d:
            QMessageBox.information(
                self, "Not an extractor folder",
                "That folder doesn't contain Tsaheylu Extractor's sdf_reader.py and sdf_toc.py. "
                "Choose the folder with Tsaheylu_Extractor.exe in it.")
            return
        game = gs.resolve_game_dir(gs.settings()["game_dir"]) or gs.resolve_game_dir(
            gs.extractor_settings(d).get("afop_dir", ""))
        self._changed(extractor_dir=d, game_dir=game)

    def _open_cache(self):
        d = gs.cache_dir()
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _change_cache(self):
        d = QFileDialog.getExistingDirectory(
            self, "Choose where fetched game files go (it becomes your asset folder)",
            gs.cache_dir())
        if not d or os.path.normcase(os.path.abspath(d)) == os.path.normcase(
                os.path.abspath(gs.cache_dir())):
            return
        old_root = gs.cache_dir()
        had_cache = gs.cache_exists()
        if had_cache:
            ans = QMessageBox.question(
                self, "Cache folder",
                "Remove the files fetched into the old cache folder? (Only fetched files are "
                "removed.)", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ans == QMessageBox.StandardButton.Yes:
                gs.clear_cache()
        self._changed(cache_dir=d)
        if had_cache:
            # move, not just re-label: fill the new folder and point the asset panels at it, so
            # nothing is left pointing at the old (possibly just deleted) files
            st = gs.status()
            self.run_setup(False, not st["oodle"], then_fetch=True, confirm=False,
                           repoint=old_root)  # only panels that were on the old cache move

    def _clear_cache(self):
        if QMessageBox.question(self, "Clear cache",
                                "Delete the game files Pandora Paint fetched into the cache folder? "
                                "Nothing else in that folder is touched. Asset paths pointing at "
                                "them will be missing until you fetch again."
                                ) != QMessageBox.StandardButton.Yes:
            return
        gs.clear_cache()
        self.update_status()
