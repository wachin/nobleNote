# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Builds the "open notes from the tray icon" menu."""

import os

from PyQt6.QtCore import QDir, QFileInfo, QObject, QSettings, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QMenu


class SystemTrayCreator(QObject):
    noteClicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

    def populate_menu(self, menu: QMenu):
        menu.clear()

        mw = self.parent()
        if hasattr(mw, "_rebuild_group_cache"):
            try:
                mw._rebuild_group_cache(force=True)
            except TypeError:
                mw._rebuild_group_cache()

        root_path = str(QSettings().value("root_path", ""))
        dirs = QDir(root_path).entryInfoList(
            QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot
            | QDir.Filter.NoSymLinks,
            QDir.SortFlag.Name | QDir.SortFlag.IgnoreCase)

        def sort_key(note_info):
            path = note_info.filePath()
            info = None
            if hasattr(mw, "group_info"):
                try:
                    info = mw.group_info(path)
                except Exception:
                    info = None
            name = note_info.fileName().lower()
            if info:
                group_key, pos, size, members = info
                try:
                    base = min(os.path.basename(mp).lower()
                               for mp in (members or []))
                except ValueError:
                    base = name
                return (base, 0, int(pos))
            return (name, 1, 0)

        for notebook in dirs:
            notebook_menu = menu.addMenu(QDir(notebook.filePath()).dirName())
            entries = list(QDir(notebook.filePath()).entryInfoList(
                QDir.Filter.Files,
                QDir.SortFlag.Name | QDir.SortFlag.IgnoreCase))
            entries.sort(key=sort_key)
            for note_info in entries:
                path = note_info.filePath()
                info = None
                if hasattr(mw, "group_info"):
                    try:
                        info = mw.group_info(path)
                    except Exception:
                        info = None
                text = note_info.fileName()
                if info:
                    text = "\u26D3 " + text
                action = notebook_menu.addAction(text)
                if info and hasattr(mw, "group_color"):
                    try:
                        color = mw.group_color(info[0])
                        pm = QPixmap(10, 10)
                        pm.fill(color)
                        action.setIcon(QIcon(pm))
                    except Exception:
                        pass
                action.triggered.connect(
                    lambda checked=False, p=path:
                        self.noteClicked.emit(p))