# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Crash recovery: session lock + recovery copies of modified notes.

A recovery copy is written whenever a note is saved.  On a clean close
the copy is deleted; if the application stops unexpectedly the copy
survives and is offered back on the next start.
"""

import hashlib
import json
import os
import shutil
from pathlib import Path

from PyQt6.QtCore import QSettings


def _config_dir() -> Path:
    file_name = QSettings().fileName()
    if file_name:
        return Path(file_name).parent
    return Path.home() / ".config" / "nobleNote"


def recovery_dir() -> Path:
    return _config_dir() / "recovery"


def session_lock_path() -> Path:
    return _config_dir() / "session.lock"


def is_crashed() -> bool:
    """True if a previous session did not shut down cleanly."""
    return session_lock_path().exists()


def create_session_lock():
    try:
        recovery_dir().mkdir(parents=True, exist_ok=True)
        session_lock_path().write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def remove_session_lock():
    try:
        session_lock_path().unlink(missing_ok=True)
    except OSError:
        pass


def cleanup_all_recoveries():
    """Remove every recovery copy (clean shutdown)."""
    try:
        rdir = recovery_dir()
        if rdir.exists():
            for p in rdir.iterdir():
                if p.is_file():
                    p.unlink(missing_ok=True)
            # remove empty dir? keep it
    except OSError:
        pass


def _recovery_key(note_path: str, uuid_) -> str:
    uuid_str = str(uuid_).strip("{}") if uuid_ is not None else ""
    if uuid_str and uuid_str not in ("", "None", "{}"):
        return uuid_str
    return hashlib.sha1(str(note_path).encode("utf-8")).hexdigest()


def recovery_file_path(note_path: str, uuid_) -> Path:
    return recovery_dir() / (_recovery_key(note_path, uuid_) + ".html")


def _manifest_path() -> Path:
    return recovery_dir() / "manifest.json"


def _load_manifest() -> list:
    path = _manifest_path()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except (OSError, ValueError):
        pass
    return []


def _save_manifest(entries: list):
    try:
        recovery_dir().mkdir(parents=True, exist_ok=True)
        _manifest_path().write_text(
            json.dumps(entries, ensure_ascii=False, indent=2),
            encoding="utf-8")
    except OSError:
        pass


def write_recovery(note_path: str, uuid_, title: str):
    """Write (or refresh) a recovery copy for the given note."""
    try:
        recovery_dir().mkdir(parents=True, exist_ok=True)
        src = Path(note_path)
        if not src.exists():
            return
        rpath = recovery_file_path(note_path, uuid_)
        shutil.copyfile(str(src), str(rpath))
        entries = _load_manifest()
        key = _recovery_key(note_path, uuid_)
        # upsert
        found = False
        for entry in entries:
            if entry.get("key") == key:
                entry["note_path"] = str(note_path)
                entry["title"] = title or entry.get("title", "")
                entry["recovery_file"] = rpath.name
                entry["timestamp"] = _now()
                found = True
                break
        if not found:
            entries.append({
                "key": key,
                "note_path": str(note_path),
                "uuid": str(uuid_).strip("{}") if uuid_ is not None else "",
                "title": title or Path(note_path).name,
                "recovery_file": rpath.name,
                "timestamp": _now(),
            })
        _save_manifest(entries)
    except OSError:
        pass


def remove_recovery(note_path: str, uuid_):
    """Delete the recovery copy for the given note (clean close)."""
    try:
        rpath = recovery_file_path(note_path, uuid_)
        rpath.unlink(missing_ok=True)
        key = _recovery_key(note_path, uuid_)
        entries = [e for e in _load_manifest() if e.get("key") != key]
        _save_manifest(entries)
    except OSError:
        pass


def _now() -> str:
    from datetime import datetime
    return datetime.now().isoformat(timespec="seconds")


def list_recoveries() -> list:
    """Return manifest entries whose recovery file still exists."""
    result = []
    for entry in _load_manifest():
        rpath = recovery_dir() / entry.get("recovery_file", "")
        if rpath.exists():
            result.append(entry)
    # also catch orphan recovery files not in manifest
    try:
        known = {e.get("recovery_file") for e in result}
        for rpath in recovery_dir().glob("*.html"):
            if rpath.name not in known:
                result.append({
                    "key": rpath.stem,
                    "note_path": "",
                    "uuid": rpath.stem,
                    "title": rpath.stem,
                    "recovery_file": rpath.name,
                    "timestamp": "",
                })
    except OSError:
        pass
    return result


def discard_recovery(entry: dict):
    try:
        rpath = recovery_dir() / entry.get("recovery_file", "")
        rpath.unlink(missing_ok=True)
        key = entry.get("key")
        entries = [e for e in _load_manifest() if e.get("key") != key]
        _save_manifest(entries)
    except OSError:
        pass


def restore_recovery(entry: dict) -> str:
    """Copy the recovery file over the original note path. Returns the path
    to open (original if it existed, else the recovery file location)."""
    rpath = recovery_dir() / entry.get("recovery_file", "")
    note_path = entry.get("note_path", "")
    try:
        if note_path and Path(note_path).parent.exists():
            Path(note_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(rpath), note_path)
            return note_path
        # original path unknown/missing: keep recovery file as the note by
        # copying into a new file in the root notes folder is not possible
        # without root_path; fall back to the recovery file itself.
        return str(rpath)
    except OSError:
        return str(rpath)
