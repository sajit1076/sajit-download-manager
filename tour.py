"""SDM --tour: opens every window, downloads a file with pause and resume, and takes pictures.

Used by .github/workflows/mac-test.yml. SDM_TOUR is the folder for the pictures.
"""
import hashlib, os, re, shutil, subprocess, tempfile, threading, time
import tkinter as tk
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import bridge, dialogs, tools

DATA = hashlib.sha256(b"SDM").digest() * (12 * 1024 * 1024 // 32)
sent = [0]


class Slow(BaseHTTPRequestHandler):
    """A slow file server that supports ranges."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        first, last = 0, len(DATA) - 1
        asked = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if asked:
            first, last = int(asked[1]), min(int(asked[2] or last), last)
        self.send_response(206 if asked else 200)
        if asked:
            self.send_header("Content-Range", f"bytes {first}-{last}/{len(DATA)}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        try:
            for start in range(first, last + 1, 32768):
                chunk = DATA[start:min(start + 32768, last + 1)]
                self.wfile.write(chunk)
                sent[0] += len(chunk)
                time.sleep(0.25)
        except OSError:
            pass  # SDM closed the connection: pause


def run(App):
    pictures = Path(os.environ["SDM_TOUR"])
    pictures.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp())
    server = bridge.Server(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app, errors = App(), []
    app.report_callback_exception = lambda *e: errors.append(e)
    app.base.set(str(temp))
    app.folders = {}
    app.firefox_asked = True  # its window is opened below

    def wait(ready, seconds, what):
        end = time.monotonic() + seconds
        while not ready():
            assert time.monotonic() < end, "waited too long for: " + what
            app.update()
            time.sleep(0.03)

    def pause(seconds):
        end = time.monotonic() + seconds
        wait(lambda: time.monotonic() >= end, seconds + 5, "time")

    def picture(name):
        pause(1.2)
        if tools.MAC:
            subprocess.run(["screencapture", "-x", str(pictures / f"{name}.png")])
        print("picture", name, flush=True)

    def windows():
        return [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]

    def close_windows():
        for w in windows():
            w.destroy()
        pause(0.3)

    try:
        picture("10-main")
        app.add_url_box()
        picture("11-add-url")
        close_windows()

        app.ask({"url": f"http://127.0.0.1:{server.server_port}/sample-file.zip"})
        dialog = windows()[-1]
        wait(lambda: dialog.size.get() != "Checking...", 20, "the file size")
        picture("12-file-info")
        dialog.finish(False)
        wait(lambda: app.current, 10, "the download to start")
        key, item = app.current, app.items[app.current]
        wait(lambda: len(app.job.info.get("done", ())) >= 4, 30, "some pieces")
        picture("13-progress")
        app.toggle(key)
        wait(lambda: item["state"] == "paused" and not app.current, 20, "the pause")
        done = len(item["job"].info["done"])
        picture("14-paused")
        assert 0 < done and item["state"] == "paused", "the pause did not work"
        app.toggle(key)
        wait(lambda: item["state"] == "done", 60, "the resumed download")
        picture("15-complete")
        assert Path(item["path"]).read_bytes() == DATA, "the file is damaged"
        assert sent[0] < len(DATA) * 1.6, "resume started again from zero"
        close_windows()
        picture("16-list")

        dialogs.FirefoxOffer(app, lambda: None)
        picture("165-firefox")
        close_windows()
        app.settings_dialog()
        picture("17-settings")
        app.dark.set(True)
        app.theme()
        picture("18-settings-dark-theme")
        close_windows()
        picture("19-main-dark-theme")
        app.dark.set(False)
        app.theme()
        app.cancel(key, keep_done=False)
        app.close()
        assert not errors, errors
    finally:
        server.shutdown()
        shutil.rmtree(temp, ignore_errors=True)
    print("TOUR PASSED", flush=True)
    return 0
