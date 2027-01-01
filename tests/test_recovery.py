# nobleNote, a note taking application - PyQt6 port
# Licensed under the MIT license.
"""Tests for the session lock and the recovery copies."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from noblenote import recovery as r

ROOT = Path(__file__).resolve().parent.parent

# Helper run in another process. Args: config_dir action [extra...]
HELPER = r'''
import os, sys, time
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

cfg, action = sys.argv[1], sys.argv[2]
extra = sys.argv[3:]

app = QApplication([])
app.setApplicationName("nobleNote")
app.setOrganizationName("nobleNote")
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, cfg)

from noblenote import recovery as r

if action == "race":
    start = float(extra[0])
    while time.time() < start:
        time.sleep(0.001)
    crash = r.is_crashed()
    r.create_session_lock()
    own = os.getpid()
    assert own in r._read_lock_pids()
    time.sleep(0.1)
    assert own in r._read_lock_pids()
    assert not r.is_crashed()
    r.cleanup_all_recoveries()
    r.remove_session_lock()
    print("ok crash=%s" % crash, flush=True)

elif action == "hold":
    r.create_session_lock()
    note, uuid = extra[0], extra[1]
    r.write_recovery(note, uuid, "nota")
    print("ready", flush=True)
    sys.stdin.readline()
    r.cleanup_all_recoveries()
    r.remove_session_lock()
    print("bye", flush=True)

elif action == "crash":
    r.create_session_lock()
    note, uuid = extra[0], extra[1]
    r.write_recovery(note, uuid, "nota")
    print("ready", flush=True)
    while True:
        time.sleep(0.5)
'''


def _env():
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONPATH"] = str(ROOT / "src")
    return env


def _spawn(config_dir, *args):
    proc = subprocess.Popen(
        [sys.executable, "-c", HELPER, str(config_dir), *args],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, env=_env())
    return proc


def _wait_line(proc):
    line = proc.stdout.readline().strip()
    if not line:
        err = proc.stderr.read()
        raise AssertionError("helper failed: " + err)
    return line


def test_lock_written_with_own_pid(config_dir):
    assert not r.is_crashed()
    r.create_session_lock()
    assert r.session_lock_path().exists()
    assert r._read_lock_pids() == [os.getpid()]
    assert not r.is_crashed()
    r.remove_session_lock()
    assert not r.session_lock_path().exists()


def test_stale_lock_is_a_crash(config_dir):
    r.session_lock_path().parent.mkdir(parents=True, exist_ok=True)
    r.session_lock_path().write_text("99999999\n", encoding="utf-8")
    assert r.is_crashed()
    r.create_session_lock()
    assert os.getpid() in r._read_lock_pids()
    assert 99999999 not in r._read_lock_pids()
    assert not r.is_crashed()


def test_two_instances_do_not_overwrite_each_other(config_dir, tmp_path):
    note = tmp_path / "nota.html"
    note.write_text("<p>x</p>", encoding="utf-8")

    child = _spawn(config_dir, "hold", str(note), "uuid-1")
    assert _wait_line(child) == "ready"
    try:
        # Parent starts while the child is alive.
        assert not r.is_crashed()
        r.create_session_lock()
        pids = r._read_lock_pids()
        assert child.pid in pids and os.getpid() in pids

        # Copies created by the child are kept while this instance is alive.
        assert len(r.list_recoveries()) == 1
        r.cleanup_all_recoveries()
        assert len(r.list_recoveries()) == 1

        # Child quits cleanly: its pid goes away, the parent's stays.
        child.stdin.write("quit\n")
        child.stdin.flush()
        assert _wait_line(child) == "bye"
        child.wait(timeout=10)
        assert r._read_lock_pids() == [os.getpid()]
        assert len(r.list_recoveries()) == 1
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()

    # Last instance quits: lock and recovery copies are removed.
    r.cleanup_all_recoveries()
    r.remove_session_lock()
    assert not r.session_lock_path().exists()
    assert r.list_recoveries() == []


def test_crash_keeps_lock_and_recovery(config_dir, tmp_path):
    note = tmp_path / "nota.html"
    note.write_text("<p>cambio sin guardar</p>", encoding="utf-8")

    child = _spawn(config_dir, "crash", str(note), "uuid-2")
    assert _wait_line(child) == "ready"
    child.kill()
    child.wait(timeout=10)

    # The dead pid stays in the lock and the copy survives.
    assert r.is_crashed()
    entries = r.list_recoveries()
    assert len(entries) == 1
    assert r.recovery_needs_restore(entries[0]) is False

    # If the note changed after the copy was made, the copy must be restored.
    note.write_text("<p>otra version</p>", encoding="utf-8")
    assert r.recovery_needs_restore(entries[0])
    assert r.restore_recovery(entries[0]) == str(note)
    assert note.read_text(encoding="utf-8") == "<p>cambio sin guardar</p>"

    # Next start clears the dead pid but keeps the copy until clean exit.
    r.create_session_lock()
    assert r._read_lock_pids() == [os.getpid()]
    assert len(r.list_recoveries()) == 1
    r.remove_session_lock()
    assert not r.session_lock_path().exists()
    assert r.list_recoveries() == []


def test_concurrent_startup_keeps_all_pids(config_dir, tmp_path):
    note = tmp_path / "nota.html"
    note.write_text("<p>x</p>", encoding="utf-8")
    r.write_recovery(str(note), "uuid-3", "nota")

    start = time.time() + 0.8
    procs = [_spawn(config_dir, "race", str(start)) for _ in range(6)]
    for proc in procs:
        out = proc.stdout.readline().strip()
        err = proc.stderr.read() if not out else ""
        assert proc.wait(timeout=15) == 0, err
        assert out == "ok crash=False"

    assert not r.session_lock_path().exists()
    assert r.list_recoveries() == []


def test_recovery_roundtrip(config_dir, tmp_path):
    note = tmp_path / "nota.html"
    note.write_text("<p>original</p>", encoding="utf-8")
    r.write_recovery(str(note), "uuid-4", "Mi nota")

    entries = r.list_recoveries()
    assert len(entries) == 1
    assert entries[0]["title"] == "Mi nota"
    assert not r.recovery_needs_restore(entries[0])

    # A newer saved version needs restoring.
    note.write_text("<p>cambiada</p>", encoding="utf-8")
    assert r.recovery_needs_restore(entries[0])

    # Restore puts the copy back over the note.
    path = r.restore_recovery(entries[0])
    assert path == str(note)
    assert note.read_text(encoding="utf-8") == "<p>original</p>"
    assert not r.recovery_needs_restore(entries[0])

    # remove_recovery drops copy and manifest entry.
    r.remove_recovery(str(note), "uuid-4")
    assert r.list_recoveries() == []


def test_deleted_note_needs_restore(config_dir, tmp_path):
    note = tmp_path / "nota.html"
    note.write_text("<p>hola</p>", encoding="utf-8")
    r.write_recovery(str(note), "uuid-5", "Nota")
    note.unlink()

    entry = r.list_recoveries()[0]
    assert r.recovery_needs_restore(entry)
    restored = r.restore_recovery(entry)
    assert restored == str(note)
    assert note.read_text(encoding="utf-8") == "<p>hola</p>"

    r.discard_recovery(entry)
    assert r.list_recoveries() == []
