# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""A big, transient reminder shown next to the note window.

It is used when the note is undone or redone: it tells what happened and,
very prominently, which shortcut redoes or undoes it. It is a separate,
frameless tool window, so it never covers the text of the note being edited:
it sits beside the note window (right, left or above it), on top of the other
windows and without taking the keyboard focus away from the editor.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect,
                             QLabel, QVBoxLayout, QWidget)

_VISIBLE_MS = 3000
_GAP = 8


class UndoBanner(QFrame):
    """A large rounded message shown next to the note window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("UndoBanner")
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(4)

        self.title_label = QLabel(self)
        self.title_label.setObjectName("UndoBannerTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_label = QLabel(self)
        self.detail_label.setObjectName("UndoBannerDetail")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.hint_label = QLabel(self)
        self.hint_label.setObjectName("UndoBannerHint")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        self.hint_label.setTextFormat(Qt.TextFormat.PlainText)

        layout.addWidget(self.title_label)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.hint_label)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 160))
        self.setGraphicsEffect(shadow)

        self.setStyleSheet(
            "#UndoBanner {"
            "  background-color: palette(base);"
            "  border: 3px solid palette(highlight);"
            "  border-radius: 14px;"
            "}"
            "#UndoBannerTitle {"
            "  color: palette(text);"
            "  font-size: 26px;"
            "  font-weight: bold;"
            "}"
            "#UndoBannerDetail {"
            "  color: palette(text);"
            "  font-size: 16px;"
            "}"
            "#UndoBannerHint {"
            "  color: palette(text);"
            "  font-size: 15px;"
            "  font-weight: bold;"
            "}")

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

        window = self._window()
        if window is not None:
            window.installEventFilter(self)

    # ------------------------------------------------------------------
    def _window(self):
        parent = self.parentWidget()
        return parent.window() if parent is not None else None

    def _available_geometry(self, window: QWidget) -> QRect:
        screen = QApplication.screenAt(
            window.mapToGlobal(window.rect().center()))
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return QRect(QPoint(0, 0), QSize(4096, 4096))
        return screen.availableGeometry()

    def show_message(self, title: str, detail: str, hint: str):
        self.title_label.setText(title)
        self.detail_label.setText(detail)
        self.detail_label.setVisible(bool(detail))
        self.hint_label.setText(hint)
        self.hint_label.setVisible(bool(hint))
        self._resize_to_window()
        self.relocate()
        self.show()
        self.raise_()
        self._timer.start(_VISIBLE_MS)

    def _resize_to_window(self):
        window = self._window()
        if window is None:
            return
        avail = self._available_geometry(window)
        available = max(min(window.width() - 48, avail.width() - 48), 240)
        self.setMaximumWidth(available)
        self.adjustSize()
        # long details get a wide box, short messages a compact one
        width = max(min(self.sizeHint().width(), available),
                    min(460, available))
        self.setFixedWidth(width)
        self.adjustSize()

    def relocate(self):
        window = self._window()
        if window is None:
            return
        top_left = window.mapToGlobal(QPoint(0, 0))
        rect = QRect(top_left, window.size())
        avail = self._available_geometry(window)
        width, height = self.width(), self.height()
        if width <= 0 or height <= 0:
            return
        candidates = (
            # to the right of the note, top aligned
            QPoint(rect.right() + 1 + _GAP, rect.top()),
            # to the left of the note, top aligned
            QPoint(rect.left() - width - _GAP, rect.top()),
            # above the note, centered
            QPoint(rect.center().x() - width // 2, rect.top() - height - _GAP),
            # below the note, centered
            QPoint(rect.center().x() - width // 2,
                   rect.bottom() + 1 + _GAP),
        )
        for point in candidates:
            if avail.contains(QRect(point, QSize(width, height))):
                self.move(point)
                return
        # The note fills the screen: use the nearest free corner of the
        # screen instead of covering the center of the note.
        x = max(avail.left(), min(candidates[0].x(),
                                  avail.right() - width + 1))
        y = max(avail.top(), min(rect.top(), avail.bottom() - height + 1))
        self.move(x, y)

    def eventFilter(self, obj, event):
        window = self._window()
        if obj is window:
            if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
                if self.isVisible():
                    self.relocate()
            elif event.type() == QEvent.Type.Hide:
                self.hide()
        return False
