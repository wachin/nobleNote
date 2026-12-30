# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""A dialog with every keyboard shortcut of the program."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout)


class ShortcutsDialog(QDialog):
    """List of the keyboard shortcuts, grouped by area."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Keyboard shortcuts"))
        self.setMinimumWidth(460)
        from .windowstate import remember_window_geometry
        remember_window_geometry(self, "shortcuts")

        layout = QVBoxLayout(self)
        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels([self.tr("Action"), self.tr("Shortcut")])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(
            QTreeWidget.SelectionMode.NoSelection)
        layout.addWidget(self.tree)

        groups = (
            (self.tr("Notes"), (
                (self.tr("New note"), "Ctrl+Shift+N"),
                (self.tr("Rename note"), "Ctrl+Shift+R"),
                (self.tr("Delete note"), "Ctrl+Shift+D"),
                (self.tr("New notebook"), "Ctrl+N"),
                (self.tr("Rename notebook"), "Ctrl+R"),
                (self.tr("Delete notebook"), "Ctrl+D"),
                (self.tr("Cut"), "Ctrl+X"),
                (self.tr("Paste"), "Ctrl+V"),
                (self.tr("Delete"), "Delete"),
                (self.tr("Configure..."), "Ctrl+."),
                (self.tr("Quit"), "Ctrl+Q"),
            )),
            (self.tr("Note editor"), (
                (self.tr("Undo"), "Ctrl+Z"),
                (self.tr("Redo"), "Ctrl+Shift+Z"),
                (self.tr("Redo"), "Ctrl+Y"),
                (self.tr("Paste without formatting"), "Ctrl+Shift+V"),
                (self.tr("Cut"), "Ctrl+X"),
                (self.tr("Copy"), "Ctrl+C"),
                (self.tr("Paste"), "Ctrl+V"),
                (self.tr("Select all"), "Ctrl+A"),
                (self.tr("Find"), "Ctrl+F"),
                (self.tr("Show or hide the toolbars"), "Ctrl+T"),
                (self.tr("Change history…"), "Ctrl+Shift+H"),
                (self.tr("Close the search bar"), "Esc"),
            )),
            (self.tr("Text formatting"), (
                (self.tr("Bold"), "Ctrl+B"),
                (self.tr("Italic"), "Ctrl+I"),
                (self.tr("Underline"), "Ctrl+U"),
                (self.tr("Strike Out"), "Ctrl+S"),
                (self.tr("Hyperlink"), "Ctrl+K"),
                (self.tr("Clear formatting"), "Ctrl+Space"),
                (self.tr("Bullet point"), "Ctrl+Shift+L"),
            )),
        )

        for group_title, rows in groups:
            group_item = QTreeWidgetItem(self.tree, [group_title, ""])
            font = group_item.font(0)
            font.setBold(True)
            group_item.setFont(0, font)
            # a group title is not a shortcut row
            group_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for name, shortcut in rows:
                QTreeWidgetItem(group_item, [name, shortcut])
            group_item.setFirstColumnSpanned(True)

        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
