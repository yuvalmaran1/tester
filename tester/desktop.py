"""
desktop.py
==========
Small desktop window that runs a tester in the background and opens its web UI.

Used by installers built with ``tester.package``; the generated launcher calls
``main(entry, name, app_id)``. The tester script (``entry``) runs exactly as it
would from the command line, in a background thread; the window shows whether the
tester is starting, ready, not ready (with the reason reported by ``GET /req/``) or
stopped, and offers *Open in browser*, *Open data folder* and *Exit*.

Command-line options (for builds and diagnostics)::

    --check        import the tester script without starting it
    --smoke-test   start the tester on a free port, verify the web UI responds, exit
"""
import argparse
import json
import logging
import os
import queue
import runpy
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

LOGGER = logging.getLogger("tester.desktop")
LOG_MAX_BYTES = 5_000_000


def _port() -> int:
    return int(os.environ.get("TESTER_PORT", 5050))


def _data_dir() -> Path:
    path = Path(os.environ.get("TESTER_DATA_DIR") or Path.cwd())
    path.mkdir(parents=True, exist_ok=True)
    return path


class _QuietStatusProbes(logging.Filter):
    """Drop the access-log lines of the window's own once-a-second status probe."""

    def filter(self, record):
        msg = record.getMessage()
        return not (msg.startswith("127.0.0.1 ") and '"GET /req/ ' in msg)


def redirect_output(log_path: Path):
    """Send stdout/stderr to a log file (``pythonw`` has no console)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists() and log_path.stat().st_size > LOG_MAX_BYTES:
        log_path.replace(log_path.with_suffix(".log.1"))
    stream = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = stream
    logging.basicConfig(level=logging.INFO, stream=stream,
                        format="[%(asctime)s] - %(name)s - %(levelname)s - %(message)s")
    logging.getLogger("werkzeug").addFilter(_QuietStatusProbes())


class InstanceLock:
    """Per-station lock so the tester is started only once."""

    def __init__(self, path: Path):
        import msvcrt
        self.file = open(path, "a+b")
        if self.file.seek(0, os.SEEK_END) == 0:
            self.file.write(b"\0")
            self.file.flush()
        self.file.seek(0)
        try:
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.file.close()
            raise

    def close(self):
        self.file.close()


class TesterThread(threading.Thread):
    """Runs the tester script as ``__main__``; it blocks while the web server runs."""

    def __init__(self, entry: Path):
        super().__init__(name="tester", daemon=True)
        self.entry = entry
        self.error = None

    def run(self):
        try:
            runpy.run_path(str(self.entry), run_name="__main__")
            self.error = "The tester exited"
        except BaseException as e:
            LOGGER.error("Tester stopped with an exception", exc_info=True)
            self.error = f"{type(e).__name__}: {e}"


def probe(url: str, timeout: float = 2.0):
    """Query ``GET /req/``. Returns ``(status_code, body_dict)`` or ``(None, None)`` if unreachable."""
    try:
        with urllib.request.urlopen(url + "req/", timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return None, None


def describe(thread_alive: bool, thread_error, code, body):
    """Status line and severity ('info' | 'ok' | 'warn' | 'error') for the window."""
    if not thread_alive:
        return f"Stopped: {thread_error or 'the tester exited'}", "error"
    if code is None:
        return "Starting…", "info"
    if code == 200:
        return ("Running a test…" if body.get("running") else "Ready"), "ok"
    if code == 503:
        return f"Not ready: {body.get('error') or 'station setup required'}", "warn"
    return f"Unexpected response (HTTP {code})", "warn"


def _open_folder(path: Path):
    os.startfile(str(path))  # noqa: S606 - Windows only, opens Explorer


def run_window(entry: Path, name: str, url: str, data_dir: Path, log_path: Path):
    import tkinter as tk
    from tkinter import messagebox, ttk

    tester = TesterThread(entry)
    tester.start()

    root = tk.Tk()
    root.title(name)
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=20)
    frame.pack()
    ttk.Label(frame, text=name, font=("Segoe UI", 12, "bold")).pack(anchor="w")
    ttk.Label(frame, text=url, foreground="#6366f1").pack(anchor="w", pady=(2, 12))
    status = tk.StringVar(value="Starting…")
    status_label = ttk.Label(frame, textvariable=status, wraplength=360, justify="left")
    status_label.pack(anchor="w", pady=(0, 12))
    colors = {"info": "#475569", "ok": "#059669", "warn": "#d97706", "error": "#dc2626"}
    state = {"opened": False, "running": False, "stopped_reported": False}

    def open_browser():
        if not webbrowser.open(url):
            messagebox.showerror(name, f"Could not open a browser. Open {url} manually.", parent=root)

    browser_button = ttk.Button(frame, text="Open in browser", command=open_browser, state="disabled")
    browser_button.pack(fill="x", pady=3)
    ttk.Button(frame, text="Open data folder", command=lambda: _open_folder(data_dir)).pack(fill="x", pady=3)

    def exit_app():
        warning = ("A test run is in progress and will be aborted.\n\n" if state["running"] else "")
        if messagebox.askokcancel(f"Exit {name}", f"{warning}Stop the tester?\n"
                                  "Closing the browser alone leaves the tester running.", parent=root):
            root.destroy()

    ttk.Button(frame, text="Exit", command=exit_app).pack(fill="x", pady=3)
    ttk.Label(frame, text=f"Log: {log_path}", foreground="#94a3b8", wraplength=360).pack(anchor="w", pady=(12, 0))
    root.protocol("WM_DELETE_WINDOW", exit_app)

    results = queue.Queue()
    probing = threading.Event()

    def probe_in_background():
        # Probing blocks briefly; keep it off the UI thread and hand the result back via the queue
        try:
            results.put(probe(url) if tester.is_alive() else (None, None))
        finally:
            probing.clear()

    def tick():
        try:
            code, body = results.get_nowait()
            update(code, body or {})
        except queue.Empty:
            pass
        if not probing.is_set():
            probing.set()
            threading.Timer(1.0, probe_in_background).start()
        root.after(200, tick)

    def update(code, body):
        text, level = describe(tester.is_alive(), tester.error, code, body)
        status.set(text)
        status_label.configure(foreground=colors[level])
        state["running"] = bool(body.get("running"))
        browser_button.configure(state="normal" if code is not None else "disabled")
        if code is not None and not state["opened"] and not os.environ.get("TESTER_NO_BROWSER"):
            state["opened"] = True
            open_browser()
        if not tester.is_alive() and not state["stopped_reported"]:
            state["stopped_reported"] = True
            messagebox.showerror(name, f"{text}\n\nSee {log_path}", parent=root)

    root.after(200, tick)
    root.mainloop()


def smoke_test(entry: Path) -> int:
    """Start the tester on a free port and check its web UI. Returns a process exit code."""
    import tkinter
    tkinter.Tcl().eval("info patchlevel")  # bundled Tcl/Tk is loadable

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    os.environ["TESTER_PORT"] = str(port)
    url = f"http://127.0.0.1:{port}/"
    tester = TesterThread(entry)
    tester.start()
    deadline = time.monotonic() + 90
    code = body = None
    while time.monotonic() < deadline and tester.is_alive():
        code, body = probe(url)
        if code is not None:
            break
        time.sleep(0.5)
    result = {"port": port, "req_status": code, "error": tester.error}
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            result["index"] = r.status
            ok_index = r.status == 200 and b"<html" in r.read().lower()
    except OSError as e:
        result["index"] = str(e)
        ok_index = False
    result["ready"] = code == 200
    if body and code == 503:
        result["not_ready_reason"] = body.get("error")
    print(json.dumps(result), flush=True)
    return 0 if ok_index and code in (200, 503) else 1


def main(entry, name: str, app_id: str, argv=None) -> int:
    parser = argparse.ArgumentParser(prog=name)
    parser.add_argument("--check", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    entry = Path(entry)

    if args.check:
        runpy.run_path(str(entry), run_name="__check__")
        return 0
    if args.smoke_test:
        return smoke_test(entry)

    data_dir = _data_dir()
    log_path = data_dir / "logs" / f"{app_id}.log"
    redirect_output(log_path)
    url = f"http://localhost:{_port()}/"
    try:
        lock = InstanceLock(data_dir / f"{app_id}.lock")
    except OSError:
        # Already running: just bring up its UI
        webbrowser.open(url)
        return 0
    try:
        LOGGER.info(f"Starting {name} ({entry})")
        run_window(entry, name, url, data_dir, log_path)
    except Exception:
        LOGGER.error("Desktop launcher failed", exc_info=True)
        raise
    finally:
        lock.close()
    LOGGER.info("Exiting")
    # The web server thread cannot be stopped cleanly; results are already committed
    os._exit(0)
