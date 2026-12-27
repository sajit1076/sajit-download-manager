"""Sajit Download Manager (SDM), (c) 2026 Sajit Hasan - MIT License."""
import gc, json, os, queue, shutil, subprocess, sys, threading, time, webbrowser
from pathlib import Path
from urllib.parse import urlparse, unquote
import tkinter as tk
from tkinter import ttk, messagebox
import bridge, engine, media, tools, dialogs, firefox, host, update, ui, tray
from tools import APP, DATA, MAC, NOWIN

FILE_EXT = {e for group in engine.CATEGORIES.values() for e in group.split()}
CATEGORIES = list(engine.CATEGORIES) + ["Others"]
SETTINGS = DATA / "settings.json"
GUIDE = APP / "BROWSER-SETUP.html"
EXTENSION_UPDATE = DATA / "extension-update.html"  # SDM writes it
RETRY = (5, 15, 30, 60, 120, 300, 300, 300)  # seconds before each new try


def is_direct_file(url):
    return Path(urlparse(url).path).suffix.lower().lstrip(".") in FILE_EXT


def next_time(text, now):
    """Turn 'HH:MM' into the next timestamp with that clock time."""
    hour, minute = map(int, text.split(":"))
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError
    t = time.localtime(now)
    when = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hour, minute, 0, 0, 0, -1))
    return when if when > now else when + 86400


class App(ui.MainWindow, tk.Tk):
    categories = CATEGORIES

    def __init__(self):
        super().__init__()
        self.title("Sajit Download Manager (SDM) " + update.read("version.txt"))
        self.geometry(f"{dialogs.px(self, 1000)}x{dialogs.px(self, 640)}")
        try:
            saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.folders = saved.get("folders", {})
        self.items, self.ui = {}, queue.Queue()
        self.jobs, self.windows = {}, {}  # the running downloads and their progress windows
        self.start_at = self.setup = self.new_link = None
        self.running = self.installing = False
        self.last_clip = ""
        self.offer = self.firefox_offer = None
        self.release = None  # a newer SDM
        self.update_waits = self.getting_tools = False
        self.firefox_asked = saved.get("firefox_asked", "")  # the extension version we asked about
        self.extensions = [i for i in saved.get("extensions", []) if host.valid_id(str(i))]
        self.guide_shown = saved.get("guide_shown", bool(self.extensions))
        self.extension_version = saved.get("extension_version", "")  # of the extension that SDM showed the user
        self.limiter = engine.Limiter(0)  # shared by all downloads
        self.base = tk.StringVar(value=saved.get("base", str(Path.home() / "Downloads")))
        self.quality = tk.StringVar(value=saved.get("quality", "720p"))
        self.conns = tk.StringVar(value=saved.get("conns", "16"))
        self.limit = tk.StringVar(value=saved.get("limit", "0"))
        self.together = tk.StringVar(value=saved.get("together", "3"))
        self.subs = saved.get("subs", "")  # the subtitle language chosen last
        self.when = tk.StringVar()
        self.playlist, self.clip = tk.BooleanVar(), tk.BooleanVar()
        self.dark, self.shutdown = tk.BooleanVar(value=saved.get("dark", False)), tk.BooleanVar()
        self.show_complete = tk.BooleanVar(value=saved.get("show_complete", True))
        self.status = tk.StringVar(value="Ready")
        self.style = ttk.Style(self)
        if (APP / "logo.png").exists():
            self.logo = tk.PhotoImage(file=str(APP / "logo.png"))
            self.iconphoto(True, self.logo)
        self.theme()  # before the widgets: on a Mac they keep half of the old theme otherwise
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self.load_history()
        try:
            self.server = bridge.start(self.ui, self.browser_request, self.show_window, self.extension_seen,
                                       update.read("version.txt"))
        except OSError:
            self.status.set("Browser connection failed (is SDM already open?)")
        self.register_browsers()
        self.after(200, self.poll)
        gc.disable()  # closed windows must be cleaned up by this thread, never by a download thread
        self.after(10000, self.clean_up)
        self.after(500, lambda: self.auto_check())
        self.after(1500, lambda: self.first_guide())
        self.after(6000, self.offer_firefox)
        self.tray = tray.start(self.ui, self.show_window, self.close)
        if MAC:  # a click on the Dock icon, a sdm: link, and Command-Q
            self.createcommand("::tk::mac::ReopenApplication", self.show_window)
            self.createcommand("::tk::mac::LaunchURL", lambda *urls: self.show_window())
            self.createcommand("::tk::mac::Quit", self.close)
        if "--minimized" in sys.argv:
            self.hide()

    # ---- settings
    def folder_for(self, category):
        return self.folders.get(category) or str(Path(self.base.get()) / category)

    def save_settings(self):
        data = dict(folders=self.folders, base=self.base.get(), quality=self.quality.get(),
                    conns=self.conns.get(), show_complete=self.show_complete.get(),
                    firefox_asked=self.firefox_asked, guide_shown=self.guide_shown,
                    extension_version=self.extension_version, extensions=self.extensions, dark=self.dark.get(),
                    limit=self.limit.get(), together=self.together.get(), subs=self.subs)
        try:
            SETTINGS.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def kbps(self):
        text = self.limit.get()
        return int(text) if text.isdigit() else 0

    def at_once(self):
        text = self.together.get()
        return min(10, max(1, int(text))) if text.isdigit() else 3

    # ---- browsers
    def register_browsers(self):
        try:
            host.register(self.extensions)
        except OSError:
            pass  # the browser button still works while SDM is open

    def extension_seen(self, extension):
        """Chrome gives an unpacked extension an ID of its own, so remember it when it calls."""
        if host.valid_id(extension) and extension not in self.extensions:
            self.extensions = (self.extensions + [extension])[-10:]
            self.save_settings()
            self.register_browsers()

    def first_guide(self):
        """How to add the extension, once after every kind of installation.

        After an SDM update that also changed the extension: how to update that.
        """
        newest = firefox.version(folder=APP / "extension")
        first = not self.guide_shown and not self.extensions
        changed = bool(newest) and newest != self.extension_version
        if not (first or changed) or not self.has_guide() or not getattr(sys, "frozen", False):
            return
        if self.state() != "normal":  # started with Windows, wait until somebody opens SDM
            self.after(3000, self.first_guide)
            return
        self.guide_shown, self.extension_version = True, newest
        self.save_settings()
        if first:
            self.open_guide()
        elif self.extensions:
            self.open_extension_update(newest)

    def open_extension_update(self, version):
        """Windows drops the part after # when it opens a file, so a small page passes it on."""
        EXTENSION_UPDATE.write_text('<!doctype html><meta charset="utf-8"><title>Update the SDM extension</title>'
                                    f'<script>location.replace("{GUIDE.name}#update={version}")</script>',
                                    encoding="utf-8")
        self.open_guide(EXTENSION_UPDATE)

    def has_guide(self):
        return os.name == "nt" and GUIDE.exists()

    def open_guide(self, page=GUIDE):
        try:
            os.startfile(page)
        except OSError as e:
            messagebox.showerror("Browser", f"Open this file in your browser:\n{page}\n\n{e}")

    # ---- adding downloads
    def add_url_box(self):
        dialogs.AddLinks(self, self.add_links)

    def add_links(self, links, auth=None):
        """One link opens the usual window, more links go to the list together."""
        links = list(dict.fromkeys(links))
        if len(links) == 1:
            return self.ask({"url": links[0], "auth": auth})

        def done(chosen, later):
            for url in chosen:
                direct = is_direct_file(url)
                name = unquote(urlparse(url).path.rsplit("/", 1)[-1]) if direct else ""
                category = engine.category(name) if direct else "Video"
                self.add_item(url, direct, name or url, self.folder_for(category),
                              "v" + self.quality.get().rstrip("p"), "", "paused" if later else "waiting",
                              auth=auth, quiet=True)
            if not later:
                self.running = True
                self.after(1500, self.offer_update)
        dialogs.Links(self, links, done)

    def quick(self, request):
        """The main part of the browser's video button: start without a question."""
        choice = request["choice"]
        category = "Music" if choice in ("audio", "mp3") else "Video"
        self.add_item(request["url"], False, request["title"] or request["url"], self.folder_for(category),
                      choice, "", "waiting", auth=request["auth"], stream=request["stream"],
                      title=request["title"] if request["stream"] else "", subs=self.known_subs(request["url"]))
        self.running = True
        self.after(1500, self.offer_update)

    def known_subs(self, url):
        """The last chosen subtitle language, if this video has it."""
        return next((code for code, _ in media.subtitles(url)
                     if self.subs and code.split("-")[0] == self.subs.split("-")[0]), "")

    def ask(self, request, answered=None, reply=None):
        """Show the Download File Info dialog for a link."""
        if request.get("links"):
            return self.add_links(request["links"], request.get("auth"))
        url, auth, stream = request["url"], request.get("auth"), bool(request.get("stream"))
        direct = not stream and (bool(request.get("direct")) or is_direct_file(url))
        if direct and answered and self.new_link and self.new_link.winfo_exists():
            return self.new_link.check(url, auth, answered, reply)  # the new address of an old download
        if request.get("quick") and request.get("choice") and not direct:
            if answered:
                reply["ok"] = True
                answered.set()
            return self.quick(request)
        name = unquote(urlparse(url).path.rsplit("/", 1)[-1]) if direct else ""

        def release(ok):
            if answered and not answered.is_set():
                reply["ok"] = ok
                answered.set()

        def done(result):
            release(True)  # the user answered: the browser drops its own copy
            if not result:
                return
            if result["remember"]:
                self.folders[result["category"]] = result["folder"]
                self.save_settings()
            self.add_item(url, direct, dialog.name.get() or url, result["folder"],
                                result["choice"] or "v" + self.quality.get().rstrip("p"),
                                dialog.size.get(), "paused" if result["later"] else "waiting",
                                auth=auth, stream=stream, title=request.get("title", "") if stream else "",
                                subs=result["subs"])
            if not direct:
                self.subs = result["subs"]
                self.save_settings()
            if not result["later"]:
                self.running = True
                self.after(1500, self.offer_update)
                if len(self.jobs) >= self.at_once():
                    self.status.set("Added to the queue")

        dialog = dialogs.FileInfo(self, url, engine.category(name) if direct else "Video", done,
                                  video=not direct)
        if not direct:
            release(True)
        else:
            def timeout():  # no answer: give the download back to the browser
                if answered and not answered.is_set():
                    release(False)
                    dialog.closed = True
                    dialog.destroy()
            self.after(55000, timeout)

        def look():
            try:
                if direct:
                    fname, size, _, _ = engine.probe(url, engine.browser_headers(auth),
                                                      engine.cookie_jar(auth and auth["cookies"]))

                    def show():
                        if dialog.winfo_exists():
                            dialog.name.set(fname)
                            dialog.size.set(dialogs.nice(size) if size else "Unknown")
                            dialog.set_category(engine.category(fname))
                else:
                    title, choices = media.lookup(url, auth, stream)
                    title = (stream and request.get("title")) or title

                    def show():
                        if dialog.winfo_exists():
                            want = request.get("choice") or "v" + self.quality.get().rstrip("p")
                            dialog.set_choices(title, choices, media.pick(choices, want))
                            dialog.set_subtitles(media.subtitles(url), self.known_subs(url))
            except Exception as e:
                message = str(e)

                def show():
                    if dialog.winfo_exists():
                        dialog.size.set(message)
            self.ui.put(show)
        threading.Thread(target=look, daemon=True).start()

    def browser_request(self, request, answered, reply):
        self.ask(request, answered, reply)

    # ---- queue
    def start_queue(self):
        try:
            when = self.when.get().strip()
            self.start_at = next_time(when, time.time()) if when else None
        except ValueError:
            messagebox.showwarning("Time", "Enter the time as HH:MM, for example 02:30")
            return
        for item in self.items.values():
            if item["state"] in ("paused", "failed"):
                self.wait(item)
        self.running = True
        self.status.set("Scheduled" if self.start_at else "Queue started")

    def resume(self):
        for key in self.table.selection():
            if self.items[key]["state"] in ("paused", "failed"):
                self.wait(self.items[key])
                self.running, self.start_at = True, None

    def wait(self, item):
        """Put it in the queue; the user asked, so all tries are new."""
        item.update(state="waiting", tries=0, retry_at=0, status="Queued")

    def stop_selected(self):
        for key in self.table.selection():
            self.stop_item(key)

    def stop_item(self, key):
        item = self.items.get(key)
        if not item or item["state"] == "done":
            return
        item["state"] = "paused"
        self.table.set(key, "status", "Stopped")
        if key in self.jobs:
            self.jobs[key].cancel()
        elif key in self.windows and self.windows[key].winfo_exists():
            self.windows[key].set_state("paused", "Stopped")  # it was waiting for a new try

    def stop_all(self):
        self.running, self.start_at = False, None
        for key in list(self.items):
            if self.items[key]["state"] in ("waiting", "active"):
                self.stop_item(key)

    def toggle(self, key):
        item = self.items.get(key)
        if not item:
            return
        if item["state"] in ("active", "waiting"):
            self.stop_item(key)
        else:
            self.wait(item)
            self.running = True

    def cancel(self, key, keep_done=True):
        """Remove from the list and delete unfinished files. Finished files stay."""
        item = self.items.get(key)
        if not item or (keep_done and item["state"] == "done"):
            return
        if key in self.jobs:
            self.jobs[key].cancel()
        self.items.pop(key)
        self.table.delete(key)
        if item["state"] != "done":
            self.delete_later(item, 40)
        self.save_history()

    def delete_later(self, item, tries):
        try:  # the download threads may need a moment to let go of the files
            temp = media.temp_dir(item["url"], item["choice"], item["folder"])
            if temp.exists():
                shutil.rmtree(temp)
            if item["direct"] and item["file"]:
                path = Path(item["folder"]) / item["file"]
                for suffix in (".part", ".state"):
                    path.with_name(path.name + suffix).unlink(missing_ok=True)
        except OSError:
            if tries:
                self.after(500, lambda: self.delete_later(item, tries - 1))

    def work(self, key, item, job, conns, kbps):
        path, state, text, again = None, "failed", "Failed", False
        auth = item["auth"]
        try:
            if item["direct"]:
                moved = item["url"] != item["first_url"]  # a new link for the same file
                path = engine.download(item["url"], item["folder"], conns, 0, job.stop, sort=False, info=job.info,
                                       headers=engine.browser_headers(auth),
                                       jar=engine.cookie_jar(auth and auth["cookies"]),
                                       key=item["first_url"] if moved else None,
                                       filename=item["file"] if moved else None)
            else:
                path = media.download(job, item["url"], item["choice"], item["folder"], conns, kbps,
                                      item["playlist"], auth, item["stream"], item["title"], item["subs"])
            state, text = "done", job.info.get("note", "Complete")
        except engine.Stopped:
            state, text = "paused", "Stopped"
        except Exception as e:
            text, again = "Error: " + str(e), engine.temporary(e)
            if item["direct"] and engine.expired(e):
                text = "Link expired: right-click > New link"
            if job.stop.is_set():
                state, text = "paused", "Stopped"
        self.ui.put(lambda: self.finished(key, state, text, path, again))

    def finished(self, key, state, text, path, again=False):
        job = self.jobs.pop(key, None)
        item = self.items.get(key)
        window = self.windows.get(key)
        window = window if window and window.winfo_exists() else None
        if not item:
            return
        if job and job.info.get("path"):
            item.update(file=job.info["path"].name, bytes=job.info.get("size", 0))
        if state == "failed" and again:
            count = len(job.info.get("done", ())) if job else 0
            if count > item["had"]:  # some of it arrived: start counting again
                item["tries"] = 0
            item["had"] = count
            if item["tries"] < len(RETRY):
                item["retry_at"] = time.time() + RETRY[item["tries"]]
                item["tries"] += 1
                state = "waiting"
                self.running = True
        # a Resume click may already have queued the item again
        if not (state == "paused" and item["state"] == "waiting"):
            item["state"] = state
            item["status"] = text
            self.table.set(key, "status", text)
        self.table.set(key, "left", "")
        self.table.set(key, "rate", "")
        if state == "done":
            item["path"] = str(path)
            item["auth"] = None
            if path.exists():
                item.update(size=dialogs.nice(path.stat().st_size), name=path.name,
                            category=engine.category(path.name))
                self.table.set(key, "size", item["size"])
                self.table.set(key, "name", path.name)
            self.show_row(key)
            self.save_history()
            if window:
                window.destroy()
            if self.show_complete.get() and not item["quiet"]:
                dialogs.Complete(self, item["url"], path)
        elif window:
            window.set_state(state, text)

    def next_jobs(self):
        """Start waiting downloads until enough of them run together."""
        waiting = [k for k, v in self.items.items() if v["state"] == "waiting"]
        for key in waiting:
            if len(self.jobs) >= self.at_once():
                return
            # a stopped download may need a moment to end before it can start again
            item = self.items[key]
            same = lambda other: all(other[k] == item[k] for k in ("url", "choice", "folder"))
            if any(same(self.items[k]) for k in self.jobs if k in self.items):
                continue  # the same download is running: do it after that one
            if key not in self.jobs and time.time() >= item["retry_at"]:
                self.start_job(key)
        if waiting or self.jobs:
            return
        self.running = False
        done = self.items and all(v["state"] == "done" for v in self.items.values())
        if done and self.shutdown.get() and os.name == "nt":
            self.shutdown.set(False)
            subprocess.run(["shutdown", "/s", "/t", "60"], creationflags=NOWIN)
            self.status.set("The PC will turn off in 60 seconds (cancel: shutdown /a)")

    def start_job(self, key):
        conns = self.conns.get()
        conns = min(64, max(1, int(conns))) if conns.isdigit() else 16
        item, job = self.items[key], media.Job(self.limiter)
        job.info["limiter"] = engine.Limiter(0, self.limiter)
        self.jobs[key] = job
        item.update(state="active")
        self.table.set(key, "status", "Downloading...")
        window = self.windows.get(key)
        if window and window.winfo_exists():
            window.restart(job)
        elif not item["quiet"] and not item["tries"]:
            self.show_progress(key)
        threading.Thread(target=self.work, daemon=True, args=(key, item, job, conns, self.kbps())).start()

    def show_progress(self, key):
        """The progress window of a running download (also by double-click in the list)."""
        window = self.windows.get(key)
        if window and window.winfo_exists():
            return dialogs.front(window)
        self.windows = {k: w for k, w in self.windows.items() if w.winfo_exists()}
        item = self.items[key]
        self.windows[key] = dialogs.Progress(self, key, item["url"], item["name"], self.jobs[key],
                                             len(self.windows))

    def ask_new_link(self):
        """Go on with a file whose link has expired."""
        for key in self.table.selection():
            item = self.items[key]
            if not item["direct"] or item["state"] in ("done", "active"):
                messagebox.showinfo("New link", "Choose a stopped file download. Videos get a new link by themselves.")
                return

            def use(url, auth, key=key, item=item):
                if key in self.items:
                    item.update(url=url, auth=auth)
                    self.wait(item)
                    self.running = True
                    self.save_history()
            if self.new_link and self.new_link.winfo_exists():
                self.new_link.destroy()
            self.new_link = dialogs.NewLink(self, item, use)
            return

    # ---- app updates
    def auto_check(self):
        self.update_tools()
        self.check_update(False)
        self.after(6 * 3600 * 1000, self.auto_check)  # again every 6 hours

    def check_update(self, asked):
        """asked: the user clicked the button, so also report "no update"."""
        if not update.configured():
            if asked:
                messagebox.showinfo("Update", "Put your GitHub repository name in repo.txt first.")
            return

        def job():
            try:
                release, error = update.check(), None
            except Exception as e:
                release, error = None, str(e)

            def show():
                if not error:
                    self.release = release
                if release and (asked or self.state() == "normal"):  # hidden: when it is opened, or at a download
                    self.offer_update()
                elif asked:
                    messagebox.showinfo("Update", f"Could not check: {error}" if error
                                        else "You have the latest version.")
            self.ui.put(show)
        threading.Thread(target=job, daemon=True).start()

    def offer_update(self):
        """Each time SDM is opened and at each new download, until the user updates."""
        if not self.release or self.installing or self.update_waits or (self.offer and self.offer.winfo_exists()):
            return
        release = self.release
        self.offer = dialogs.UpdateOffer(self, release, lambda: self.install_update(release), update.read("version.txt"))

    def busy(self):
        return bool(self.jobs or self.installing or ((self.running or self.start_at) and any(
            item["state"] == "waiting" for item in self.items.values())))

    def install_update(self, release):
        if MAC:  # the user drags the new SDM.app to Applications
            webbrowser.open(update.page())
            return
        if self.busy():
            if not self.update_waits:
                self.update_waits = True
                messagebox.showinfo("Update SDM", "Your downloads go on. SDM updates itself when they are finished.")
            self.after(3000, lambda: self.install_update(release))
            return
        self.update_waits = False
        self.installing, self.setup = True, dialogs.Setup(self)
        self.setup.title("Downloading update")

        def report(done, total, speed):
            self.ui.put(lambda: self.setup.winfo_exists() and self.setup.show(
                "SDM " + release["version"], done, total, speed))

        def job():
            try:
                path, error = update.download(release, report), None
            except Exception as e:
                path, error = None, str(e)

            def end():
                try:
                    if path:
                        update.install(path)
                        self.close()  # the installer replaces the files and starts SDM again
                        return
                except OSError as e:
                    messagebox.showerror("Update failed", str(e))
                self.installing = False
                if self.setup.winfo_exists():
                    self.setup.destroy()
                if error:
                    messagebox.showerror("Update failed", error)
            self.ui.put(end)
        threading.Thread(target=job, daemon=True).start()

    # ---- Firefox extension
    def offer_firefox(self):
        """Ask once, as soon as Firefox is there, also when it is installed after SDM."""
        if not firefox.XPI.exists() or self.firefox_asked == firefox.version():
            return
        self.after(10000, self.offer_firefox)
        busy = (self.installing or self.jobs or self.state() != "normal"
                or any(isinstance(w, tk.Toplevel) for w in self.winfo_children()))
        if busy or not firefox.program():
            return
        self.firefox_asked = firefox.version()
        self.save_settings()
        if not firefox.added():
            self.firefox_offer = dialogs.FirefoxOffer(self, self.add_to_firefox, firefox.added(old=True))

    def add_to_firefox(self):
        try:
            if not firefox.add():
                messagebox.showinfo("Firefox", "Firefox is not installed on this computer.")
        except OSError as e:
            messagebox.showerror("Firefox", str(e))

    # ---- tools, clipboard, main loop
    def update_tools(self):
        """By itself at every start. Only the first time, when they are missing, with a window."""
        if not (os.name == "nt" or MAC) or self.installing or self.getting_tools:
            return
        self.getting_tools, first = True, not tools.ready()
        window = first and self.state() == "normal"
        if window:
            self.installing, self.setup = True, dialogs.Setup(self)

        def report(*values):
            if window:
                self.ui.put(lambda: self.setup.winfo_exists() and self.setup.show(*values))

        def job():
            try:
                tools.install(report)
                error = ""
            except Exception as e:
                error = f"Could not download the files: {e}\n\nSDM tries again in a minute."
            message = error or "All required files are ready."
            if window and not error and not tools.ffmpeg_runs():
                message += ("\n\nWindows blocks FFmpeg on this PC (Smart App Control). "
                            "Videos still work. MP3 downloads are saved as .m4a.")

            def end():
                self.getting_tools = False
                if error and not tools.ready():
                    self.after(60000, self.update_tools)
                if window:
                    self.installing = False
                    if self.setup.winfo_exists():
                        self.setup.destroy()
                    self.status.set(message.split("\n")[0])
                    messagebox.showinfo("SDM", message)
                    self.offer_update()
            self.ui.put(end)
        threading.Thread(target=job, daemon=True).start()

    def watch_clipboard(self):
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return
        if text != self.last_clip:
            self.last_clip = text
            if (self.clip.get() and text.startswith("http") and len(text.split()) == 1
                    and (is_direct_file(text) or "youtu" in urlparse(text).netloc)):
                self.ask({"url": text})

    def clean_up(self):
        gc.collect()
        self.after(10000, self.clean_up)

    def poll(self):
        self.after(200, self.poll)  # first, so an error below never stops the loop
        while not self.ui.empty():
            task = self.ui.get()
            if isinstance(task, tuple):
                self.browser_request(*task)
            else:
                task()
        self.limiter.rate = self.kbps() * 1024
        self.show_rates()
        self.watch_clipboard()
        if self.running and not self.installing and time.time() >= (self.start_at or 0):
            self.next_jobs()

    def show_rates(self):
        for key, item in self.items.items():
            job = self.jobs.get(key)
            if job:
                now = job.measure()
                self.table.set(key, "rate", dialogs.nice(now["speed"]) + "/sec")
                self.table.set(key, "left", dialogs.clock(now["left"]) if now["left"] else "")
                if item["state"] == "active":
                    self.table.set(key, "status", f"{now['percent']:.0f}%" if now["total"] else "Downloading...")
                if now["total"]:
                    self.table.set(key, "size", dialogs.nice(now["total"]))
                title = job.info.get("title")
                if title and item["name"] == item["url"]:
                    item["name"] = title
                    self.table.set(key, "name", title)
            elif item["state"] == "waiting" and item["retry_at"] > time.time():
                self.table.set(key, "status", f"Trying again in {item['retry_at'] - time.time():.0f} s")
            elif item["state"] == "waiting":
                self.table.set(key, "status", "Queued")

    def hide(self):
        """The X button: keep running in the background for the browser."""
        self.save_settings()
        if self.tray or MAC:  # on a Mac the Dock icon brings it back
            self.withdraw()
        else:
            self.iconify()

    def show_window(self):
        self.deiconify()
        dialogs.front(self)
        self.after(700, self.offer_update)

    def close(self):
        """Really exit (Tasks > Exit, or Exit on the tray icon)."""
        if self.tray:
            self.tray.stop()
        self.save_settings()
        self.stop_all()
        self.save_history()
        self.destroy()


def sharp_text():
    """Tell Windows we handle high DPI screens, so it does not blur the window."""
    if os.name != "nt":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


if __name__ == "__main__":
    if "--self-test" in sys.argv:  # used by the Mac build on GitHub
        import selftest
        sys.exit(selftest.run(App))
    if "--tour" in sys.argv:  # opens every window and takes pictures of them
        import tour
        sys.exit(tour.run(App))
    if host.called(sys.argv):  # a browser wants SDM to start
        sys.exit(host.run())
    if bridge.show_running():  # already open in the background: just show it
        sys.exit()
    sharp_text()  # must run before the first window is created
    App().mainloop()
