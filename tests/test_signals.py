"""Ctrl-C must quit the GUI even while the Qt event loop is idle.

Regression: Qt blocks inside C++, so a plain Python signal handler never ran
and the app ignored SIGINT (only SIGKILL worked). The fix uses
signal.set_wakeup_fd + a QSocketNotifier, which this test exercises for real
in a subprocess so the test runner's own signal state is never touched.
"""
import os
import subprocess
import sys
import textwrap

SCRIPT = textwrap.dedent("""
    import os
    import signal
    import threading
    import time

    from PySide6.QtWidgets import QApplication

    from crescent.ui.app import _install_quit_signals

    app = QApplication([])
    _install_quit_signals(app)


    def poke():
        # Idle-loop signal: no Python code is running when this arrives.
        time.sleep(0.3)
        os.kill(os.getpid(), signal.SIGINT)


    threading.Thread(target=poke, daemon=True).start()
    rc = app.exec()
    print("EXITED", rc, flush=True)
""")


def test_sigint_quits_idle_event_loop(tmp_path):
    path = tmp_path / "sigint_app.py"
    path.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1")
    proc = subprocess.run([sys.executable, str(path)], capture_output=True,
                          text=True, timeout=60, env=env, check=False)
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert "EXITED 0" in proc.stdout
    # No crash traceback leaks from the signal path.
    assert "KeyboardInterrupt" not in proc.stderr
