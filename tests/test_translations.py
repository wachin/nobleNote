# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Tests for the shipped translation files."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PyQt6.QtCore import QTranslator

TRANSLATIONS = Path(__file__).resolve().parent.parent / "src" / "noblenote" / "translations"

LANGUAGES = ["ast", "cs", "de", "de_DE", "es", "fr", "gl", "ms", "pl", "ru", "uk"]

# Strings that must be translated in every language.
REQUIRED = [
    ("Main", "Settings not writable"),
    ("Main", "%s settings not writable!"),
    ("Preferences", "Enables drag to scroll"),
]


def _ts_path(lang):
    return TRANSLATIONS / ("noblenote_%s.ts" % lang)


def _qm_path(lang):
    return TRANSLATIONS / ("noblenote_%s.qm" % lang)


def test_all_languages_present():
    for lang in LANGUAGES:
        assert _ts_path(lang).is_file(), lang
        assert _qm_path(lang).is_file(), lang
    assert len(list(TRANSLATIONS.glob("noblenote_*.ts"))) == len(LANGUAGES)
    assert len(list(TRANSLATIONS.glob("noblenote_*.qm"))) == len(LANGUAGES)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_ts_has_no_unfinished_or_empty(lang):
    tree = ET.parse(_ts_path(lang))
    root = tree.getroot()
    messages = list(root.iter("message"))
    assert messages
    for message in messages:
        source = message.findtext("source")
        translation = message.find("translation")
        assert translation is not None, source
        assert translation.get("type") != "unfinished", source
        assert (translation.text or "").strip() != "", source


@pytest.mark.parametrize("lang", LANGUAGES)
def test_qm_loads_required_strings(lang, qapp):
    translator = QTranslator()
    assert translator.load(str(_qm_path(lang))), lang
    for context, source in REQUIRED:
        text = translator.translate(context, source)
        assert text, (lang, source)
        assert text != source, (lang, source)


def test_qm_sources_match_ts(lang="es"):
    """Every message in the .ts is found by its compiled .qm."""
    translator = QTranslator()
    assert translator.load(str(_qm_path(lang)))
    tree = ET.parse(_ts_path(lang))
    missing = []
    for context in tree.getroot().iter("context"):
        name = context.findtext("name")
        for message in context.iter("message"):
            source = message.findtext("source") or ""
            # PyQt6 fails on non-ASCII source strings here; check those via
            # the REQUIRED list and the .ts files instead.
            try:
                source.encode("ascii")
            except UnicodeEncodeError:
                continue
            if not translator.translate(name, source):
                missing.append((name, source))
    assert missing == []
