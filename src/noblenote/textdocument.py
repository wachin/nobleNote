# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Re-emits the modificationChanged signal of a QTextDocument after a delay
if the modified property is still set. Does not modify the modified property.
"""

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QTextCursor, QTextDocument, QTextFormat


# Inline font properties that override the font chosen in the preferences.
# Other formatting (bold, italic, colors, links...) is kept.
FONT_OVERRIDE_PROPERTIES = (
    QTextFormat.Property.FontFamilies,
    QTextFormat.Property.FontPointSize,
    QTextFormat.Property.FontPixelSize,
    QTextFormat.Property.FontSizeAdjustment,
)


def clear_font_overrides(cursor: QTextCursor):
    """Remove the explicit font family and size in the cursor selection."""
    document = cursor.document()
    if document is None:
        return
    start = min(cursor.selectionStart(), cursor.selectionEnd())
    end = max(cursor.selectionStart(), cursor.selectionEnd())
    if start == end:
        return
    block = document.findBlock(start)
    while block.isValid() and block.position() <= end:
        # The block char format carries the style of paragraphs without spans
        block_format = block.charFormat()
        changed = False
        for prop in FONT_OVERRIDE_PROPERTIES:
            if block_format.hasProperty(prop):
                block_format.clearProperty(prop)
                changed = True
        if changed:
            position_cursor = QTextCursor(document)
            position_cursor.setPosition(block.position())
            position_cursor.setBlockCharFormat(block_format)
        block_start = block.position()
        block_end = block_start + block.length()
        if block_end > start and block_start < end:
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                fragment_start = fragment.position()
                fragment_end = fragment_start + fragment.length()
                if fragment_start < end and fragment_end > start:
                    char_format = fragment.charFormat()
                    changed = False
                    for prop in FONT_OVERRIDE_PROPERTIES:
                        if char_format.hasProperty(prop):
                            char_format.clearProperty(prop)
                            changed = True
                    if changed:
                        format_cursor = QTextCursor(document)
                        format_cursor.setPosition(max(fragment_start, start))
                        format_cursor.setPosition(
                            min(fragment_end, end),
                            QTextCursor.MoveMode.KeepAnchor)
                        format_cursor.setCharFormat(char_format)
                iterator += 1
        block = block.next()


class TextDocument(QTextDocument):
    delayedModificationChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.delay_ = 2000
        self.timer.setInterval(self.delay_)
        self.timer.setSingleShot(True)
        self.modificationChanged.connect(self.start_stop_timer)
        self.timer.timeout.connect(self.send_delayed_modification_changed)

    def setDelay(self, delay: int):
        self.delay_ = delay

    def delay(self) -> int:
        return self.delay_

    def start_stop_timer(self, modified: bool):
        if modified:
            self.timer.start()
        else:
            self.timer.stop()

    def send_delayed_modification_changed(self):
        if self.isModified():
            self.delayedModificationChanged.emit()

    def has_font_overrides(self) -> bool:
        """Whether some text has its own font family or size."""
        block = self.begin()
        while block.isValid():
            block_format = block.charFormat()
            if any(block_format.hasProperty(prop)
                   for prop in FONT_OVERRIDE_PROPERTIES):
                return True
            iterator = block.begin()
            while not iterator.atEnd():
                char_format = iterator.fragment().charFormat()
                if any(char_format.hasProperty(prop)
                       for prop in FONT_OVERRIDE_PROPERTIES):
                    return True
                iterator += 1
            block = block.next()
        return False

    def use_default_font(self):
        """Drop the font family and size stored in the note text.

        Then all the text uses the font chosen in the preferences again,
        while the other formatting (bold, italic, colors, links...) stays.
        """
        if not self.has_font_overrides():
            return
        undo_enabled = self.isUndoRedoEnabled()
        self.setUndoRedoEnabled(False)
        cursor = QTextCursor(self)
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        clear_font_overrides(cursor)
        cursor.endEditBlock()
        self.setUndoRedoEnabled(undo_enabled)