# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Remember the position, the size and the maximized state of the
program's own windows (history, preferences, shortcuts, trash, about...).

The state is written to the settings file when the window is hidden or
closed and is put back the next time the window is created.
"""

from PyQt6.QtCore import QByteArray, QEvent, QObject, QSettings, Qt


def _geometry_key(name: str) -> str:
    return "Windows/" + name + "/geometry"


class _WindowStateKeeper(QObject):
    """Saves the geometry of a window when it is hidden or closed."""

    def __init__(self, widget, name: str):
        super().__init__(widget)
        self.widget_ = widget
        self.name_ = name
        widget.installEventFilter(self)

    def save(self):
        try:
            QSettings().setValue(_geometry_key(self.name_),
                                 self.widget_.saveGeometry())
        except RuntimeError:  # the widget is already gone
            pass

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Hide, QEvent.Type.Close):
            self.save()
        return False


def remember_window_geometry(widget, name: str, allow_maximize: bool = True):
    """Restore the saved geometry and add minimize/maximize buttons.

    The geometry is saved again every time the window is hidden or closed.
    """
    if allow_maximize:
        flags = widget.windowFlags()
        widget.setWindowFlags(
            flags | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowSystemMenuHint)

    value = QSettings().value(_geometry_key(name))
    if value is not None:
        if isinstance(value, (bytes, bytearray)):
            value = QByteArray(value)
        widget.restoreGeometry(value)

    keeper = _WindowStateKeeper(widget, name)
    widget._geometry_keeper = keeper
    return keeper
