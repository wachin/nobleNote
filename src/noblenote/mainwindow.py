# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""The main window of the note taking application."""

import os
import shutil
import weakref
from pathlib import Path

import hashlib
import uuid as _uuid

from PyQt6.QtCore import (QDir, QFileInfo, QFileSystemWatcher,
                          QPoint, QSettings, QStandardPaths, Qt, QTimer,
                          QItemSelectionModel)
from PyQt6.QtGui import (QAction, QColor, QKeySequence)
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QDialog,
                             QHBoxLayout, QLabel,
                             QListView, QMainWindow, QMenu, QMessageBox,
                             QScroller, QSplitter, QStyle, QStyledItemDelegate,
                             QSystemTrayIcon, QTextEdit, QToolTip,
                             QToolButton, QVBoxLayout)

from .backup import Backup
from .fileiconprovider import FileIconProvider
from .filesystemmodel import FileSystemModel
from .findfilemodel import FindFileModel
from .findfilesystemmodel import FindFileSystemModel
from .htmlnotereader import HtmlNoteReader
from .lineedit import LineEdit
from .note import Note
from .noteimporter import NoteImporter
from .preferences import Preferences
from .resources import icon, palette_watcher
from .systemtraycreator import SystemTrayCreator
from .textsearchtoolbar import TextSearchToolbar
from .ui.ui_mainwindow import Ui_MainWindow
from .version import APP_VERSION

# For the C++ version this was compiled in conditionally:
# #define NO_SYSTEM_TRAY_ICON
USE_SYSTEM_TRAY = True


class NoteGroupDelegate(QStyledItemDelegate):
    """Paints a connector for notes that belong to a linked-note group."""

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main_window = main_window

    def paint(self, painter, option, index):
        info = None
        try:
            path = self.main_window.note_model.filePath(index)
            info = self.main_window.group_info(path)
        except Exception:
            info = None
        super().paint(painter, option, index)
        if not info:
            return
        group_key, pos, size, members = info
        color = self.main_window.group_color(group_key)
        painter.save()
        bar_rect = option.rect.adjusted(2, 4, 0, -4)
        bar_rect.setWidth(4)
        painter.fillRect(bar_rect, color)
        painter.setPen(color.darker(150))
        font = painter.font()
        font.setPointSize(max(8, font.pointSize() - 1))
        painter.setFont(font)
        text = "\u26D3 %d/%d" % (pos + 1, size)
        painter.drawText(option.rect.adjusted(0, 0, -6, 0),
                         int(Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignVCenter),
                         text)
        painter.restore()

    def helpEvent(self, event, view, option, index):
        info = None
        try:
            path = self.main_window.note_model.filePath(index)
            info = self.main_window.group_info(path)
        except Exception:
            info = None
        if info:
            group_key, pos, size, members = info
            names = [os.path.basename(mp) for mp in members]
            QToolTip.showText(event.globalPosition().toPoint(),
                              self.main_window.tr("Linked notes:") + "\n"
                              + "\n".join(names), view)
            return True
        return super().helpEvent(event, view, option, index)


class MainWindow(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__()
        self._make_actions(self)
        self.setupUi(self)

        self.file_watcher = QFileSystemWatcher(self)
        self.create_and_update_recent()

        # tray icon
        self.minimize_restore_action = QAction(self.tr("&Restore"), self)
        self.action_show_manager = QAction(self.tr("Show &note manager"), self)
        self.action_show_manager.triggered.connect(self.show_manager)
        self.action_quit_systray_menu = QAction(self.tr("&Quit"), self)

        # button in the menu bar corner, under the native window buttons,
        # that hides the note manager (it stays in the system tray)
        self.manager_button = QToolButton(self)
        self.manager_button.setAutoRaise(True)
        self.manager_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.manager_button.setIcon(self.style().standardIcon(
            QStyle.StandardPixmap.SP_TitleBarShadeButton))
        self.manager_button.setToolTip(self.tr(
            "Hide the note manager (it stays in the system tray)"))
        self.manager_button.setFixedSize(24, 20)
        self.manager_button.clicked.connect(self.hide_manager)
        self.menubar.setCornerWidget(self.manager_button, Qt.Corner.TopRightCorner)

        self.t_icon = None
        self.i_menu = None
        self.icon_creator = None
        if USE_SYSTEM_TRAY:
            self.t_icon = QSystemTrayIcon(self)
            self.t_icon.setIcon(icon("nobleNote"))
            self.t_icon.show()

            self.i_menu = QMenu(self)
            # the context menu needs at least one action else right click
            # will not work
            self.i_menu.addAction(self.minimize_restore_action)
            self.i_menu.addAction(self.action_show_manager)
            self.i_menu.addAction(self.action_quit_systray_menu)
            self.t_icon.setContextMenu(self.i_menu)

            self.icon_creator = SystemTrayCreator(self)

            if QSettings().value("open_notes_from_tray", False, type=bool):
                self.icon_creator.noteClicked.connect(self.open_one_note)
                self.i_menu.aboutToShow.connect(self._populate_tray_menu_from_notes)

        # toolbar
        self.tool_bar.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.tool_bar.addAction(self.actionNew_folder)
        self.tool_bar.addAction(self.actionRename_folder)
        self.tool_bar.addAction(self.actionDelete_folder)
        self.tool_bar.addSeparator()
        self.tool_bar.addAction(self.actionNew_note)
        self.tool_bar.addAction(self.actionRename_note)
        self.tool_bar.addAction(self.actionDelete_note)
        self.tool_bar.addSeparator()
        self.tool_bar.addAction(self.actionHistory)
        self.tool_bar.addAction(self.actionTrash)
        self.tool_bar.addAction(self.actionConfigure)
        toolbar_visible = bool(QSettings().value("mainwindow_toolbar_visible", True, type=bool))
        self.actionShowToolbar.setChecked(toolbar_visible)
        self.tool_bar.setVisible(toolbar_visible)
# ------------------------------------------------------------------
        # search line edits
        self.search_text = LineEdit(self)
        self.search_text.setPlaceholderText(self.tr("Type to search for notes"))
        self.gridLayout.addWidget(self.search_text, 2, 0)

        self.splitter = QSplitter(self.centralwidget)
        self.gridLayout.addWidget(self.splitter, 3, 0)

        # icon providers
        self.folder_icon_provider = FileIconProvider()
        self.note_icon_provider = FileIconProvider()

        self.folder_model = FindFileSystemModel(self)
        self.folder_model.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.folder_fs_model = FileSystemModel(self)
        self.folder_fs_model.setFilter(QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot)
        self.folder_fs_model.setReadOnly(False)
        self.folder_fs_model.setIconProvider(self.folder_icon_provider)
        self.folder_model.setSourceModel(self.folder_fs_model)

        self.note_fs_model = FileSystemModel(self)
        self.note_fs_model.setFilter(QDir.Filter.Files)
        self.note_fs_model.setReadOnly(False)
        self.note_fs_model.setIconProvider(self.note_icon_provider)

        self.find_note_model = FindFileModel(self)

        self.note_model = FindFileSystemModel(self)
        self.note_model.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.note_model.setSourceModel(self.note_fs_model)
        self.note_model.main_window = self
        self.note_model.group_sort = True

        self.folder_view = QListView(self.splitter)
        self.note_view = QListView(self.splitter)

        self.folder_view.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.note_view.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)

        for list_view in (self.folder_view, self.note_view):
            list_view.setContextMenuPolicy(
                Qt.ContextMenuPolicy.CustomContextMenu)
            list_view.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
            list_view.viewport().setAcceptDrops(True)
            list_view.setDropIndicatorShown(True)
            list_view.setDefaultDropAction(Qt.DropAction.CopyAction)
            list_view.setSelectionBehavior(
                QAbstractItemView.SelectionBehavior.SelectRows)

        self.note_view.setDragEnabled(True)
        self.folder_view.setDragEnabled(False)

        if QSettings().value("kinetic_scrolling", False, type=bool):
            QScroller.grabGesture(self.folder_view.viewport(),
                                  QScroller.ScrollerGestureType.TouchGesture)
            QScroller.grabGesture(self.note_view.viewport(),
                                  QScroller.ScrollerGestureType.TouchGesture)

        self.folder_view.setModel(self.folder_model)
        self.note_view.setModel(self.note_model)
        self.note_view.setItemDelegate(NoteGroupDelegate(self))
        self.folder_view.setEditTriggers(
            QAbstractItemView.EditTrigger.EditKeyPressed)
        self.note_view.setEditTriggers(
            QAbstractItemView.EditTrigger.EditKeyPressed)
        self.note_view.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)

        self.note_importer = NoteImporter(self)

        self._group_cache = {}
        self._rebuilding_group_cache = False

        self.make_standard_paths()

        self.actionRename_note.setIconVisibleInMenu(False)

        # open notes collection (weak references)
        self.open_notes = []
        self.shortcut_note_list = []
        self.to_be_renamed_notebook = ""

        # cache of linked-note groups shown in the note list
        self._group_cache = {}
        self._rebuilding_group_cache = False
        self._group_cache_timer = QTimer(self)
        self._group_cache_timer.setInterval(15000)
        self._group_cache_timer.timeout.connect(self._rebuild_group_cache)
        self._group_cache_timer.start()

        self._connect_signals()

        self.write_backup_dir_path()

        watcher = palette_watcher()
        if watcher is not None:
            watcher.paletteChanged.connect(self.refresh_icons)

    # ------------------------------------------------------------------
    def refresh_icons(self):
        """Re-create the icons after the application palette changed."""
        self.setWindowIcon(icon("nobleNote"))
        self.actionConfigure.setIcon(icon("preferences"))
        self.actionTrash.setIcon(icon("trash"))
        self.actionNew_folder.setIcon(icon("newFolder"))
        self.actionRename_folder.setIcon(icon("renameFolder"))
        self.actionDelete_folder.setIcon(icon("deleteFolder"))
        self.actionNew_note.setIcon(icon("newNote"))
        self.actionRename_note.setIcon(icon("renameNote"))
        self.actionDelete_note.setIcon(icon("deleteNote"))
        if self.t_icon is not None:
            self.t_icon.setIcon(icon("nobleNote"))

        # the views ask the icon providers for their icons, refresh them so
        # they pick up the new color
        self.folder_fs_model.setIconProvider(self.folder_icon_provider)
        self.note_fs_model.setIconProvider(self.note_icon_provider)
        self.folder_view.viewport().update()
        self.note_view.viewport().update()
# ------------------------------------------------------------------
    def _connect_signals(self):
        self.folder_view.activated.connect(self.folder_activated_index)
        self.folder_view.clicked.connect(self.folder_activated_index)
        self.folder_view.selectionModel().selectionChanged.connect(
            self.folder_activated_selection)
        self.folder_view.itemDelegate().closeEditor.connect(
            self.folder_rename_finished)
        self.folder_view.customContextMenuRequested.connect(
            self.show_context_menu_folder)
        self.search_text.textChanged.connect(self.find)

        self.note_fs_model.fileRenamed.connect(self.note_rename_finished)
        self.file_watcher.fileChanged.connect(self.create_and_update_recent)

        self.note_view.activated.connect(self.open_note)
        self.note_view.customContextMenuRequested.connect(
            self.show_context_menu_note)
        self.note_view.selectionModel().selectionChanged.connect(
            self.note_activated_selection)
        self.note_view.activated.connect(self.note_activated_index)
        self.note_view.clicked.connect(self.note_activated_index)
        self.note_view.selectionModel().selectionChanged.connect(
            self.enable_note_menu)

        if USE_SYSTEM_TRAY:
            self.t_icon.activated.connect(self.icon_activated)
            self.minimize_restore_action.triggered.connect(self.tray_actions)

        self.actionImport.triggered.connect(self.note_importer.importDialog)
        self.actionQuitFileMenu.triggered.connect(self.quit)
        self.actionTrash.triggered.connect(self.show_backup_window)
        if USE_SYSTEM_TRAY:
            self.action_quit_systray_menu.triggered.connect(self.quit)
        self.actionNew_folder.triggered.connect(self.new_folder)
        self.actionRename_folder.triggered.connect(self.rename_folder)
        self.actionDelete_folder.triggered.connect(self.remove_folder)
        self.actionNew_note.triggered.connect(self.new_note)
        self.actionRename_note.triggered.connect(self.rename_note)
        self.actionDelete_note.triggered.connect(self.remove_note)
        self.action_Cut.triggered.connect(self.get_cut_files)
        self.action_Paste.triggered.connect(self.paste_files)
        self.actionShowToolbar.toggled.connect(self.tool_bar.setVisible)
        self.tool_bar.visibilityChanged.connect(self.actionShowToolbar.setChecked)

        self.actionConfigure.triggered.connect(self.show_preferences)
        self.actionShortcuts.triggered.connect(self.show_shortcuts)
        self.actionAbout.triggered.connect(self.about)
        self.search_text.sendCleared.connect(self.select_folder)

        # moving a note with drag and drop removes it from the recent files
        self.folder_fs_model.droppedAFile.connect(
            self.create_and_update_recent)
        self.folder_fs_model.droppedAFile.connect(
            lambda: self.find(False) if self.search_text.text() else None)

    # ------------------------------------------------------------------
    # notes collection helpers (replacement for QPointer<QWidget> list)
    def _add_open_note(self, note):
        self.open_notes.append(weakref.ref(note))
        note.destroyed.connect(lambda: self._prune_open_notes())
        try:
            note.linkedGroupChanged.connect(self._rebuild_group_cache)
        except (AttributeError, TypeError):
            pass

    @staticmethod
    def _is_alive(widget) -> bool:
        """False for a python wrapper whose C++ object has been deleted."""
        try:
            widget.objectName()
        except RuntimeError:
            return False
        return True

    def _prune_open_notes(self):
        self.open_notes = [ref for ref in self.open_notes
                           if ref() is not None and self._is_alive(ref())]

    def _notes(self):
        """Yield the still-alive Note widgets, pruning the dead references."""
        alive = []
        for ref in self.open_notes:
            widget = ref()
            if widget is not None and self._is_alive(widget):
                alive.append(ref)
                yield widget
        self.open_notes = alive

    def _rebuild_group_cache(self, force=False):
        if self._rebuilding_group_cache:
            return
        if not force and not self.isVisible():
            return
        self._rebuilding_group_cache = True
        try:
            cache = {}
            root = str(QSettings().value("root_path", ""))
            if not root or not os.path.isdir(root):
                self._group_cache = cache
                try:
                    self.note_view.viewport().update()
                except Exception:
                    pass
                return
            uuid_to_path = {}
            for dirpath, _, files in os.walk(root):
                for fname in files:
                    p = os.path.join(dirpath, fname)
                    try:
                        uid = HtmlNoteReader.uuid(p)
                    except Exception:
                        uid = None
                    if uid is not None:
                        uuid_to_path[str(uid)] = p
            settings = QSettings()
            seen_keys = set()
            for uid, path in uuid_to_path.items():
                gk = str(settings.value("linked_note_group/" + uid, "") or "")
                if not gk:
                    gk = uid
                if gk in seen_keys:
                    continue
                raw = settings.value("linked_note_groups/" + gk, [])
                if isinstance(raw, str):
                    raw = [raw]
                group_uuids = [str(x) for x in (raw or []) if str(x)]
                if uid not in group_uuids:
                    group_uuids = [uid] + group_uuids
                seen_keys.add(gk)
                if len(group_uuids) <= 1:
                    continue
                member_paths = []
                for u in group_uuids:
                    mp = uuid_to_path.get(u)
                    if mp is None:
                        try:
                            found = HtmlNoteReader.find_uuid(
                                _uuid.UUID(u), root)
                        except (ValueError, Exception):
                            found = ""
                        mp = found if found else None
                    if mp:
                        member_paths.append(mp)
                if len(member_paths) <= 1:
                    continue
                for i, mp in enumerate(member_paths):
                    cache[mp] = (gk, i, len(member_paths), member_paths)
            self._group_cache = cache
            try:
                self.note_model.sort(0, Qt.SortOrder.AscendingOrder)
            except Exception:
                pass
            try:
                self.note_view.viewport().update()
            except Exception:
                pass
        finally:
            self._rebuilding_group_cache = False

    def group_info(self, path):
        return self._group_cache.get(str(path))

    @staticmethod
    def group_color(group_key):
        h = hashlib.sha256(str(group_key).encode("utf-8")).hexdigest()
        hue = int(h[:4], 16) % 360
        return QColor.fromHsv(hue, 170, 210)

    def select_folder(self):
        if not self.folder_view.selectionModel().selectedIndexes():
            return
        self.folder_activated_index(
            self.folder_view.selectionModel().selectedIndexes()[0])

    def write_backup_dir_path(self):
        """Generates a backup path according to OS and portability."""
        if not QSettings().value("isPortable", False, type=bool):  # not portable
            suffix = str(QSettings().value("root_path", ""))
            suffix = suffix.replace("/", "_")
            locations = QStandardPaths.standardLocations(
                QStandardPaths.StandardLocation.AppLocalDataLocation)
            backup_path = locations[0] if locations else ""
            # reduce an extraordinarily long path, replaces
            # .../nobleNote/nobleNote/... with .../nobleNote/...
            double_ns = "/nobleNote/nobleNote"
            single_ns = "/nobleNote"
            backup_path = QDir.toNativeSeparators(backup_path)
            if double_ns in backup_path.replace("\\", "/"):
                backup_path = backup_path.replace(double_ns, single_ns)
        else:  # portable
            backup_path = QApplication.instance().applicationDirPath()

        QSettings().setValue("backup_dir_path",
                             backup_path + "/" + "backups" + suffix)

    def change_root_index(self):
        for note in list(self._notes()):
            note.close()
        self.open_notes.clear()
        self.write_backup_dir_path()
        self.make_standard_paths()

    def make_standard_paths(self):
        root_path = str(QSettings().value("root_path", ""))
        if not Path(root_path).exists():
            Path(root_path).mkdir(parents=True, exist_ok=True)

        backup_path = str(QSettings().value("backup_dir_path", ""))
        if not Path(backup_path).exists():
            Path(backup_path).mkdir(parents=True, exist_ok=True)

        self.folder_view.setRootIndex(self.folder_model.setRootPath(root_path))

        # make sure there is at least one folder
        dir_list = QDir(root_path).entryList(QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot)
        if not dir_list:
            default_dir_name = self.tr("default")
            QDir(root_path).mkdir(default_dir_name)
            self.note_view.setRootIndex(
                self.note_model.setRootPath(root_path + "/" + default_dir_name))
        else:
            self.note_view.setRootIndex(
                self.note_model.setRootPath(root_path + "/" + dir_list[0]))

        # select the first folder
        if dir_list:
            self.folder_view.selectionModel().select(
                self.folder_model.index(root_path + "/" + dir_list[0]),
                QItemSelectionModel.SelectionFlag.Select)
        self._rebuild_group_cache()

    def enable_note_menu(self, selected, deselected):
        self.actionRename_note.setDisabled(not selected.indexes())
        self.actionDelete_note.setDisabled(not selected.indexes())

    def show_preferences(self):
        if getattr(self, "_pref", None) is None or self._pref is None:
            self._pref = Preferences(self)
            self._pref.pathChanged.connect(self.change_root_index)
            self._pref.kineticScrollingEnabledChanged.connect(
                self.set_kinetic_scrolling_enabled)
            self._pref.recentCountChanged.connect(self.create_and_update_recent)
            self._pref.accepted.connect(self.settings_accepted)
        self._pref.show()

    def settings_accepted(self):
        if not USE_SYSTEM_TRAY:
            return
        try:
            self.icon_creator.noteClicked.disconnect()
        except TypeError:  # no connection yet
            pass
        if QSettings().value("open_notes_from_tray", False, type=bool):
            self.icon_creator.noteClicked.connect(self.open_one_note)
            try:
                self.i_menu.aboutToShow.disconnect()
            except TypeError:
                pass
            self.i_menu.aboutToShow.connect(self._populate_tray_menu_from_notes)
        else:
            self.i_menu.clear()
            try:
                self.i_menu.aboutToShow.disconnect()
            except TypeError:
                pass
            self.i_menu.addAction(self.minimize_restore_action)
            self.i_menu.addAction(self.action_show_manager)
            self.i_menu.addAction(self.action_quit_systray_menu)

    def folder_rename_finished(self, editor, hint):
        selected = self.folder_view.selectionModel().selectedRows()
        if not selected:
            return
        new_notebook_name = str(
            selected[0].data(Qt.ItemDataRole.DisplayRole) or "")
        recent = self._recent_list()
        for i in range(len(recent)):
            file_name = QFileInfo(recent[i]).fileName()
            stripped_path = recent[i]
            stripped_path = stripped_path[:-(len(file_name)
                                           + len(self.to_be_renamed_notebook) + 1)]
            if self.to_be_renamed_notebook not in stripped_path:
                recent[i] = stripped_path + new_notebook_name + "/" + file_name
        QSettings().setValue("Recent_notes", recent)

        # map EndEditHint enum to a Python int comparison
        from PyQt6.QtWidgets import QAbstractItemDelegate
        if not selected[0].isValid() or hint is None:
            return
        try:
            is_revert = (hint == QAbstractItemDelegate.EndEditHint.RevertModelCache)
        except (AttributeError, TypeError):
            is_revert = False
        if not is_revert:  # canceled editing
            curr_folder_path = self.folder_model.filePath(
                self.folder_view.selectionModel().selectedRows()[0])
            self.folder_model.sort(0)
            self.folder_view.setCurrentIndex(
                self.folder_model.index(curr_folder_path))

            # set current folder
            self.note_model.setSourceModel(self.note_fs_model)
            self.note_view.setRootIndex(
                self.note_model.setRootPath(curr_folder_path))

        self.folder_view.scrollTo(
            self.folder_view.selectionModel().selectedRows()[0])

    def closeEvent(self, event):
        if bool(QSettings().value("dont_quit_on_close", False, type=bool)):
            self.hide()
        else:
            QSettings().setValue("mainwindow_size", self.saveGeometry())
            QSettings().setValue("splitter", self.splitter.saveState())

            # close any open note windows (normally not children of this)
            for note in list(self._notes()):
                # capture the file path before closing: close() may delete the
                # underlying C++ object (WA_DeleteOnClose) and make the
                # descriptor unreachable afterwards
                path = None
                try:
                    nd = note.note_descriptor()
                    if nd is not None:
                        path = nd.file_path()
                except RuntimeError:
                    path = None
                try:
                    note.close()
                except RuntimeError:
                    pass
                # close() runs the closeEvent which removes the note from
                # the open notes list, so re-add it here so the notes reopen
                if path:
                    Note.add_to_open_note_list(path)
            QApplication.setQuitOnLastWindowClosed(True)

        super().closeEvent(event)

    def quit(self):
        QSettings().setValue("mainwindow_size", self.saveGeometry())
        QSettings().setValue("mainwindow_toolbar_visible",
                             self.actionShowToolbar.isChecked())
        QApplication.setQuitOnLastWindowClosed(True)
        QApplication.closeAllWindows()
        QApplication.quit()

    def note_is_open(self, path: str) -> bool:
        win = self.note_window(path)
        if win is not None:
            win.activateWindow()  # highlight the note window
            return True
        return False

    def note_window(self, file_path: str):
        uuid_ = HtmlNoteReader.uuid(file_path)
        for note in self._notes():
            if (note.note_descriptor() is not None
                    and note.note_descriptor().uuid() == uuid_
                    and uuid_ is not None):
                return note
            if uuid_ is not None and note.switch_to_uuid(uuid_):
                return note
            if uuid_ is None:
                if QFileInfo(note.note_descriptor().file_path()) == QFileInfo(file_path):
                    return note
        return None

    def open_note(self, index):
        self.open_all_notes()

    def open_all_notes(self):
        indexes = self.note_view.selectionModel().selectedRows()
        for ind in indexes:
            if not ind.isValid():
                ind = self.note_view.currentIndex()
            note_path = self.note_model.filePath(ind)
            if not QFileInfo(note_path).exists():
                QMessageBox.warning(self, self.tr("Note does not exist"),
                                    self.tr("The selected note cannot be opened "
                                            "because it has been moved or "
                                            "renamed!"))
                return
            self.open_one_note(note_path)

    def open_one_note(self, path: str):
        if self.note_is_open(path):
            return

        note = Note(path)
        self._add_open_note(note)
        note.setObjectName(path)
        Note.add_to_open_note_list(path)
        if QSettings().value("kinetic_scrolling", False, type=bool):
            QScroller.grabGesture(note.text_edit().viewport(),
                                  QScroller.ScrollerGestureType.TouchGesture)
        # only show the searchBar if the note contains the search text
        if self.note_model.sourceModel() is self.find_note_model:
            note.set_search_bar_text(self.search_text.text())
        note.show_after_loaded()

        recent_note_list = self._recent_list()
        if path in recent_note_list:
            recent_note_list.remove(path)
        recent_note_list.insert(0, path)
        while (len(recent_note_list)
               > int(QSettings().value("Number_of_recent_Notes", 5))):
            recent_note_list.pop()
        QSettings().setValue("Recent_notes", recent_note_list)
    def new_folder(self):
        path = self.folder_model.rootPath() + "/" + self.tr("new notebook")
        counter = 0
        while Path(path).exists():
            counter += 1
            path = self.folder_model.rootPath() + "/" + \
                self.tr("new notebook (%1)").replace("%1", str(counter))
        idx = self.folder_model.mkdir(self.folder_view.rootIndex(),
                                      QDir(path).dirName())
        if idx.isValid():
            self.folder_view.setCurrentIndex(idx)
            self.folder_view.edit(idx)  # 'open' for rename
        self.folder_model.sort(0)
        if self.folder_view.selectionModel().selectedRows():
            self.folder_view.scrollTo(
                self.folder_view.selectionModel().selectedRows()[0])

    def new_note(self):
        file_path = self.note_model.rootPath() + "/" + self.tr("new note")
        counter = 0
        while Path(file_path).exists():
            counter += 1
            file_path = self.note_model.rootPath() + "/" + \
                self.tr("new note (%1)").replace("%1", str(counter))
        try:
            Path(file_path).touch()
        except OSError:
            return
        idx = self.note_model.index(file_path)
        if idx.isValid():
            self.note_view.setCurrentIndex(idx)
            self.note_view.edit(idx)  # 'open' for rename
        self.note_view.model().sort(0)
        if self.note_view.selectionModel().selectedRows():
            self.note_view.scrollTo(
                self.note_view.selectionModel().selectedRows()[0])

    def rename_folder(self):
        if self.folder_view.selectionModel().selectedRows():
            self.folder_view.edit(
                self.folder_view.selectionModel().selectedRows()[0])
            self.to_be_renamed_notebook = str(
                self.folder_view.selectionModel().selectedRows()[0].data(
                    Qt.ItemDataRole.DisplayRole) or "")

    def rename_note(self):
        if self.note_view.selectionModel().selectedRows():
            self.note_view.edit(self.note_view.selectionModel().selectedRows()[0])

    def remove_folder(self):
        if not self.folder_view.selectionModel().selectedRows():
            return

        root_path = str(QSettings().value("root_path", ""))
        dir_list = QDir(root_path).entryList(QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot)

        # keep at least one folder
        if len(dir_list) == 1:
            QMessageBox.information(
                self, self.tr("Notebook could not be deleted"),
                self.tr("The notebook could not be deleted because one "
                        "notebook must remain"))
            return

        idx = self.folder_view.selectionModel().selectedRows()[0]

        # remove empty folders without prompt else show a yes/abort message box
        if not self.folder_model.rmdir(idx):  # folder not empty
            answer = QMessageBox.warning(
                self, self.tr("Delete Notebook"),
                self.tr('Are you sure you want to delete the notebook "%1" '
                        'and move all containing notes to the trash?')
                .replace("%1", self.folder_model.fileName(idx)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Abort)
            if answer != QMessageBox.StandardButton.Yes:
                return

            # list all files
            path = self.folder_model.filePath(idx)
            file_list = QDir(path).entryList(QDir.Filter.NoDotAndDotDot | QDir.Filter.Dirs | QDir.Filter.Files)

            indexes = []
            for file_name in file_list:
                indexes.append(self.folder_model.index(path + "/" + file_name))

            self.folder_model.copyNotesToBackupDir(indexes)
            self.folder_model.removeList(indexes)

            # try to remove the (now empty?) folder again
            if not self.folder_model.rmdir(idx):
                QMessageBox.warning(
                    self, self.tr("Notebook could not be deleted"),
                    self.tr("The notebook could not be deleted because one or "
                            "more notes inside the notebook could not be "
                            "deleted."))
                return

    def set_kinetic_scrolling_enabled(self, enabled: bool):
        widgets = [self.note_view, self.folder_view]
        for note in self._notes():
            if hasattr(note, "text_edit"):
                widgets.append(note.text_edit())

        for widget in widgets:
            if widget is None:
                continue
            if enabled:
                QScroller.grabGesture(
                    widget.viewport(),
                    QScroller.ScrollerGestureType.TouchGesture)
            else:
                QScroller.ungrabGesture(widget.viewport())

    def show_context_menu_folder(self, pos: QPoint):
        global_pos = self.folder_view.mapToGlobal(pos)
        menu = QMenu(self)
        if not self.folder_view.indexAt(pos).isValid():
            menu.addAction(self.actionNew_folder)
        if self.folder_view.indexAt(pos).isValid():
            menu.addAction(self.actionRename_folder)
            menu.addAction(self.actionDelete_folder)
            if self.shortcut_note_list:
                menu.addSeparator()
                menu.addAction(self.action_Paste)
        menu.exec(global_pos)

    def show_context_menu_note(self, pos: QPoint):
        global_pos = self.note_view.mapToGlobal(pos)
        menu = QMenu(self)

        if (not self.note_view.indexAt(pos).isValid()
                and not (self.note_model.sourceModel() is self.find_note_model)):
            menu.addAction(self.actionNew_note)
            menu.addSeparator()
            menu.addAction(self.action_Paste)
        if self.note_view.indexAt(pos).isValid():
            if len(self.note_view.selectionModel().selectedRows()) == 1:
                menu.addAction(self.actionRename_note)
            else:
                open_all = QAction(self.tr("&Open notes"), menu)
                open_all.triggered.connect(self.open_all_notes)
                menu.addAction(open_all)
            menu.addAction(self.actionDelete_note)

            # show source code menu entry
            if (QSettings().value("show_source", False, type=bool)
                    and len(self.note_view.selectionModel().selectedRows()) == 1):
                show_source = QAction(self.tr("Show &Source"), menu)
                show_source.triggered.connect(self.open_note_source)
                menu.addAction(show_source)
            menu.addSeparator()
            menu.addAction(self.action_Cut)
        menu.exec(global_pos)

    def get_cut_files(self):
        self.shortcut_note_list.clear()

        if self.note_view.hasFocus():
            selected = self.note_view.selectionModel().selectedRows()
            for idx in selected:
                self.shortcut_note_list.append(self.note_model.filePath(idx))

        if self.shortcut_note_list:
            self.action_Paste.setEnabled(True)

        self.note_icon_provider = FileIconProvider()
        self.note_icon_provider.set_cut_files(self.shortcut_note_list)
        self.note_fs_model.setIconProvider(self.note_icon_provider)

        for idx in self.note_view.selectionModel().selectedRows():
            self.note_view.update(idx)

    def paste_files(self):
        if not self.shortcut_note_list:
            return

        copy_error_files = ""
        selected_rows = self.folder_view.selectionModel().selectedRows()
        if not selected_rows:
            return
        target_dir = self.folder_model.filePath(selected_rows[0])
        for note_path in self.shortcut_note_list:
            old_path = Path(note_path)
            new_path = Path(target_dir) / old_path.name
            try:
                shutil.copyfile(str(old_path), str(new_path))
                old_path.unlink(missing_ok=True)  # cut semantics
            except OSError:
                copy_error_files += '"%s"\n' % note_path

        if copy_error_files:
            QMessageBox.critical(
                self, self.tr("Copy error"),
                self.tr("Notes of the same names already exist in this "
                        "notebook:\n\n%1")
                .replace("%1", QDir.toNativeSeparators(copy_error_files)))
        self.shortcut_note_list.clear()
        self.action_Paste.setDisabled(True)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            if self.note_view.hasFocus():
                self.remove_note()
            if self.folder_view.hasFocus():
                self.remove_folder()

        if event.matches(QKeySequence.StandardKey.Cut):
            self.get_cut_files()
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste_files()
        if event.key() == Qt.Key.Key_Escape:
            self.shortcut_note_list.clear()
            self.note_icon_provider = FileIconProvider()
            self.note_fs_model.setIconProvider(self.note_icon_provider)

            rows = set()
            i = 0
            while self.note_view.indexAt(QPoint(0, i)).isValid():
                rows.add(self.note_view.indexAt(QPoint(0, i)))
                i += 1
            for index in rows:
                self.note_view.update(index)

        super().keyPressEvent(event)

    def show_shortcuts(self):
        from .shortcutsdialog import ShortcutsDialog
        ShortcutsDialog(self).exec()

    def about(self):
        from .resources import icon
        version = APP_VERSION
        app_name = QApplication.instance().applicationName() or "nobleNote"

        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("About ") + app_name)
        dialog.setMinimumWidth(480)
        from .windowstate import remember_window_geometry
        remember_window_geometry(dialog, "about")

        outer = QHBoxLayout(dialog)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(20)

        # left: large application icon, vertically centered
        icon_label = QLabel(dialog)
        pix = icon("nobleNote").pixmap(128, 128)
        icon_label.setPixmap(pix)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setMinimumWidth(140)
        outer.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # right: text
        right = QVBoxLayout()
        right.setSpacing(8)
        title = QLabel(dialog)
        title.setText("<h2>%s <span style=\"font-weight:normal;\">%s</span></h2>"
                      % (app_name, version))
        right.addWidget(title)

        body = QLabel(dialog)
        body.setWordWrap(True)
        body.setOpenExternalLinks(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        description = self.tr(
            "%1 is a cross-platform note-taking application. Manage notes in "
            "a simple two-pane layout with notebooks and an integrated rich "
            "text editor; notes are stored in HTML for maximum compatibility "
            "with other applications.").replace("%1", app_name)
        port_text = self.tr(
            "This is the PyQt6 port of the original C++/Qt nobleNote, with "
            "persistent undo history, linked notes shown in one window, an "
            "optional spell checker, autosave and crash recovery.")
        body.setText(
            "<p>%s</p>"
            "<p>%s</p>"
            "<p><b>%s</b><br/>"
            "Washington Indacochea Delgado &lt;linuxfrontier@proton.me&gt;<br/>"
            "%s<br/>"
            "%s</p>"
            "<p><b>%s</b><br/>"
            "<a href=\"https://github.com/wachin/nobleNote\">"
            "https://github.com/wachin/nobleNote</a></p>"
            "<p><b>%s</b><br/>"
            "%s</p>"
            "<p><i>%s</i></p>"
            % (description,
               port_text,
               self.tr("Author"),
               self.tr("PyQt6 port of nobleNote."),
               self.tr("Original authors: Christian Metscher, "
                       "Fabian Deuchler."),
               self.tr("Project"),
               self.tr("Technologies"),
               self.tr("Python 3, PyQt6 / Qt6, SQLite (change history), "
                       "Hunspell (optional spell checking)."),
               self.tr("THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY "
                       "OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT "
                       "LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS "
                       "FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.")))
        right.addWidget(body)
        right.addStretch(1)
        outer.addLayout(right, 1)

        dialog.exec()

    def remove_note(self):
        if not self.note_view.selectionModel().selectedRows():
            return

        names = ""
        file_names = self.note_model.fileNames(
            self.note_view.selectionModel().selectedRows())
        for name in file_names:
            names += '"%s"\n' % name

        num_notes = len(self.note_view.selectionModel().selectedRows())
        selected = self.note_view.selectionModel().selectedRows()

        if self.note_model.allSizeZero(selected):
            # zero size files do not go to the trash
            title = self.tr("Deleting notes")
            text = self.tr("Are you sure you want to permanently delete the "
                           "selected notes?")
        elif num_notes > 1:
            title = self.tr("Delete Multiple Notes")
            text = (self.tr("Are you sure you want to move these %1 notes to "
                            "the trash?\n\n%2")
                    .replace("%1", str(num_notes)).replace("%2", names))
        else:
            title = self.tr("Delete Note")
            text = self.tr("Are you sure you want to move the note %1 to the "
                           "trash?").replace("%1", names)

        if QMessageBox.warning(self, title, text,
                               QMessageBox.StandardButton.Yes
                               | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return

        selected_rows = self.note_view.selectionModel().selectedRows()
        # try to copy the files to be removed into the backup folder
        self.note_model.copyNotesToBackupDir(selected_rows)
        self.note_model.removeList(selected_rows)
        self.create_and_update_recent()

    def create_and_update_recent(self):
        self.menu_Open_recent.clear()
        recent_file_paths = self._recent_list()

        # remove all nonexisting note paths
        cleaned = []
        for path in recent_file_paths:
            if Path(path).exists():
                cleaned.append(path)
        recent_file_paths = cleaned

        # remove note paths that exceed the count from the preferences
        while (len(recent_file_paths)
               > int(QSettings().value("Number_of_recent_Notes", 5))):
            recent_file_paths.pop()
        QSettings().setValue("Recent_notes", recent_file_paths)

        self.file_watcher.addPaths(recent_file_paths)

        self.menu_Open_recent.setDisabled(not recent_file_paths)

        for path in recent_file_paths:
            recent_action = QAction(self.menu_Open_recent)
            recent_action.setText(QFileInfo(path).fileName())
            recent_action.setData(path)
            recent_action.triggered.connect(self.open_recent)
            self.menu_Open_recent.addAction(recent_action)

    def open_recent(self):
        action = self.sender()
        if action is None:
            return
        path = action.data()
        if not path:
            return
        if self.note_is_open(path):
            return
        self.open_one_note(path)

    def open_note_source(self):
        ind = self.note_view.currentIndex()
        file_path = self.note_model.filePath(ind)
        try:
            content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return

        source_window = QMainWindow()
        source_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        text_edit = QTextEdit(source_window)
        text_edit.setReadOnly(True)
        text_edit.setPlainText(content)
        source_window.setCentralWidget(text_edit)

        if QSettings().value("kinetic_scrolling", False, type=bool):
            QScroller.grabGesture(text_edit.viewport(),
                                  QScroller.ScrollerGestureType.TouchGesture)

        search_bar = TextSearchToolbar(text_edit, source_window)
        source_window.addToolBar(search_bar)
        source_window.resize(Note.editor_size())

        self._add_open_note(source_window)
        source_window.show()

    def _recent_list(self) -> list:
        recent = QSettings().value("Recent_notes", [])
        if isinstance(recent, str):
            return [recent]
        return [str(r) for r in (recent or [])]

    def note_rename_finished(self, path: str, old_name: str, new_name: str):
        file_path = self.note_model.filePath(self.note_view.currentIndex())
        win = self.note_window(path + "/" + old_name)
        if win is not None:
            win.setWindowTitle(QFileInfo(path + "/" + new_name).baseName())

        self.note_view.model().sort(0)
        self.note_view.setCurrentIndex(self.note_model.index(file_path))
        if self.note_view.selectionModel().selectedRows():
            self.note_view.scrollTo(
                self.note_view.selectionModel().selectedRows()[0])

        old_path = path + "/" + old_name
        new_path = path + "/" + new_name
        recent = self._recent_list()
        for i in range(len(recent)):
            if os.path.normpath(recent[i]) == os.path.normpath(old_path):
                recent[i] = new_path
        QSettings().setValue("Recent_notes", recent)

    def folder_activated_index(self, selected):
        # clear the search line edit
        self.search_text.clear()

        self.actionNew_note.setEnabled(True)
        self.actionRename_note.setDisabled(True)
        self.actionDelete_note.setDisabled(True)

        self.note_model.setSourceModel(self.note_fs_model)
        self.note_view.setRootIndex(
            self.note_model.setRootPath(self.folder_model.filePath(selected)))

        self.note_view.viewport().setAcceptDrops(True)
        self._rebuild_group_cache()
        try:
            self.note_model.sort(0, Qt.SortOrder.AscendingOrder)
        except Exception:
            pass

    def folder_activated_selection(self, selected, deselected):
        if not selected.indexes():
            return
        self.folder_activated_index(selected.indexes()[0])

    def note_activated_index(self, selected):
        self.actionRename_note.setEnabled(True)
        self.actionDelete_note.setEnabled(True)

    def note_activated_selection(self, selected, deselected):
        if not selected.indexes():
            return
        self.note_activated_index(selected.indexes()[0])

    # ------------------------------------------------------------------
    def icon_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.tray_actions()

    def tray_actions(self):
        if self.isMinimized() or self.isHidden():
            self.showNormal()
        else:
            self.hide()

    def hide_manager(self):
        """Hide the note manager; it stays in the system tray."""
        self.hide()

    def show_manager(self):
        """Show the note manager again from the tray menu."""
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event):
        self.minimize_restore_action.setText(self.tr("&Minimize"))
        if QSettings().contains("mainwindow_size"):
            data = QSettings().value("mainwindow_size", b"")
            if isinstance(data, (bytes, bytearray)):
                from PyQt6.QtCore import QByteArray
                data = QByteArray(data)
            self.restoreGeometry(data)
        if QSettings().contains("splitter"):
            data = QSettings().value("splitter", b"")
            if isinstance(data, (bytes, bytearray)):
                from PyQt6.QtCore import QByteArray
                data = QByteArray(data)
            self.splitter.restoreState(data)

        self.show_open_notes()
        self._rebuild_group_cache()
        super().showEvent(event)

    def show_open_notes(self):
        if not QSettings().contains("open_notes"):
            return
        notes = QSettings().value("open_notes", [])
        if isinstance(notes, str):
            notes = [notes]
        else:
            notes = list(notes or [])
        for path in notes:
            if not self.note_is_open(path) and Path(path).exists():
                note = Note(path)
                self._add_open_note(note)
                note.setObjectName(path)
                note.show_after_loaded()

    def check_recovery(self):
        """Restore automatically the notes left by an unexpected exit.

        A note is restored only when its file is missing or differs from the
        recovery copy, so nothing that is already safe is overwritten.
        Recovery copies that match the note are just deleted.
        """
        try:
            from .recovery import (list_recoveries, restore_recovery,
                                   discard_recovery, recovery_needs_restore,
                                   recovery_dir)
        except Exception:
            return
        entries = list_recoveries()
        if not entries:
            return
        from PyQt6.QtWidgets import QMessageBox
        root_path = str(QSettings().value("root_path", "") or "")
        restored = []
        for entry in entries:
            rpath = recovery_dir() / entry.get("recovery_file", "")
            if recovery_needs_restore(entry):
                title = entry.get("title") or entry.get("recovery_file", "")
                path = restore_recovery(entry, root_path)
                if path and Path(path).exists():
                    if not self.note_is_open(path):
                        note = Note(path)
                        self._add_open_note(note)
                        note.setObjectName(path)
                        note.show_after_loaded()
                        note.text_document.setModified(True)
                    restored.append(str(title))
                # never delete a recovery copy that is still the note file
                try:
                    same = Path(path).resolve() == rpath.resolve()
                except (OSError, TypeError):
                    same = False
                if same:
                    continue
            discard_recovery(entry)
        if restored:
            QMessageBox.information(
                self, self.tr("Notes recovered"),
                self.tr("noblenote closed unexpectedly. These notes were recovered "
                        "automatically:\n\n%1")
                .replace("%1", "\n".join('\"%s\"' % t for t in restored)))

    def hideEvent(self, event):
        self.minimize_restore_action.setText(self.tr("&Restore"))
        super().hideEvent(event)

    def show_backup_window(self):
        if getattr(self, "_backup", None) is None or self._backup is None:
            self._backup = Backup(self)

    def find(self, wait_cursor_enabled=True):
        # disable the note toolbar buttons because the current notes are not
        # longer visible with the findNoteModel
        self.note_view.viewport().setAcceptDrops(False)
        self.note_model.setSourceModel(self.find_note_model)
        self.note_model.clear()  # clear old search results
        self.note_model.findInFiles(self.search_text.text(),
                                    self.search_text.text(),
                                    self.folder_model.rootPath(),
                                    wait_cursor_enabled)
        self.actionNew_note.setDisabled(True)

    def _populate_tray_menu_from_notes(self):
        self.icon_creator.populate_menu(self.i_menu)
        self.i_menu.addSeparator()
        self.i_menu.addAction(self.minimize_restore_action)
        self.i_menu.addAction(self.action_show_manager)
        self.i_menu.addAction(self.action_quit_systray_menu)