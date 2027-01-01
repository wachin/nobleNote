# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Shared pytest fixtures: offscreen Qt application and isolated config."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("nobleNote")
    app.setOrganizationName("nobleNote")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    yield app


@pytest.fixture
def config_dir(tmp_path, qapp):
    """Point QSettings at a temporary folder and return it."""
    path = tmp_path / "config"
    path.mkdir()
    QSettings.setPath(QSettings.Format.IniFormat,
                      QSettings.Scope.UserScope, str(path))
    return path
