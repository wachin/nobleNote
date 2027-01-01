#!/usr/bin/env python3
# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Application entry point."""

import os
import signal
import sys
from pathlib import Path

from PyQt6.QtCore import (QCoreApplication, QDir, QFileInfo,
                          QLibraryInfo, QLocale, QSettings, QTimer)
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox, QStyleFactory

from .mainwindow import MainWindow
from .welcome import Welcome


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("nobleNote")
    app.setOrganizationName("nobleNote")

    if sys.platform.startswith("win"):
        app.setStyle(QStyleFactory.create("Fusion"))

    # Qt translations (optional)
    from PyQt6.QtCore import QTranslator

    qt_translator = QTranslator()
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_translator.load("qt_" + QLocale.system().name(), translations_path):
        app.installTranslator(qt_translator)

    # nobleNote translations (the .qm files shipped in translations/)
    noblenote_translator = QTranslator()
    noblenote_path = str(Path(__file__).resolve().parent / "translations")
    if noblenote_translator.load(QLocale.system(), "noblenote", "_",
                                 noblenote_path):
        app.installTranslator(noblenote_translator)

    app.setQuitOnLastWindowClosed(False)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)

    from .recovery import (create_session_lock, is_crashed,
                           remove_session_lock, cleanup_all_recoveries)
    crashed = is_crashed()
    create_session_lock()
    def _clean_shutdown():
        cleanup_all_recoveries()
        remove_session_lock()
    app.aboutToQuit.connect(_clean_shutdown)

    # Normal shutdown/logout sends SIGTERM; quit through Qt so the session
    # lock and recovery copies are removed instead of looking like a crash.
    _pending_quit = {"requested": False}

    def _signal_quit(signum, frame):
        _pending_quit["requested"] = True

    for _sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(_sig, _signal_quit)
        except (ValueError, OSError):
            pass

    _signal_timer = QTimer()
    _signal_timer.setInterval(200)

    def _poll_signal():
        if _pending_quit["requested"]:
            _signal_timer.stop()
            app.quit()

    _signal_timer.timeout.connect(_poll_signal)
    _signal_timer.start()

    # portable version: store the settings next to the executable
    app_dir = QDir.toNativeSeparators(app.applicationDirPath())
    settings_file_path = app_dir + "/" + app.applicationName() + "/" + \
                         QFileInfo(QSettings().fileName()).fileName()
    settings_file = QFileInfo(settings_file_path)
    if settings_file.exists():
        parent = settings_file.dir()
        parent.cdUp()  # cdUp because the folder is created by QSettings later
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope,
                          parent.absolutePath())
        QSettings().setValue("isPortable", True)
    else:
        QSettings().setValue("isPortable", False)

    if not QSettings().isWritable():
        QMessageBox.critical(
            None, QCoreApplication.translate("Main", "Settings not writable"),
            QCoreApplication.translate("Main", "%s settings not writable!")
            .replace("%s", app.applicationName()))

    if not Path(str(QSettings().value("import_path", ""))).exists():
        QSettings().setValue("import_path", QDir.homePath())

    root_path_is_set = QSettings().contains("root_path")
    root_path_value = str(QSettings().value("root_path", ""))
    root_path_exists = Path(root_path_value).exists()
    root_path_is_writable = os.access(root_path_value, os.W_OK)

    if not root_path_exists or not root_path_is_writable:
        # the welcome dialog writes the root path
        welcome = Welcome()
        welcome.get_instance(root_path_is_set, root_path_exists,
                             root_path_is_writable)
        if welcome.exec() == QDialog.DialogCode.Rejected:
            return 0  # leave main if the user rejects the welcome dialog
    elif not root_path_is_set:
        QSettings().setValue("root_path",
                             QDir.toNativeSeparators(
                                 app.applicationDirPath() + "/"
                                 + app.applicationName()))

    window = MainWindow()
    if QSettings().value("Hide_main_at_startup", False, type=bool):
        window.show_open_notes()
    else:
        window.show()

    if crashed:
        QTimer.singleShot(500, window.check_recovery)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())