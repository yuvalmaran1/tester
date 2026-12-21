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
import re
import runpy
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

LOGGER = logging.getLogger("tester.desktop")
LOG_MAX_BYTES = 5_000_000
_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)


def _read_entry_version(entry: Path) -> str:
    """Best-effort read of ``__version__`` from the entry script without importing it."""
    try:
        text = entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    match = _VERSION_RE.search(text)
    return match.group(1).strip() if match else ""


def _shutdown_active_tester(exit_code: int = 0) -> None:
    """Shut down using the active Tester's WebUI exit path, or fall back to os._exit."""
    try:
        from tester.Tester import Tester
        if Tester.request_process_shutdown():
            return
    except Exception:
        pass
    os._exit(exit_code)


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
        self.path = path
        self.file = open(path, "a+b")
        if self.file.seek(0, os.SEEK_END) == 0:
            self.file.write(b"\0")
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise

    def close(self):
        try:
            self.file.close()
        except OSError:
            pass


def _read_pid(pid_path: Path) -> int | None:
    try:
        pid = int(pid_path.read_text(encoding="ascii").strip())
        return pid if pid > 0 and pid != os.getpid() else None
    except (OSError, ValueError):
        return None


def _write_pid(pid_path: Path) -> None:
    try:
        pid_path.write_text(f"{os.getpid()}\n", encoding="ascii")
    except OSError:
        pass


def _remove_pid(pid_path: Path) -> None:
    try:
        pid_path.unlink(missing_ok=True)
    except OSError:
        pass


def _terminate_pid_tree(pid: int) -> bool:
    """Force-terminate a stale process and any children (e.g. probe-rs) on Windows."""
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            timeout=5,
            creationflags=flags,
            check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _acquire_lock_or_recover(lock_path: Path, pid_path: Path, url: str) -> InstanceLock | None:
    """Acquire ``InstanceLock``; if held by a live server return ``None`` (caller opens UI).

    If held by an unresponsive/zombie process, terminate its process tree and
    retry acquiring the lock so the user never needs to reboot to restart.
    """
    try:
        lock = InstanceLock(lock_path)
        _write_pid(pid_path)
        return lock
    except OSError:
        pass

    code, _ = probe(url, timeout=2.0)
    if code is not None:
        return None  # healthy instance already running

    stale_pid = _read_pid(pid_path)
    if stale_pid is not None:
        LOGGER.warning(f"Found unresponsive instance (PID {stale_pid}); terminating stale process tree")
        _terminate_pid_tree(stale_pid)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            try:
                lock = InstanceLock(lock_path)
                _write_pid(pid_path)
                return lock
            except OSError:
                time.sleep(0.15)
    return None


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
        state = (body.get("software") or {}).get("state")
        if state == "modified":
            return "Software modified: not the released version - runs are blocked", "warn"
        status = "Running a test…" if body.get("running") else "Ready"
        return (f"{status} (development build)" if state == "development" else status), "ok"
    if code == 503:
        return f"Not ready: {body.get('error') or 'station setup required'}", "warn"
    return f"Unexpected response (HTTP {code})", "warn"


def _open_folder(path: Path):
    os.startfile(str(path))  # noqa: S606 - Windows only, opens Explorer


def _find_window_icon(entry: Path) -> Path | None:
    """Locate app.ico next to the installed launcher or fall back to the default tester icon."""
    candidates = []
    app_dir = os.environ.get("TESTER_APP_DIR")
    if app_dir:
        candidates.append(Path(app_dir).parent / "app.ico")
    candidates.append(entry.resolve().parent.parent / "app.ico")
    candidates.append(Path(__file__).resolve().parent / "Assets" / "app.ico")
    return next((p for p in candidates if p.is_file()), None)


def _apply_window_icon(root, entry: Path) -> None:
    ico = _find_window_icon(entry)
    if ico is not None:
        try:
            root.iconbitmap(default=str(ico))
        except Exception:
            pass


def run_window(entry: Path, name: str, url: str, data_dir: Path, log_path: Path,
               on_close=None):
    import tkinter as tk
    from tkinter import messagebox, ttk

    tester = TesterThread(entry)
    tester.start()

    initial_version = _read_entry_version(entry)

    def _format_title(ver: str) -> str:
        return f"{name} v{ver}" if ver else name

    root = tk.Tk()
    root.title(_format_title(initial_version))
    root.resizable(False, False)
    _apply_window_icon(root, entry)
    frame = ttk.Frame(root, padding=20)
    frame.pack()
    header_var = tk.StringVar(value=_format_title(initial_version))
    ttk.Label(frame, textvariable=header_var, font=("Segoe UI", 12, "bold")).pack(anchor="w")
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

    closing = threading.Event()
    timers = {"after_id": None, "probe_timer": None}

    def exit_app():
        if closing.is_set():
            return
        if state["running"]:
            if not messagebox.askokcancel(
                f"Exit {name}",
                "A test run is in progress and will be aborted.\n\nStop the tester?",
                parent=root,
            ):
                return
        closing.set()
        if on_close is not None:
            on_close()
        if timers["after_id"] is not None:
            try:
                root.after_cancel(timers["after_id"])
            except tk.TclError:
                pass
            timers["after_id"] = None
        if timers["probe_timer"] is not None:
            timers["probe_timer"].cancel()
            timers["probe_timer"] = None
        try:
            root.quit()
        except tk.TclError:
            pass
        try:
            root.destroy()
        except tk.TclError:
            pass

    ttk.Button(frame, text="Exit", command=exit_app).pack(fill="x", pady=3)
    ttk.Label(frame, text=f"Log: {log_path}", foreground="#94a3b8", wraplength=360).pack(anchor="w", pady=(12, 0))
    root.protocol("WM_DELETE_WINDOW", exit_app)

    results = queue.Queue()
    probing = threading.Event()

    def probe_in_background():
        # Probing blocks briefly; keep it off the UI thread and hand the result back via the queue
        if closing.is_set():
            probing.clear()
            return
        try:
            results.put(probe(url) if tester.is_alive() else (None, None))
        finally:
            probing.clear()

    def tick():
        if closing.is_set():
            return
        try:
            code, body = results.get_nowait()
            update(code, body or {})
        except queue.Empty:
            pass
        if not closing.is_set() and not probing.is_set():
            probing.set()
            t = threading.Timer(1.0, probe_in_background)
            t.daemon = True
            timers["probe_timer"] = t
            t.start()
        if not closing.is_set():
            timers["after_id"] = root.after(200, tick)

    def update(code, body):
        if closing.is_set():
            return
        ver = str(body.get("version") or "").strip()
        if ver:
            title = _format_title(ver)
            if header_var.get() != title:
                header_var.set(title)
                root.title(title)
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

    timers["after_id"] = root.after(200, tick)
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
    result["software"] = ((body or {}).get("software") or {}).get("state")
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
    url = f"http://127.0.0.1:{_port()}/"
    lock_path = data_dir / f"{app_id}.lock"
    pid_path = data_dir / f"{app_id}.pid"
    lock = _acquire_lock_or_recover(lock_path, pid_path, url)
    if lock is None:
        # Healthy instance already running: just bring up its UI
        webbrowser.open(url)
        return 0
    exit_code = 0
    watchdog: dict[str, threading.Timer | None] = {"timer": None}

    def arm_hard_exit(code: int = 0, delay_s: float = 1.5) -> None:
        # Failsafe: if root.mainloop() or cleanup stalls on Windows/pythonw,
        # force-terminate the process anyway after removing the PID/lock files.
        if watchdog["timer"] is not None:
            return
        def _force_exit():
            _remove_pid(pid_path)
            try:
                lock.close()
            except Exception:
                pass
            os._exit(code)
        t = threading.Timer(delay_s, _force_exit)
        t.daemon = True
        watchdog["timer"] = t
        t.start()

    try:
        LOGGER.info(f"Starting {name} ({entry})")
        run_window(entry, name, url, data_dir, log_path, on_close=arm_hard_exit)
    except Exception:
        LOGGER.error("Desktop launcher failed", exc_info=True)
        exit_code = 1
    finally:
        if watchdog["timer"] is not None:
            watchdog["timer"].cancel()
            watchdog["timer"] = None
        try:
            LOGGER.info(f"Exiting (code={exit_code})")
        except Exception:
            pass
        _remove_pid(pid_path)
        try:
            lock.close()
        except Exception:
            pass
        # Flush redirected log stream best-effort; avoid logging.shutdown()
        # which acquires all handler locks and can deadlock with background
        # Flask/Werkzeug/SocketIO threads under pythonw.exe.
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        # Always terminate via the active Tester's shutdown path (same as WebUI Exit),
        # falling back to os._exit(exit_code) so non-daemon Werkzeug/Flask-SocketIO
        # threads can never keep pythonw.exe alive as a zombie process.
        if exit_code == 0:
            _shutdown_active_tester(exit_code)
        else:
            os._exit(exit_code)
