# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""A text edit with custom focus and paste handling."""

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (QDesktopServices, QKeySequence, QTextCharFormat,
                         QTextCursor, QTextDocumentFragment)
from PyQt6.QtWidgets import QApplication, QTextBrowser

from .textdocument import clear_font_overrides


class TextBrowser(QTextBrowser):
    signalFocusInEvent = pyqtSignal()
    signalFocusOutEvent = pyqtSignal()
    undoRequested = pyqtSignal()
    redoRequested = pyqtSignal()
    pastePlainRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.setOpenLinks(False)  # all links are opened in the web browser
        self.anchorClicked.connect(self.open_link_in_browser)

    def keyPressEvent(self, event):
        # QTextEdit handles Ctrl+Z itself, which would bypass the reminder and
        # the history of the note window: report it instead.
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undoRequested.emit()
            event.accept()
            return
        if (event.matches(QKeySequence.StandardKey.Redo)
                or (event.key() == Qt.Key.Key_Y
                    and event.modifiers() == Qt.KeyboardModifier.ControlModifier)):
            self.redoRequested.emit()
            event.accept()
            return
        if (event.key() == Qt.Key.Key_V
                and event.modifiers() == (Qt.KeyboardModifier.ControlModifier
                                          | Qt.KeyboardModifier.ShiftModifier)):
            self.pastePlainRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _trim_selection_trailing(self):
        """Drop trailing spaces and line separators from the selection."""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return
        selected = cursor.selectedText()
        trimmed = selected.rstrip(" \t\u00a0\u2029\u2028\n")
        trailing = len(selected) - len(trimmed)
        if trailing <= 0:
            return
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        cursor.setPosition(start)
        cursor.setPosition(end - trailing, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._trim_selection_trailing()

    def mouseDoubleClickEvent(self, event):
        super().mouseDoubleClickEvent(event)
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return
        selected = cursor.selectedText()
        # Qt may include trailing spaces in a word selection; drop them,
        # like other note editors do, so copying a password does not add
        # an extra space.
        if "\u2029" in selected:
            return
        trimmed = selected.rstrip(" \t\u00a0")
        trailing = len(selected) - len(trimmed)
        if trailing <= 0:
            return
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        cursor.setPosition(start)
        cursor.setPosition(end - trailing, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def focusInEvent(self, event):
        self.signalFocusInEvent.emit()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.signalFocusOutEvent.emit()
        super().focusOutEvent(event)

    def open_link_in_browser(self, link: QUrl):
        QDesktopServices.openUrl(link)

    def insertFromMimeData(self, source):
        """Insert rich text (e.g. pasted web content) as a fragment."""
        cursor_format = self.textCursor().charFormat()
        if source.hasHtml():
            fragment = QTextDocumentFragment.fromHtml(source.html(),
                                                      self.document())
            cursor = self.textCursor()
            start = cursor.selectionStart()
            cursor.beginEditBlock()
            cursor.insertFragment(fragment)
            end = cursor.position()
            # the pasted text keeps its bold, italic, links... but not its
            # own font family or size: it uses the configured editor font
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            clear_font_overrides(cursor)
            cursor.setPosition(end)
            cursor.insertText(" ", cursor_format)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
        else:
            super().insertFromMimeData(source)

    def paste_plain_text(self):
        """Insert the clipboard as plain text, without the copied format."""
        if self.isReadOnly():
            return False
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasText():
            return False
        text = mime.text().replace("\r\n", "\n").replace("\r", "\n")
        cursor = self.textCursor()
        cursor.beginEditBlock()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        cursor.insertText(text, cursor.charFormat())
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        self.setFocus()
        return True

    def slot_set_read_only(self, ro: bool):
        self.setReadOnly(ro)