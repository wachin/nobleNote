# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Crash recovery: session lock + recovery copies of modified notes.

A recovery copy is written whenever a note is saved.  On a clean close
the copy is deleted; if the application stops unexpectedly the copy
survives.  On the next start, a note whose file is missing or differs
from its recovery copy is restored automatically; the other copies are
discarded.
"""

import contextlib
import hashlib
import json
import os
import shutil
import time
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


def _pid_alive(pid: int) -> bool:
    """True if a process with this pid exists."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _guard_path() -> Path:
    return _config_dir() / "session.lock.guard"


def _acquire_guard(fd: int):
    if os.name == "nt":
        import msvcrt
        while True:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.01)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX)


def _release_guard(fd: int):
    if os.name == "nt":
        import msvcrt
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def _lock_guard():
    """Serialize read-modify-write of session.lock across instances."""
    fd = None
    try:
        _config_dir().mkdir(parents=True, exist_ok=True)
        fd = os.open(_guard_path(), os.O_RDWR | os.O_CREAT, 0o600)
        if os.name == "nt":
            os.lseek(fd, 0, os.SEEK_END)
            if os.lseek(fd, 0, os.SEEK_CUR) == 0:
                os.write(fd, b"\0")
        _acquire_guard(fd)
    except OSError:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
            fd = None
    try:
        yield
    finally:
        if fd is not None:
            try:
                _release_guard(fd)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass


def _read_lock_pids() -> list:
    """Pids listed in session.lock (one per line, old files hold one)."""
    try:
        text = session_lock_path().read_text(encoding="utf-8")
    except OSError:
        return []
    pids = []
    for token in text.split():
        try:
            pids.append(int(token))
        except ValueError:
            pass
    return pids


def _write_lock_pids(pids: list):
    try:
        session_lock_path().write_text(
            "\n".join(str(pid) for pid in pids) + "\n", encoding="utf-8")
    except OSError:
        pass


def _other_instance_unlocked() -> bool:
    own = os.getpid()
    return any(pid != own and _pid_alive(pid) for pid in _read_lock_pids())


def has_other_instance() -> bool:
    """True if another live nobleNote instance is running."""
    with _lock_guard():
        return _other_instance_unlocked()


def is_crashed() -> bool:
    """True if a previous session did not shut down cleanly.

    A lock whose process is still alive belongs to a running instance, not
    to a crashed session.
    """
    with _lock_guard():
        if not session_lock_path().exists():
            return False
        return not any(_pid_alive(pid) for pid in _read_lock_pids())


def create_session_lock():
    with _lock_guard():
        try:
            recovery_dir().mkdir(parents=True, exist_ok=True)
            own = os.getpid()
            pids = [pid for pid in _read_lock_pids()
                    if pid != own and _pid_alive(pid)]
            pids.append(own)
            _write_lock_pids(pids)
        except OSError:
            pass


def _delete_all_recoveries_unlocked():
    try:
        rdir = recovery_dir()
        if rdir.exists():
            for p in rdir.iterdir():
                if p.is_file():
                    p.unlink(missing_ok=True)
            # remove empty dir? keep it
    except OSError:
        pass


def remove_session_lock():
    """Drop this process from the lock; delete the file if no one is left.

    The last instance to quit also removes the recovery copies.
    """
    with _lock_guard():
        try:
            own = os.getpid()
            pids = [pid for pid in _read_lock_pids()
                    if pid != own and _pid_alive(pid)]
            if pids:
                _write_lock_pids(pids)
            else:
                session_lock_path().unlink(missing_ok=True)
                _delete_all_recoveries_unlocked()
        except OSError:
            pass


def cleanup_all_recoveries():
    """Remove every recovery copy (clean shutdown of the last instance).

    While another instance is still running its notes are not safe yet, so
    the copies are kept.
    """
    with _lock_guard():
        if _other_instance_unlocked():
            return
        _delete_all_recoveries_unlocked()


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


def recovery_needs_restore(entry: dict) -> bool:
    """True if the note file is missing or differs from the recovery copy."""
    rpath = recovery_dir() / entry.get("recovery_file", "")
    if not rpath.exists():
        return False
    note_path = entry.get("note_path", "")
    if not note_path:
        return True
    path = Path(note_path)
    if not path.exists():
        return True
    try:
        return rpath.read_bytes() != path.read_bytes()
    except OSError:
        return False


def restore_recovery(entry: dict, fallback_dir: str = "") -> str:
    """Copy the recovery file over the original note path. Returns the path
    to open (original if it existed, else a new file in fallback_dir, else
    the recovery file location)."""
    rpath = recovery_dir() / entry.get("recovery_file", "")
    note_path = entry.get("note_path", "")
    try:
        if note_path and (Path(note_path).parent.exists() or fallback_dir):
            Path(note_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(rpath), note_path)
            return note_path
        if fallback_dir:
            # original path unknown/missing: copy the recovery into the
            # notes folder under its title so it is not lost
            folder = Path(fallback_dir)
            folder.mkdir(parents=True, exist_ok=True)
            stem = str(entry.get("title") or rpath.stem or "recovered")
            target = folder / (stem + ".html")
            counter = 1
            while target.exists():
                counter += 1
                target = folder / ("%s (%d).html" % (stem, counter))
            shutil.copyfile(str(rpath), str(target))
            return str(target)
        return str(rpath)
    except OSError:
        return str(rpath)
