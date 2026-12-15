# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Note window form (equivalent of ui/note.ui)."""

from PyQt6.QtCore import QCoreApplication, Qt
from PyQt6.QtWidgets import QGridLayout, QMainWindow, QVBoxLayout, QWidget

from ..resources import icon

translate = QCoreApplication.translate


class Ui_Note:
    def setupUi(self, note_window: QMainWindow):
        note_window.setWindowTitle(translate("Note", "Note-Editor"))
        note_window.setWindowIcon(icon("nobleNote"))

        self.centralwidget = QWidget(note_window)
        self.verticalLayout = QVBoxLayout(self.centralwidget)
        self.verticalLayout.setObjectName("verticalLayout")
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self.verticalLayout.setSpacing(0)
        self.gridLayout = QGridLayout()
        self.gridLayout.setObjectName("gridLayout")
        # no top margin: the editor sits right under the title bar
        self.gridLayout.setContentsMargins(9, 0, 9, 9)
        self.verticalLayout.addLayout(self.gridLayout)
        note_window.setCentralWidget(self.centralwidget)

    def retranslateUi(self, note_window: QMainWindow):
        pass