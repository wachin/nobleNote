# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""The Note widget displays the content of a note file."""

import uuid as _uuid
from pathlib import Path

from PyQt6.QtCore import (QByteArray, QDateTime, QEvent, QObject, QRect,
                          QSettings, QSize, Qt, pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QFont, QKeySequence, QPainter,
                         QTextDocument)
from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QInputDialog,
                             QLineEdit, QMainWindow, QMenu, QToolButton, QWidget,
                             QWidgetAction)

from .datetimeutil import create_quid
from .historywindow import HistoryWindow
from .htmlnotereader import HtmlNoteReader
from .htmlnotewriter import HtmlNoteWriter
from .notedescriptor import NoteDescriptor
from .resources import icon, palette_watcher
from .spellchecker import SpellCheck
from .textbrowser import TextBrowser
from .textdocument import TextDocument
from .textformattingtoolbar import TextFormattingToolbar
from .textsearchtoolbar import TextSearchToolbar
from .titlebar import NoteTitleBar, WindowResizeGrips
from .ui.ui_note import Ui_Note
from .undobanner import UndoBanner
from .undohistory import (ENTRY_REDO, ENTRY_RESTORE, ENTRY_UNDO, UndoHistory,
                          one_line)

# The window is frameless (the title bar is drawn by the window itself), so
# without a compositor there is no decoration at all to tell the note apart
# from the desktop behind it: the note draws its own yellow frame.
FRAME_WIDTH = 4
FRAME_COLOR = "#ffd633"


class _FrameStrip(QWidget):
    """One solid yellow edge of the note window frame."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        # clicks belong to the resize grips under the frame
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(FRAME_COLOR))
        painter.end()


class NoteFrame(QObject):
    """Keeps four yellow strips on the edges of a frameless note window.

    The strips are kept above the title bar, the editor and the toolbars so
    that the frame stays visible whatever the window contains.
    """

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window_ = window
        self.strips_ = [_FrameStrip(window) for _ in range(4)]
        window.installEventFilter(self)
        self.reposition()

    def eventFilter(self, obj, event):
        if obj is self.window_ and event.type() in (QEvent.Type.Resize,
                                                    QEvent.Type.Show):
            self.reposition()
        return False

    def reposition(self):
        width = self.window_.width()
        height = self.window_.height()
        if width <= 0 or height <= 0:
            return
        size = FRAME_WIDTH
        rects = (
            QRect(0, 0, width, size),
            QRect(0, 0, size, height),
            QRect(width - size, 0, size, height),
            QRect(0, height - size, width, size),
        )
        for strip, rect in zip(self.strips_, rects):
            strip.setGeometry(rect)
            strip.raise_()


class _ContextMenuIconBar(QWidget):
    """One row of icon buttons shown at the top of the note context menu."""

    def __init__(self, menu: QMenu, entries):
        super().__init__()
        self._menu = menu
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(0)
        for icon_, label, enabled, callback in entries:
            button = QToolButton(self)
            button.setIcon(icon_)
            button.setIconSize(QSize(22, 22))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setAutoRaise(True)
            button.setFixedSize(34, 34)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setEnabled(enabled)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.clicked.connect(
                lambda _checked=False, callback=callback:
                self._run(callback))
            layout.addWidget(button)
        layout.addStretch(1)

    def _run(self, callback):
        callback()
        self._menu.close()


class Note(QMainWindow, Ui_Note):
    # emitted when the linked-note group of this note changes
    linkedGroupChanged = pyqtSignal()

    def __init__(self, file_path: str, parent=None):
        super().__init__(parent)
        self.setupUi(self)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # no native title bar: the formatting toolbar lives in ours
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)

        self.show_after_loading_ = False
        self.text_browser = TextBrowser(self)
        self.text_document = TextDocument(self)
        self.text_browser.setDocument(self.text_document)
        self.spell_check = SpellCheck(self.text_browser, self)
        self.text_browser.undoRequested.connect(self.undo)
        self.text_browser.redoRequested.connect(self.redo)
        self.text_browser.pastePlainRequested.connect(self.paste_plain_text)
        self.text_browser.ensureCursorVisible()
        # tab size 4 (android compatibility)
        self.text_browser.setTabStopDistance(
            self.fontMetrics().boundingRect(" ").width() * 4)

        self.show_hide_toolbars = QAction(self)
        self.show_hide_toolbars.setShortcut(QKeySequence("Ctrl+T"))
        self.show_hide_toolbars.triggered.connect(self.show_or_hide_toolbars)

        self.text_browser.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.text_browser.customContextMenuRequested.connect(
            self.show_context_menu)

        # undo/redo: the window shortcuts show the big reminder and feed the
        # persistent history of the note
        self.undo_action = QAction(icon("undo"), self.tr("&Undo"), self)
        self.undo_action.setShortcuts([QKeySequence.StandardKey.Undo])
        self.undo_action.setToolTip(self.tr("Undo (Ctrl+Z)"))
        self.undo_action.triggered.connect(self.undo)
        self.redo_action = QAction(icon("redo"), self.tr("&Redo"), self)
        self.redo_action.setShortcuts([QKeySequence.StandardKey.Redo,
                                       QKeySequence("Ctrl+Y")])
        self.redo_action.setToolTip(
            self.tr("Redo (Ctrl+Shift+Z or Ctrl+Y)"))
        self.redo_action.triggered.connect(self.redo)
        self.history_action = QAction(self.tr("Change &history…"), self)
        self.history_action.setShortcut(QKeySequence("Ctrl+Shift+H"))
        self.history_action.triggered.connect(self.show_history_window)
        self.shortcuts_action = QAction(
            self.tr("&Keyboard shortcuts"), self)
        self.shortcuts_action.triggered.connect(self.show_shortcuts)
        # keep this note above the other windows, also without a compositor
        self.always_on_top_action = QAction(self.tr("Always on top"), self)
        self.always_on_top_action.setCheckable(True)
        self.always_on_top_action.toggled.connect(self.set_always_on_top)
        self.new_linked_note_action = QAction(
            icon("newNote"), self.tr("&New note in this window…"), self)
        self.new_linked_note_action.triggered.connect(self.create_linked_note)
        self.paste_plain_action = QAction(
            icon("pastePlain"), self.tr("Paste without &formatting"), self)
        self.paste_plain_action.setShortcut(QKeySequence("Ctrl+Shift+V"))
        self.paste_plain_action.setToolTip(
            self.tr("Paste without formatting (Ctrl+Shift+V)"))
        self.paste_plain_action.triggered.connect(self.paste_plain_text)
        for action in (self.undo_action, self.redo_action,
                       self.history_action, self.paste_plain_action):
            self.addAction(action)

        self._history = None
        self._history_window = None
        # notes linked to the note shown in this window (see _refresh_group)
        self._group_uuids = []
        self._group_paths = []
        self._group_index = -1
        self._switching_note = False

        self.toolbar = TextFormattingToolbar(self.text_browser, self)
        self.toolbar.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toolbar.add_history_actions(self.undo_action, self.redo_action)
        self.toolbar.preferencesRequested.connect(self.show_preferences)
        self.toolbar.newNoteRequested.connect(self.create_linked_note)
        self._pref_connected_ = False

        self.title_bar = NoteTitleBar(self, self.toolbar, self)
        self.title_bar.previousRequested.connect(self.show_previous_note)
        self.title_bar.nextRequested.connect(self.show_next_note)
        # Not setMenuWidget: styles such as Breeze call menuBar() when the
        # window shows, which would replace and delete our title bar.
        self.verticalLayout.insertWidget(0, self.title_bar)
        self.windowTitleChanged.connect(self.title_bar.set_title)
        self.title_bar.set_title(self.windowTitle())
        self.resize_grips = WindowResizeGrips(self)

        self.apply_default_font()

        # must be constructed after the TextDocument
        self.note_descriptor_ = NoteDescriptor(file_path, self.text_browser,
                                               self.text_document, self)
        self.text_browser.setReadOnly(self.note_descriptor_.read_only())
        self.text_browser.setTextInteractionFlags(
            self.text_browser.textInteractionFlags()
            | Qt.TextInteractionFlag.LinksAccessibleByMouse)

        self.gridLayout.addWidget(self.text_browser, 0, 0, 1, 1)
        self.banner = UndoBanner(self)
        self.text_browser.setFocus()

        self.search_bar = TextSearchToolbar(self.text_browser, self)
        self.search_bar.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.verticalLayout.insertWidget(1, self.search_bar)
        self.frame = NoteFrame(self)
        self.note_descriptor_.aboutToLoad.connect(self._suspend_history)
        self.note_descriptor_.close.connect(self.close)
        self.text_browser.signalFocusInEvent.connect(
            self.note_descriptor_.state_change)
        self.note_descriptor_.loadFinished.connect(
            self.load_size_and_show, Qt.ConnectionType.QueuedConnection)

        watcher = palette_watcher()
        if watcher is not None:
            watcher.paletteChanged.connect(self.refresh_history_icons)

    # ------------------------------------------------------------------
    def note_descriptor(self) -> NoteDescriptor:
        return self.note_descriptor_

    def text_edit(self):
        return self.text_browser

    def highlight_text(self, the_str: str):
        self.search_bar.highlight_text(the_str)

    def apply_default_font(self):
        """Use the note editor font chosen in the preferences."""
        font = QFont()
        font.setFamily(str(QSettings().value("note_editor_font", "DejaVu Sans")))
        font.setPointSize(int(QSettings().value("note_editor_font_size", 10)))
        self.text_document.setDefaultFont(font)
        self.text_document.use_default_font()

    def apply_spell_check_settings(self):
        """Use the spell checking settings chosen in the preferences."""
        self.spell_check.apply_settings()

    def refresh_history_icons(self):
        """Re-create the undo/redo icons after the palette changed."""
        self.undo_action.setIcon(icon("undo"))
        self.redo_action.setIcon(icon("redo"))
        self.new_linked_note_action.setIcon(icon("newNote"))
        self.paste_plain_action.setIcon(icon("pastePlain"))

    # ------------------------------------------------------------------
    def _suspend_history(self):
        """Do not record the programmatic reload of the note."""
        if self._history is not None:
            self._history.suspend()

    def _init_history(self):
        """Start recording the persistent history once the note is loaded."""
        if self._history is None:
            uuid_ = self.note_descriptor_.uuid()
            path = self.note_descriptor_.file_path()
            if uuid_:
                key = "uuid:" + str(uuid_)
            else:
                key = "path:" + str(Path(path).resolve())
            self._history = UndoHistory(self.text_document, key, path, self)
        else:
            self._history.reset_baseline()

    def _show_history_banner(self, title: str, detail: str = ""):
        self.banner.show_message(title, detail)

    def undo(self):
        if self.note_descriptor_.read_only():
            self._show_history_banner(self.tr("The note is read-only"))
            return
        if not self.text_document.isUndoAvailable():
            self._show_history_banner(self.tr("Nothing to undo"))
            return
        if self._history is not None:
            self._history.mark_next(ENTRY_UNDO)
        self.text_browser.undo()
        if self._history is not None:
            self._history.clear_mark()
            self._history.flush()
        self._show_history_action_banner("undo")

    def redo(self):
        if self.note_descriptor_.read_only():
            self._show_history_banner(self.tr("The note is read-only"))
            return
        if not self.text_document.isRedoAvailable():
            self._show_history_banner(self.tr("Nothing to redo"))
            return
        if self._history is not None:
            self._history.mark_next(ENTRY_REDO)
        self.text_browser.redo()
        if self._history is not None:
            self._history.clear_mark()
            self._history.flush()
        self._show_history_action_banner("redo")

    def _show_history_action_banner(self, kind: str):
        entry = self._history.last_written if self._history else None
        if kind == "undo":
            title = self.tr("Undone")
        else:
            title = self.tr("Redone")
        detail = ""
        if entry is not None:
            snippet = one_line(entry.removed or entry.added, 80)
            if snippet:
                if kind == "undo" and entry.added:
                    detail = self.tr("Restored: «%1»").replace("%1", snippet)
                elif kind == "redo" and entry.added:
                    detail = self.tr("Written: «%1»").replace("%1", snippet)
                else:
                    detail = self.tr("Removed: «%1»").replace("%1", snippet)
        self._show_history_banner(title, detail)

    def paste_plain_text(self):
        """Paste the clipboard as plain text, without the copied format."""
        if self.note_descriptor_.read_only():
            return
        self.text_browser.paste_plain_text()

    def show_history_window(self):
        """Open the window with the whole change history of this note."""
        if self._history is None:
            self._show_history_banner(self.tr("The history is not ready"))
            return
        if self._history_window is None:
            self._history_window = HistoryWindow(
                self._history, self.windowTitle(), self)
            self._history_window.insertRequested.connect(
                self.insert_history_text)
            self._history_window.restoreRequested.connect(
                self.restore_history_point)
        self._history_window.note_title_ = self.windowTitle()
        self._history_window.refresh()
        self._history_window.show()
        self._history_window.raise_()
        self._history_window.activateWindow()

    def insert_history_text(self, text: str):
        if self.note_descriptor_.read_only():
            self._show_history_banner(self.tr("The note is read-only"))
            return
        cursor = self.text_browser.textCursor()
        cursor.insertText(text)
        self.text_browser.setTextCursor(cursor)
        self.text_browser.setFocus()

    def restore_history_point(self, entry_id: int):
        """Put the note back to exactly how it was after a recorded change."""
        if self.note_descriptor_.read_only():
            self._show_history_banner(self.tr("The note is read-only"))
            return
        if not self._history.revert_to(entry_id):
            # changes recorded by an older version have no position: use the
            # snapshot saved with them
            checkpoint = self._history.checkpoint(entry_id)
            if checkpoint is None:
                self._show_history_banner(
                    self.tr("The note could not be restored"),
                    self.tr("Its text no longer matches the recorded "
                            "changes."))
                return
            html, _timestamp = checkpoint
            previous = self._history.begin_external_change()
            self.text_browser.setHtml(html)
            self.text_document.use_default_font()
            self._history.end_external_change(previous, ENTRY_RESTORE)
        self.text_document.setModified(True)
        self._show_history_banner(
            self.tr("Note restored"),
            self.tr("The later changes are still in the history."))

    def show_shortcuts(self):
        """Open the list of all keyboard shortcuts."""
        from .shortcutsdialog import ShortcutsDialog
        ShortcutsDialog(self).exec()

    @staticmethod
    def _main_window():
        """The main window, if the application has one."""
        app = QApplication.instance()
        if app is None:
            return None
        for widget in app.topLevelWidgets():
            if hasattr(widget, "note_view") and hasattr(widget, "show_preferences"):
                return widget
        return None

    def show_preferences(self):
        """Open the program preferences (font family and size live there)."""
        main_window = self._main_window()
        if main_window is not None:
            main_window.show_preferences()
            preference_dialog = getattr(main_window, "_pref", None)
            if preference_dialog is not None and not self._pref_connected_:
                preference_dialog.accepted.connect(self.apply_default_font)
                self._pref_connected_ = True
            return
        # a note window without a main window (e.g. opened from the tray)
        from .preferences import Preferences
        dialog = Preferences(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_default_font()

    # ------------------------------------------------------------------
    def _uuid_key(self) -> str:
        uuid_ = self.note_descriptor_.uuid()
        return "{" + str(uuid_) + "}" if uuid_ else "{}"

    def _always_on_top_key(self) -> str:
        return "Notes/" + self._uuid_key() + "_always_on_top"

    def _apply_always_on_top(self, enabled: bool):
        """Put the window above the others, whatever the window manager."""
        hint = Qt.WindowType.WindowStaysOnTopHint
        if bool(self.windowFlags() & hint) == enabled:
            return
        was_visible = self.isVisible()
        self.setWindowFlag(hint, enabled)
        # changing the flags of a visible window hides it
        if was_visible:
            self.show()
            self.raise_()

    def set_always_on_top(self, enabled: bool):
        self._apply_always_on_top(enabled)
        QSettings().setValue(self._always_on_top_key(), bool(enabled))

    def load_size_and_show(self):
        switching = self._switching_note
        self._switching_note = False
        if not switching:
            size_key = "Notes/" + self._uuid_key() + "_size"
            size = QSettings().value(size_key, Note.editor_size())
            try:
                self.resize(QSize(int(size.width()), int(size.height())))
            except Exception:
                pass
            always_on_top = bool(QSettings().value(
                self._always_on_top_key(), False))
            self.always_on_top_action.blockSignals(True)
            self.always_on_top_action.setChecked(always_on_top)
            self.always_on_top_action.blockSignals(False)
            self._apply_always_on_top(always_on_top)
            if self.show_after_loading_:
                self.show()
            self.restore_window_state()
        self._init_history()
        self._refresh_group()
        self._refresh_linked_navigation()
        if self.search_bar.text():
            self.search_bar.search_line().setFocus()
            self.search_bar.select_next_expression()
            self.search_bar.show()
        else:
            self.search_bar.hide()

    @staticmethod
    def add_to_open_note_list(path: str):
        saved = QSettings().value("open_notes", [])
        if isinstance(saved, str):
            saved = [saved]
        else:
            saved = list(saved or [])
        saved.append(path)
        QSettings().setValue("open_notes", saved)

    @staticmethod
    def editor_size() -> QSize:
        return QSettings().value("note_editor_default_size", QSize(650, 400))

    def save_window_state(self, variant_list):
        uuid_key = variant_list[4]
        QSettings().setValue("Notes/" + uuid_key + "_size", variant_list[0])
        QSettings().setValue("Note_window_and_toolbar/state", variant_list[1])
        QSettings().setValue("Notes/" + uuid_key + "_window_position",
                             variant_list[2])
        QSettings().setValue("Notes/" + uuid_key + "_cursor_position",
                             variant_list[3])
        saved_open_note_list = QSettings().value("open_notes", [])
        if isinstance(saved_open_note_list, str):
            saved_open_note_list = [saved_open_note_list]
        else:
            saved_open_note_list = list(saved_open_note_list or [])
        if variant_list[5] in saved_open_note_list:
            saved_open_note_list.remove(variant_list[5])
        QSettings().setValue("open_notes", saved_open_note_list)

    def restore_window_state(self):
        state = QSettings().value("Note_window_and_toolbar/state", QByteArray())
        if isinstance(state, (bytes, bytearray)):
            state = QByteArray(state)
        self.restoreState(state)

        pos_key = "Notes/" + self._uuid_key() + "_window_position"
        if QSettings().contains(pos_key):
            geometry_data = QSettings().value(pos_key, QByteArray())
            if isinstance(geometry_data, (bytes, bytearray)):
                geometry_data = QByteArray(geometry_data)
            self.restoreGeometry(geometry_data)
        else:  # center in desktop if there's no saved position
            self.move(self.screen().availableGeometry().center()
                      - self.rect().center())

    # ------------------------------------------------------------------
    def keyPressEvent(self, event):
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.text_browser.setTextInteractionFlags(
                Qt.TextInteractionFlag.LinksAccessibleByMouse
                | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            self.text_browser.setReadOnly(self.note_descriptor_.read_only())

        if (event.modifiers() == Qt.KeyboardModifier.ControlModifier
                and event.key() == Qt.Key.Key_F):
            if self.text_browser.textCursor().hasSelection():
                self.search_bar.set_text(
                    self.text_browser.textCursor().selectedText())
            if not self.search_bar.isVisible():
                self.search_bar.setVisible(True)
                self.search_bar.search_line().setFocus()

        if (event.modifiers() == Qt.KeyboardModifier.ControlModifier
                and event.key() == Qt.Key.Key_T):
            self.show_or_hide_toolbars()

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        self.text_browser.setReadOnly(self.note_descriptor_.read_only())
        self.text_browser.setTextInteractionFlags(
            self.text_browser.textInteractionFlags()
            | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------
    def set_search_bar_text(self, the_str: str):
        self.search_bar.set_text(the_str)
        self.search_bar.select_next_expression()
        self.search_bar.setVisible(True)

    def show_context_menu(self, point):
        mime = QApplication.clipboard().mimeData()
        self.paste_plain_action.setEnabled(
            not self.note_descriptor_.read_only() and mime is not None
            and mime.hasText())
        menu = self._create_context_menu(point)
        menu.exec(self.text_browser.viewport().mapToGlobal(point))

    def _delete_selection(self):
        cursor = self.text_browser.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
            self.text_browser.setTextCursor(cursor)

    def _create_context_menu(self, point=None):
        if self.search_bar.isVisible() or self.toolbar.isVisible():
            self.show_hide_toolbars.setText(self.tr("Hide Toolbars"))
        else:
            self.show_hide_toolbars.setText(self.tr("Show Toolbars"))

        if point is None:
            point = self.text_browser.cursorRect().center()
        read_only = self.note_descriptor_.read_only()
        has_selection = self.text_browser.textCursor().hasSelection()
        mime = QApplication.clipboard().mimeData()
        has_text = mime is not None and mime.hasText()
        link = self.text_browser.anchorAt(point)
        can_edit = has_selection and not read_only
        plain_label = self.paste_plain_action.text().replace("&", "")
        entries = [
            (icon("cut"), self.tr("Cut"), can_edit,
             self.text_browser.cut),
            (icon("copy"), self.tr("Copy"), has_selection,
             self.text_browser.copy),
            (icon("paste"), self.tr("Paste"),
             not read_only and self.text_browser.canPaste(),
             self.text_browser.paste),
            (icon("copyLink"), self.tr("Copy link location"), bool(link),
             lambda: QApplication.clipboard().setText(link)),
            (icon("pastePlain"), plain_label, not read_only and has_text,
             self.paste_plain_text),
            (icon("delete"), self.tr("Delete"), can_edit,
             self._delete_selection),
        ]

        menu = QMenu(self)
        bar = _ContextMenuIconBar(menu, entries)
        bar_action = QWidgetAction(menu)
        bar_action.setDefaultWidget(bar)
        menu.addAction(bar_action)
        menu.addSeparator()
        suggestions_marker = menu.addSeparator()
        if not self.spell_check.populate_menu(
                menu, point, insert_before=suggestions_marker):
            menu.removeAction(suggestions_marker)
        menu.addAction(self.undo_action)
        menu.addAction(self.redo_action)
        menu.addSeparator()
        menu.addAction(self.show_hide_toolbars)
        menu.addAction(self.shortcuts_action)
        menu.addAction(self.history_action)
        menu.addAction(self.new_linked_note_action)
        menu.addAction(self.always_on_top_action)
        return menu

    def show_or_hide_toolbars(self):
        if self.search_bar.isVisible() or self.toolbar.isVisible():
            if self.search_bar.isVisible():
                self.search_bar.setVisible(False)
            if self.toolbar.isVisible():
                self.toolbar.setVisible(False)
        else:
            self.search_bar.setVisible(True)
            self.toolbar.setVisible(True)

    def show_after_loaded(self):
        self.show_after_loading_ = True

    # ------------------------------------------------------------------
    # linked notes shown in the same window
    # ------------------------------------------------------------------
    def _group_key_for(self, uuid_str: str) -> str:
        value = QSettings().value("linked_note_group/" + uuid_str, "")
        return str(value or "")

    def _stored_group(self, uuid_str: str):
        """Return (group key, list of note uuids) for the given note uuid."""
        group_key = self._group_key_for(uuid_str)
        settings = QSettings()
        if group_key:
            raw = settings.value("linked_note_groups/" + group_key, [])
        else:
            group_key = uuid_str
            raw = [uuid_str]
        if isinstance(raw, str):
            raw = [raw]
        group = [str(item) for item in (raw or []) if str(item)]
        if uuid_str not in group:
            group.insert(0, uuid_str)
        return group_key, group

    def _refresh_group(self):
        """Resolve the file paths of the notes linked to the current note."""
        descriptor = self.note_descriptor_
        current = descriptor.uuid()
        if current is None:
            self._group_uuids = []
            self._group_paths = []
            self._group_index = -1
            return
        current_uuid = str(current)
        _group_key, uuids = self._stored_group(current_uuid)
        settings = QSettings()
        root = str(settings.value("root_path", "") or "")
        if not root:
            root = str(Path(descriptor.file_path()).parent)
        current_path = descriptor.file_path()
        ids = []
        paths = []
        for uid in uuids:
            if uid == current_uuid:
                ids.append(uid)
                paths.append(current_path)
                continue
            try:
                uuid_obj = _uuid.UUID(uid)
            except ValueError:
                continue
            found = HtmlNoteReader.find_uuid(uuid_obj, root)
            if found:
                ids.append(uid)
                paths.append(found)
        if current_uuid not in ids:
            ids.append(current_uuid)
            paths.append(current_path)
        self._group_uuids = ids
        self._group_paths = paths
        self._group_index = ids.index(current_uuid)

    def _refresh_linked_navigation(self):
        count = len(self._group_paths)
        self.title_bar.set_navigation(
            count > 1,
            self._group_index > 0,
            self._group_index < count - 1)

    def _save_current_cursor(self):
        QSettings().setValue(
            "Notes/" + self._uuid_key() + "_cursor_position",
            self.text_browser.textCursor().position())

    @staticmethod
    def _replace_open_note_path(old_path: str, new_path: str):
        saved = QSettings().value("open_notes", [])
        if isinstance(saved, str):
            saved = [saved]
        else:
            saved = list(saved or [])
        replaced = False
        for index, path in enumerate(saved):
            if path == old_path:
                saved[index] = new_path
                replaced = True
        if not replaced:
            saved.append(new_path)
        QSettings().setValue("open_notes", saved)

    def _disconnect_descriptor(self, descriptor: NoteDescriptor):
        descriptor.blockSignals(True)
        try:
            self.text_document.delayedModificationChanged.disconnect(
                descriptor.state_change)
        except (TypeError, RuntimeError):
            pass
        for signal_, slot in (
                (descriptor.aboutToLoad, self._suspend_history),
                (descriptor.close, self.close),
                (descriptor.loadFinished, self.load_size_and_show),
                (self.text_browser.signalFocusInEvent,
                 descriptor.state_change)):
            try:
                signal_.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        descriptor.deleteLater()

    def _load_note_path(self, file_path: str):
        """Show another note file in this same note window."""
        if not Path(file_path).exists():
            return
        old = self.note_descriptor_
        old.state_change()
        if not old.read_only() and self.text_document.isModified():
            # the descriptor can still be locked right after loading; do not
            # lose what was typed before changing to the other note
            old.save(old.file_path(), old.uuid(), True)
            self.text_document.setModified(False)
            try:
                from .recovery import remove_recovery
                remove_recovery(old.file_path(), old.uuid())
            except Exception:
                pass
        self._save_current_cursor()
        if self._history is not None:
            self._history.detach()
            self._history.deleteLater()
            self._history = None
        if self._history_window is not None:
            self._history_window.close()
            self._history_window = None
        old_path = old.file_path()
        self._disconnect_descriptor(old)
        self._replace_open_note_path(old_path, file_path)

        self._switching_note = True
        self.note_descriptor_ = NoteDescriptor(
            file_path, self.text_browser, self.text_document, self)
        self.text_browser.setReadOnly(self.note_descriptor_.read_only())
        self.note_descriptor_.aboutToLoad.connect(self._suspend_history)
        self.note_descriptor_.close.connect(self.close)
        self.text_browser.signalFocusInEvent.connect(
            self.note_descriptor_.state_change)
        self.note_descriptor_.loadFinished.connect(
            self.load_size_and_show, Qt.ConnectionType.QueuedConnection)

    def show_previous_note(self):
        if self._group_index > 0:
            self._load_note_path(self._group_paths[self._group_index - 1])

    def show_next_note(self):
        if 0 <= self._group_index < len(self._group_paths) - 1:
            self._load_note_path(self._group_paths[self._group_index + 1])

    def switch_to_uuid(self, uuid_) -> bool:
        """Switch this window to a linked note; False if it is not linked."""
        if uuid_ is None:
            return False
        target = str(uuid_)
        if target not in self._group_uuids:
            return False
        index = self._group_uuids.index(target)
        if index != self._group_index:
            self._load_note_path(self._group_paths[index])
        return True

    def _write_new_note_file(self, path: Path, uuid_) -> bool:
        document = QTextDocument()
        now = QDateTime.currentDateTime()
        writer = HtmlNoteWriter(str(path))
        writer.set_document(document)
        writer.set_title(path.name)
        writer.set_uuid(uuid_)
        writer.set_last_change(now)
        writer.set_create_date(now)
        writer.write()
        return path.exists()

    def create_linked_note(self):
        """Create another note and show it in this same window."""
        if self.note_descriptor_.read_only():
            self._show_history_banner(self.tr("The note is read-only"))
            return
        current = self.note_descriptor_.uuid()
        if current is None:
            self._show_history_banner(self.tr("The history is not ready"))
            return
        default_name = self.tr("new note")
        name, accepted = QInputDialog.getText(
            self, self.tr("New note"),
            self.tr("Name of the new note:"),
            QLineEdit.EchoMode.Normal, default_name)
        if not accepted:
            return
        name = name.strip() or default_name
        name = name.replace("/", "-").replace("\\", "-").strip()
        if name in ("", ".", ".."):
            name = default_name
        folder = Path(self.note_descriptor_.file_path()).parent
        path = folder / name
        counter = 1
        while path.exists():
            path = folder / ("%s (%d)" % (name, counter))
            counter += 1
        new_uuid = create_quid()
        try:
            created = self._write_new_note_file(path, new_uuid)
        except OSError:
            created = False
        if not created:
            self._show_history_banner(self.tr("The note could not be created"))
            return
        current_uuid = str(current)
        group_key, group = self._stored_group(current_uuid)
        group.append(str(new_uuid))
        settings = QSettings()
        settings.setValue("linked_note_groups/" + group_key, group)
        for uid in group:
            settings.setValue("linked_note_group/" + uid, group_key)
        self.linkedGroupChanged.emit()
        self._load_note_path(str(path))

    def closeEvent(self, event):
        if self._history is not None:
            self._history.flush()
        if self._history_window is not None:
            self._history_window.close()
        self.note_descriptor_.state_change()
        # clean close: drop the crash-recovery copy for this note
        try:
            from .recovery import remove_recovery
            remove_recovery(self.note_descriptor_.file_path(),
                            self.note_descriptor_.uuid())
        except Exception:
            pass
        # collect everything that requires the gui thread
        variant_list = [self.size(),
                        self.saveState(),
                        self.saveGeometry(),
                        self.text_browser.textCursor().position(),
                        self._uuid_key(),
                        self.note_descriptor().file_path()]
        self.save_window_state(variant_list)
        super().closeEvent(event)