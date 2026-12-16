import pytest

from softspoken import paste


def _clipboard_available():
    try:
        paste.snapshot_clipboard()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _clipboard_available(), reason="clipboard unavailable")


def test_set_then_get_text():
    original = paste.snapshot_clipboard()
    try:
        assert paste.set_clipboard_text("héllo Softspoken ✓")
        assert paste.get_clipboard_text() == "héllo Softspoken ✓"
    finally:
        paste.restore_clipboard(original)


def test_snapshot_restore_round_trip():
    original = paste.snapshot_clipboard()
    try:
        assert paste.set_clipboard_text("previous contents", exclude_history=False)
        snap = paste.snapshot_clipboard()
        assert paste.set_clipboard_text("dictated text")
        assert paste.get_clipboard_text() == "dictated text"
        paste.restore_clipboard(snap)
        assert paste.get_clipboard_text() == "previous contents"
    finally:
        paste.restore_clipboard(original)


def test_input_struct_size():
    import ctypes

    assert ctypes.sizeof(paste.INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


def test_no_stall_when_other_thread_set_clipboard():
    import threading
    import time

    original = paste.snapshot_clipboard()
    try:
        t = threading.Thread(target=paste.set_clipboard_text, args=("from thread A",))
        t.start()
        t.join()
        time.sleep(0.1)
        t0 = time.monotonic()
        assert paste.set_clipboard_text("from main")
        assert time.monotonic() - t0 < 0.5
        assert paste.get_clipboard_text() == "from main"
    finally:
        paste.restore_clipboard(original)


def test_no_stall_when_other_process_owns_clipboard():
    import subprocess
    import sys
    import time

    original = paste.snapshot_clipboard()
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import time; from softspoken import paste; paste.set_clipboard_text('X'); print('ready', flush=True); time.sleep(3)"],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert proc.stdout.readline().strip() == "ready"
        t0 = time.monotonic()
        assert paste.set_clipboard_text("Y")
        assert time.monotonic() - t0 < 0.5
        assert paste.get_clipboard_text() == "Y"
    finally:
        proc.kill()
        proc.wait()
        paste.restore_clipboard(original)


def test_restore_on_different_thread():
    import threading

    original = paste.snapshot_clipboard()
    try:
        assert paste.set_clipboard_text("keep me", exclude_history=False)
        snap = paste.snapshot_clipboard()
        assert paste.set_clipboard_text("dictated")
        t = threading.Thread(target=paste.restore_clipboard, args=(snap,))
        t.start()
        t.join()
        assert paste.get_clipboard_text() == "keep me"
    finally:
        paste.restore_clipboard(original)
