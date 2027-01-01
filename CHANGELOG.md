# Changelog

All notable changes to nobleNote. The history of the versions before this port
is still kept in [NEWS](NEWS).

## Unreleased — PyQt6 port

### Added

- Complete port from C++/Qt6 to Python/PyQt6: every `.cpp` file was ported to a
  module in `src/noblenote/`, and the 5 `.ui` forms are ported to
  `src/noblenote/ui/`. The unused XOR helper was removed later.
- Custom frameless title bar with the note title, the formatting toolbar and
  the minimize, maximize and close buttons in a single row. The window can be
  moved and resized from its edges.
- A yellow frame around every note window. The window is frameless, so without
  a compositor nothing separated a note from the desktop behind it; the window
  now draws its own 4 px border.
- Monochrome icons for dark color schemes in `src/noblenote/icons/dark/`; they
  are recolored when the system palette changes.
- Spell checking with Hunspell in the note editor: red wavy underline for
  misspelled words, suggestions and "Add to dictionary" in the context menu
  below the icon row,
  and dictionary selection and toggle in the preferences. It is optional:
  without the Hunspell bindings or dictionaries the editor works as before.
- A big reminder when undoing or redoing, without keyboard shortcuts in the
  message. It is a separate floating window placed beside the note (right,
  left or above it), so it does not cover the text being edited. Undo and redo
  are also buttons in the formatting toolbar and entries in the context menu,
  with light and dark icons.
- "Keyboard shortcuts" in the Help menu of the note manager and in the context
  menu of a note opens a window with every keyboard shortcut, grouped into
  notes, note editor and text formatting.
- "Always on top" in the context menu of a note keeps that note window
  above the other windows, also without a compositor. The choice is saved
  per note and restored when the note opens again.
- The history window and the other dialogs of the program (preferences,
  keyboard shortcuts, trash, about, welcome) have minimize and maximize
  buttons, and they remember their position, size and maximized state in the
  settings file (`Windows/<name>/geometry`), so they reopen where the user
  left them.
- Persistent per-note undo history: every change is stored with its date and
  the removed and added text in a SQLite database next to the settings file,
  so deleted words survive note reloads and restarts. The history window
  (`Ctrl+Shift+H`) lists every change, can copy or insert deleted text, and
  can put the note back to exactly how it was right after any change by
  undoing the later changes one by one; nothing is removed from the history.
- Linked notes in the same window: the gear button and the context menu offer
  "New note in this window…", which asks for a name, creates the note in the
  same notebook and shows it in the current window. Arrows in the title bar
  switch between the linked notes, and the relation is saved per note UUID so
  it survives restarts and renames. Separate note windows still work as before.

### Changed

- The context menu of a note opens with a row of icon-only buttons for Cut,
  Copy, Paste, Copy link location, Paste without formatting and Delete, packed
  to the left like the Windows Explorer context menu. The icons are 22 px in
  34 px buttons, follow the light and dark color scheme, and are enabled only
  when their action is possible. The row has new icons for Copy link location
  and Paste without formatting. Undo and Redo stay as text entries with icons
  below the spelling suggestions, and are no longer duplicated.
- Spelling suggestions in the context menu are for the word under the cursor,
  where the user right-clicked, not for the word at the text cursor.
- Crash recovery is automatic: after an unexpected exit nobleNote compares
each recovery copy with its note file, restores only the notes whose file is
missing or differs from the copy, and deletes the copies that match. It no
longer asks about each note one by one; a single message lists the notes that
were recovered. Recovery copies without a known note path are saved into the
notes folder under their title.
- "Paste without formatting" (`Ctrl+Shift+V`) inserts the clipboard as plain
  text, keeping the editor font and without the colors, fonts or other formats
  copied from web pages. It is also in the context menu of the note, and its
  shortcut is listed in the keyboard shortcuts window.
- The editor font family and size are chosen in Preferences; the formatting
  toolbar makes room for the note title and gets a button to open Preferences.
- Translations regenerated with `pylupdate6 --no-obsolete`. Form strings are
  now extracted from the Python UI code (`translate(...)` calls) instead of the
  original `.ui` files, so they no longer depend on them. The new strings are
  translated into all 11 languages, so no language shows English text for
  the new strings.

### Removed

- The original C++ sources (`src/*.cpp`, `src/*.h`, `nobleNote.pro`,
  `nobleNote.qrc`, `icon.rc`) and the five `.ui` forms, now that the PyQt6 port
  no longer needs them. They remain available at the tag `v1.5.0-cpp`.
- `xorcipher.py`, the unused XOR helper that the C++ version also never used.

### Notes

- The C++ sources and the `.ui` forms were the reference for the port and are
  kept in the `v1.5.0-cpp` tag.
