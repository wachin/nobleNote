# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Tests for reading and writing notes."""

import uuid as _uuid
from pathlib import Path

from PyQt6.QtCore import QDateTime
from PyQt6.QtGui import QTextDocument

from noblenote.htmlnotereader import HtmlNoteReader
from noblenote.htmlnotewriter import HtmlNoteWriter
from noblenote.xmlnotereader import XmlNoteReader
from noblenote.xmlnotewriter import XmlNoteWriter


def test_html_roundtrip(tmp_path, qapp):
    note = tmp_path / "nota.html"
    uid = _uuid.uuid4()
    doc = QTextDocument()
    doc.setHtml("<p>Hola <b>mundo</b></p>")

    writer = HtmlNoteWriter(str(note))
    writer.set_document(doc)
    writer.set_title("Mi nota")
    writer.set_uuid(uid)
    writer.set_last_change(QDateTime.currentDateTime())
    writer.set_create_date(QDateTime.currentDateTime())
    writer.write()

    assert note.exists()
    content = note.read_text(encoding="utf-8")
    assert "Mi nota" in content
    assert str(uid) in content
    assert "<b>mundo</b>" in content or "<span" in content

    reader = HtmlNoteReader(str(note))
    reader.read()
    assert reader.title() == "Mi nota"
    assert reader.uuid() == uid
    assert "Hola" in reader.html() and "mundo" in reader.html()
    assert not reader.last_change().isNull()

    # Static lookups find the same note.
    assert HtmlNoteReader.uuid(str(note)) == uid
    assert HtmlNoteReader.find_uuid(uid, str(tmp_path)) == str(note)
    assert HtmlNoteReader.find_uuid(_uuid.uuid4(), str(tmp_path)) == ""
    assert HtmlNoteReader.title_from_html(str(note)) == "Mi nota"


def test_html_reader_plain_text(tmp_path, qapp):
    note = tmp_path / "plana.txt"
    note.write_text("Una nota sin formato", encoding="utf-8")
    reader = HtmlNoteReader(str(note))
    reader.read()
    assert "Una nota sin formato" in reader.html()
    assert HtmlNoteReader.uuid(str(note)) is None


def test_html_reader_missing_file(tmp_path, qapp):
    reader = HtmlNoteReader(str(tmp_path / "no-existe.html"))
    reader.read()
    assert reader.html() == ""
    assert reader.title() == ""


def test_html_metadata_helpers():
    html = ('<html><head><meta name="uuid" content="1234"/>'
            '<meta name="create-date" content="2026-01-01T10:00:00"/>'
            '</head><body>x</body></html>')
    assert HtmlNoteReader.meta_content(html, "uuid") == "1234"
    assert HtmlNoteReader.meta_content(html, "create-date") == "2026-01-01T10:00:00"
    assert HtmlNoteReader.meta_content(html, "missing") == ""
    assert HtmlNoteReader.meta_content("", "uuid") == ""


class _Frame:
    """Small stand-in for the text frame the XML writer expects."""

    def __init__(self, document):
        self._document = document

    def document(self):
        return self._document


def test_xml_roundtrip(tmp_path, qapp):
    note = tmp_path / "gnote.xml"
    uid = _uuid.uuid4()
    doc = QTextDocument()
    doc.setHtml("<p>Texto <b>en negrita</b></p>")
    doc.setMetaInformation(QTextDocument.MetaInformation.DocumentTitle, "gnote")

    writer = XmlNoteWriter(str(note))
    writer.set_frame(_Frame(doc))
    writer.set_uuid(uid)
    writer.set_last_change(QDateTime.currentDateTime())
    writer.write()

    assert note.exists()
    assert XmlNoteReader.might_be_xml_note(str(note))
    assert XmlNoteReader.uuid(str(note)) == uid

    out_doc = QTextDocument()
    reader = XmlNoteReader(str(note), out_doc)
    reader.read()
    assert reader.title() == "gnote"
    assert reader.uuid() == uid
    assert "Texto" in out_doc.toPlainText()
    assert "en negrita" in out_doc.toPlainText()
    assert not reader.last_change().isNull()

    other = tmp_path / "otra.html"
    other.write_text("<p>no es xml</p>", encoding="utf-8")
    assert not XmlNoteReader.might_be_xml_note(str(other))
