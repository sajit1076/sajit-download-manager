"""SDM --tour: uses the whole program with a test server, and takes pictures on a Mac.

Pause and resume, several downloads together, errors, expired links, cookies, many links, all windows.
SDM_TOUR is the folder for the pictures.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading, time
import tkinter as tk
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import bridge, dialogs, tools

MEGA = 1024 * 1024
DATA = b"".join(hashlib.sha256(str(i).encode()).digest() for i in range(12 * MEGA // 32))


class Site(BaseHTTPRequestHandler):
    """Ranges, slow answers, errors, an expired link and a file behind a login."""
    sent, busy, down, dead = 0, set(), False, False

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        data = DATA if "sample" in path else DATA[:3 * MEGA] if "small" not in path else DATA[:200000]
        if "other" in path:
            data = DATA[MEGA:4 * MEGA]
        if Site.down and "flaky" in path:
            return self.send_error(503)
        if Site.dead and "old" in self.path:
            return self.send_error(403)
        if "private" in path and ("sid=secret" not in self.headers.get("Cookie", "")
                                  or "members" not in self.headers.get("Referer", "")):
            return self.send_error(403)
        first, last = 0, len(data) - 1
        asked = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if asked:
            first, last = int(asked[1]), min(int(asked[2] or last), last)
        self.send_response(206 if asked else 200)
        if asked:
            self.send_header("Content-Range", f"bytes {first}-{last}/{len(data)}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        try:
            for start in range(first, last + 1, 32768):
                if Site.down and "flaky" in path or Site.dead and "old" in self.path:
                    return self.connection.close()
                chunk = data[start:min(start + 32768, last + 1)]
                self.wfile.write(chunk)
                Site.sent += len(chunk)
                time.sleep(0 if "small" in path else 0.25 if "sample" in path else 0.12)
        except OSError:
            pass  # SDM closed the connection: pause


def run(App):
    pictures = Path(os.environ["SDM_TOUR"])
    pictures.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp())
    server = bridge.Server(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{server.server_port}/"
    main = sys.modules[App.__module__]
    main.RETRY = (1, 1, 1, 1)
    app, errors = App(), []
    app.report_callback_exception = lambda *e: errors.append(e)
    app.base.set(str(temp))
    app.folders = {}
    app.offer_firefox = lambda: None  # its window is opened below
    app.first_guide = app.auto_check = lambda: None

    def wait(ready, seconds, what):
        end = time.monotonic() + seconds
        while not ready():
            assert time.monotonic() < end, "waited too long for: " + what + f" {errors}"
            app.update()
            time.sleep(0.02)

    def pause(seconds):
        end = time.monotonic() + seconds
        wait(lambda: time.monotonic() >= end, seconds + 5, "time")

    def picture(name):
        pause(1.2 if tools.MAC else 0.2)
        if tools.MAC:
            subprocess.run(["screencapture", "-x", str(pictures / f"{name}.png")])
        print("picture", name, flush=True)

    def windows(kind=tk.Toplevel):
        return [w for w in app.winfo_children() if isinstance(w, kind)]

    def close_windows():
        for w in windows():
            w.destroy()
        pause(0.2)

    def add(name, **extra):
        url = site + name
        key = app.add_item(url, True, name.split("?")[0].split("/")[-1], str(temp), "", "", "waiting", **extra)
        app.running = True
        return key, app.items[key]

    def finished(item, data):
        wait(lambda: item["state"] == "done", 60, item["name"] + " " + item["status"])
        assert Path(item["path"]).read_bytes() == data, "damaged: " + item["path"]

    try:
        picture("10-main")
        app.add_url_box()
        picture("11-add-links")
        close_windows()

        # one file: window, pause, resume
        app.ask({"url": site + "sample-file.zip"})
        dialog = windows(dialogs.FileInfo)[-1]
        wait(lambda: dialog.size.get() != "Checking...", 20, "the file size")
        picture("12-file-info")
        dialog.finish(False)
        wait(lambda: app.jobs, 10, "the download to start")
        key = next(iter(app.jobs))
        item = app.items[key]
        wait(lambda: len(app.jobs[key].info.get("done", ())) >= 4, 30, "some pieces")
        picture("13-progress")
        app.toggle(key)
        wait(lambda: item["state"] == "paused" and not app.jobs, 20, "the pause")
        picture("14-paused")
        app.toggle(key)
        finished(item, DATA)
        picture("15-complete")
        assert Site.sent < len(DATA) * 1.6, "resume started again from zero"
        close_windows()
        print("ok pause and resume", flush=True)

        # three together, the fourth waits; two have the same name
        four = [add("a/file.bin"), add("other/file.bin"), add("c.bin"), add("d.bin")]
        wait(lambda: len(app.jobs) == 3, 10, "three downloads together")
        assert four[3][1]["state"] == "waiting"
        pause(1)
        picture("16-three-together")
        for (key, item), data in zip(four, (DATA[:3 * MEGA], DATA[MEGA:4 * MEGA], DATA[:3 * MEGA], DATA[:3 * MEGA])):
            finished(item, data)
        assert four[0][1]["path"] != four[1][1]["path"]
        close_windows()
        print("ok three together", flush=True)

        # the server goes away for a while
        key, item = add("flaky.bin")
        wait(lambda: key in app.jobs and app.jobs[key].info.get("done"), 20, "the first piece")
        Site.down = True
        wait(lambda: item["state"] == "waiting", 60, "the wait for a new try")
        wait(lambda: "Trying again" in app.table.set(key, "status") or item["state"] == "active", 5, "the countdown")
        Site.down = False
        finished(item, DATA[:3 * MEGA])
        close_windows()
        print("ok tries again by itself", flush=True)

        # the link expires, another file is refused, the new link goes on
        key, item = add("movie.bin?link=old")
        wait(lambda: key in app.jobs and len(app.jobs[key].info.get("done", ())) >= 2, 20, "two pieces")
        Site.dead = True
        wait(lambda: item["state"] == "failed", 60, "the expired link")
        assert "New link" in item["status"], item["status"]
        app.table.selection_set(key)
        app.ask_new_link()
        picture("161-new-link")
        for name, good in (("small.bin", False), ("movie.bin?link=new", True)):
            answered, reply = threading.Event(), {}
            app.ask({"url": site + name, "direct": True, "auth": None}, answered, reply)
            wait(answered.is_set, 20, "the check of the new link")
            assert reply["ok"] is good, name
        before = Site.sent
        finished(item, DATA[:3 * MEGA])
        assert Site.sent - before < 2.9 * MEGA, "the new link started from zero"
        close_windows()
        print("ok new link", flush=True)

        # a file behind a login: only with the browser's cookies, which are not written to disk
        auth = bridge.clean_auth({"referer": site + "members", "cookies": [
            {"name": "sid", "value": "secret", "domain": "127.0.0.1", "hostOnly": True, "path": "/"}]})
        key, item = add("private-small.bin")
        wait(lambda: item["state"] == "failed", 30, "the refusal")
        key, item = add("private-small.bin", auth=auth)
        app.save_history()
        assert "secret" not in main.ui.HISTORY.read_text(encoding="utf-8")
        finished(item, DATA[:200000])
        close_windows()
        print("ok login", flush=True)

        # many links from a text
        text = " and ".join(f"{site}small-{i}.bin" for i in range(5))
        app.add_links(dialogs.find_links(text + "\n" + text))
        box = windows(dialogs.Links)[0]
        picture("162-many-links")
        before = set(app.items)
        box.finish(False)
        new = [app.items[k] for k in app.items if k not in before]
        assert len(new) == 5
        for item in new:
            finished(item, DATA[:200000])
        assert not windows(), "many links must not open many windows"
        print("ok many links", flush=True)
        picture("163-list")

        # a list from SDM 3.7 still opens
        rows = json.loads(main.ui.HISTORY.read_text(encoding="utf-8"))
        old = [{k: v for k, v in row.items() if k in main.ui.KEEP} for row in rows]
        main.ui.HISTORY.write_text(json.dumps(old), encoding="utf-8")
        count = len(app.items)
        app.load_history()
        assert len(app.items) == 2 * count
        print("ok list from 3.7", flush=True)

        # a newer SDM: at a download and when SDM is opened, not twice, and it waits for downloads
        app.release = {"version": "99.1", "notes": "Text\n- New: **one**\n- Fixed: two\n"}
        texts = lambda w: [c.cget("text") for c in w.winfo_children() if "text" in c.keys()] + [
            t for c in w.winfo_children() for t in texts(c)]
        app.add_links([site + f"small-{i}.bin" for i in (6, 7)])
        windows(dialogs.Links)[0].finish(False)
        wait(lambda: windows(dialogs.UpdateOffer), 10, "the update window at a download")
        app.show_window()
        pause(1)
        offer, = windows(dialogs.UpdateOffer)
        assert {"1.", "New: one", "2.", "Fixed: two", "Update Now" if not tools.MAC else "Open download page"} <= set(texts(offer))
        picture("164-update")
        offer.cancel()
        assert {"Without SDM 99.1 you miss:", "New: one", "Close"} <= set(texts(offer))
        picture("164-update-cancel")
        offer.destroy()
        app.show_window()
        wait(lambda: windows(dialogs.UpdateOffer), 5, "the update window when SDM is opened")
        close_windows()
        app.release = None
        print("ok update window", flush=True)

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
        app.save_settings()
        assert json.loads(main.SETTINGS.read_text(encoding="utf-8"))["dark"] is True
        app.dark.set(False)
        app.theme()
        for key in list(app.items):
            app.cancel(key, keep_done=False)
        app.close()
        assert not errors, errors
    finally:
        server.shutdown()
        shutil.rmtree(temp, ignore_errors=True)
    print("TOUR PASSED", flush=True)
    return 0
