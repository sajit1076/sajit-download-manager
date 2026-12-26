"""Sajit Download Manager (SDM), (c) 2026 Sajit Hasan - MIT License."""
import json, os, queue, shutil, subprocess, sys, threading, time, webbrowser
from pathlib import Path
from urllib.parse import urlparse, unquote
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import bridge, engine, media, tools, dialogs, firefox, update, ui, tray
from tools import APP, DATA, MAC, NOWIN

FILE_EXT = {e for group in engine.CATEGORIES.values() for e in group.split()}
CATEGORIES = list(engine.CATEGORIES) + ["Others"]
SETTINGS = DATA / "settings.json"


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
        self.current = self.job = self.window = self.start_at = self.setup = None
        self.running = self.installing = False
        self.last_clip = ""
        self.offer = self.firefox_offer = None
        self.firefox_asked = saved.get("firefox_asked", False)
        self.base = tk.StringVar(value=saved.get("base", str(Path.home() / "Downloads")))
        self.quality = tk.StringVar(value=saved.get("quality", "720p"))
        self.conns = tk.StringVar(value=saved.get("conns", "16"))
        self.limit = tk.StringVar(value="0")
        self.when = tk.StringVar()
        self.playlist, self.clip = tk.BooleanVar(), tk.BooleanVar()
        self.dark, self.shutdown = tk.BooleanVar(), tk.BooleanVar()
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
            self.server = bridge.start(self.ui, self.browser_request, self.show_window)
        except OSError:
            self.status.set("Browser connection failed (is SDM already open?)")
        self.after(200, self.poll)
        self.after(3000, self.auto_check)
        self.after(6000, self.offer_firefox)
        self.tray = tray.start(self.ui, self.show_window, self.close)
        if MAC:  # a click on the Dock icon, a sdm: link, and Command-Q
            self.createcommand("::tk::mac::ReopenApplication", self.show_window)
            self.createcommand("::tk::mac::LaunchURL", lambda *urls: self.show_window())
            self.createcommand("::tk::mac::Quit", self.close)
        if "--minimized" in sys.argv:
            self.hide()
        elif (os.name == "nt" or MAC) and not tools.ready():
            self.after(500, self.update_tools)

    # ---- settings
    def folder_for(self, category):
        return self.folders.get(category) or str(Path(self.base.get()) / category)

    def save_settings(self):
        data = dict(folders=self.folders, base=self.base.get(), quality=self.quality.get(),
                    conns=self.conns.get(), show_complete=self.show_complete.get(),
                    firefox_asked=self.firefox_asked)
        try:
            SETTINGS.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def kbps(self):
        text = self.limit.get()
        return int(text) if text.isdigit() else 0

    # ---- adding downloads
    def add_url_box(self):
        win = tk.Toplevel(self)
        win.title("Add URL")
        ttk.Label(win, text="Address", padding=8).pack(side="left")
        entry = ttk.Entry(win, width=60)
        entry.pack(side="left")
        try:
            text = self.clipboard_get().strip()
            if text.startswith("http"):
                entry.insert(0, text)
        except tk.TclError:
            pass

        def ok(event=None):
            url = entry.get().strip()
            if url.lower().startswith(("http://", "https://")):
                win.destroy()
                self.ask({"url": url})
        entry.bind("<Return>", ok)
        ttk.Button(win, text="OK", command=ok).pack(side="left", padx=8)
        dialogs.front(win)

    def ask(self, request, answered=None, reply=None):
        """Show the Download File Info dialog for a link."""
        url = request["url"]
        direct = bool(request.get("direct")) or is_direct_file(url)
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
            key = self.add_item(url, direct, dialog.name.get() or url, result["folder"],
                                result["choice"] or "v" + self.quality.get().rstrip("p"),
                                dialog.size.get(), "paused" if result["later"] else "waiting")
            if not result["later"]:
                self.running = True
                if self.current:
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
                    fname, size, _, _ = engine.probe(url)

                    def show():
                        if dialog.winfo_exists():
                            dialog.name.set(fname)
                            dialog.size.set(dialogs.nice(size) if size else "Unknown")
                            dialog.set_category(engine.category(fname))
                else:
                    title, choices = media.lookup(url)

                    def show():
                        if dialog.winfo_exists():
                            want = request.get("choice") or "v" + self.quality.get().rstrip("p")
                            dialog.set_choices(title, choices, media.pick(choices, want))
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
                item["state"] = "waiting"
        self.running = True
        self.status.set("Scheduled" if self.start_at else "Queue started")

    def resume(self):
        for key in self.table.selection():
            if self.items[key]["state"] in ("paused", "failed"):
                self.items[key]["state"] = "waiting"
                self.running, self.start_at = True, None

    def stop_selected(self):
        for key in self.table.selection():
            self.stop_item(key)

    def stop_item(self, key):
        item = self.items.get(key)
        if not item or item["state"] == "done":
            return
        item["state"] = "paused"
        self.table.set(key, "status", "Stopped")
        if key == self.current:
            self.job.cancel()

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
            item["state"] = "waiting"
            self.running = True

    def cancel(self, key, keep_done=True):
        """Remove from the list and delete unfinished files. Finished files stay."""
        item = self.items.get(key)
        if not item or (keep_done and item["state"] == "done"):
            return
        if key == self.current:
            self.job.cancel()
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
            path = item["job"] and item["job"].info.get("path")
            if item["direct"] and path:
                for suffix in (".part", ".state"):
                    path.with_name(path.name + suffix).unlink(missing_ok=True)
        except OSError:
            if tries:
                self.after(500, lambda: self.delete_later(item, tries - 1))

    def work(self, key, item, job, conns, kbps):
        path, state, text = None, "failed", "Failed"
        try:
            if item["direct"]:
                path = engine.download(item["url"], item["folder"], conns, kbps, job.stop,
                                       sort=False, info=job.info)
            else:
                path = media.download(job, item["url"], item["choice"], item["folder"], conns,
                                      kbps, item["playlist"])
            state, text = "done", "Complete"
        except engine.Stopped:
            state, text = "paused", "Stopped"
        except Exception as e:
            text = "Error: " + str(e)
            if job.stop.is_set():
                state, text = "paused", "Stopped"
        self.ui.put(lambda: self.finished(key, state, text, path))

    def finished(self, key, state, text, path):
        if self.current == key:
            self.current = None
        item = self.items.get(key)
        window = self.window if self.window and self.window.winfo_exists() else None
        if not item:
            return
        # a Resume click may already have queued the item again
        if not (state == "paused" and item["state"] == "waiting"):
            item["state"] = state
            item["status"] = text
            self.table.set(key, "status", text)
        self.table.set(key, "left", "")
        self.table.set(key, "rate", "")
        if state == "done":
            item["path"] = str(path)
            if path.exists():
                item.update(size=dialogs.nice(path.stat().st_size), name=path.name,
                            category=engine.category(path.name))
                self.table.set(key, "size", item["size"])
                self.table.set(key, "name", path.name)
            self.show_row(key)
            self.save_history()
            if window and window.key == key:
                window.destroy()
            if self.show_complete.get():
                dialogs.Complete(self, item["url"], path)
        elif window and window.key == key:
            window.set_state(state, text)

    def next_job(self):
        key = next((k for k, v in self.items.items() if v["state"] == "waiting"), None)
        if key is None:
            self.running = False
            done = self.items and all(v["state"] == "done" for v in self.items.values())
            if done and self.shutdown.get() and os.name == "nt":
                self.shutdown.set(False)
                subprocess.run(["shutdown", "/s", "/t", "60"], creationflags=NOWIN)
                self.status.set("The PC will turn off in 60 seconds (cancel: shutdown /a)")
            return
        conns = self.conns.get()
        conns = min(64, max(1, int(conns))) if conns.isdigit() else 16
        item = self.items[key]
        self.current, self.job = key, media.Job()
        item.update(state="active", job=self.job)
        self.table.set(key, "status", "Downloading...")
        if self.window and self.window.winfo_exists():
            self.window.destroy()
        self.window = dialogs.Progress(self, key, item["url"], item["name"], self.job)
        threading.Thread(target=self.work, daemon=True,
                         args=(key, item, self.job, conns, self.kbps())).start()

    # ---- app updates
    def auto_check(self):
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
                if release:
                    self.offer_update(release)
                elif asked:
                    messagebox.showinfo("Update", f"Could not check: {error}" if error
                                        else "You have the latest version.")
            self.ui.put(show)
        threading.Thread(target=job, daemon=True).start()

    def offer_update(self, release):
        if self.installing or (self.offer and self.offer.winfo_exists()):
            return
        self.offer = dialogs.UpdateOffer(self, release, lambda: self.install_update(release))

    def install_update(self, release):
        if MAC:  # the user drags the new SDM.app to Applications
            webbrowser.open(update.page())
            return
        if self.current or self.installing:
            messagebox.showinfo("Please wait", "Stop the running download first, "
                                "then click Check for Update.")
            return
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
        if self.firefox_asked or not firefox.XPI.exists():
            return
        self.after(10000, self.offer_firefox)
        busy = (self.installing or self.current or self.state() != "normal"
                or any(isinstance(w, tk.Toplevel) for w in self.winfo_children()))
        if busy or not firefox.program():
            return
        self.firefox_asked = True
        self.save_settings()
        if not firefox.added():
            self.firefox_offer = dialogs.FirefoxOffer(self, self.add_to_firefox)

    def add_to_firefox(self):
        try:
            if not firefox.add():
                messagebox.showinfo("Firefox", "Firefox is not installed on this computer.")
        except OSError as e:
            messagebox.showerror("Firefox", str(e))

    # ---- tools, clipboard, main loop
    def update_tools(self):
        if self.current or self.installing:
            messagebox.showinfo("Please wait", "Stop the running download first.")
            return
        self.installing, self.setup = True, dialogs.Setup(self)

        def report(*values):
            self.ui.put(lambda: self.setup.winfo_exists() and self.setup.show(*values))

        def job():
            try:
                tools.install(report)
                message = "All required files are ready."
            except Exception as e:
                message = f"Could not download the files: {e}"

            def end():
                self.installing = False
                if self.setup.winfo_exists():
                    self.setup.destroy()
                self.status.set(message)
                messagebox.showinfo("Update Tools", message)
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

    def poll(self):
        self.after(200, self.poll)  # first, so an error below never stops the loop
        while not self.ui.empty():
            task = self.ui.get()
            if isinstance(task, tuple):
                self.browser_request(*task)
            else:
                task()
        window = self.window
        if self.current in self.items and window and window.winfo_exists():
            values = window.values
            self.table.set(self.current, "rate", values["Transfer rate"].get())
            self.table.set(self.current, "left", values["Time left"].get())
            if values["File size"].get() != "Unknown":
                self.table.set(self.current, "size", values["File size"].get())
        self.watch_clipboard()
        if (self.running and not self.current and not self.installing
                and time.time() >= (self.start_at or 0)):
            self.next_job()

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
    if bridge.show_running():  # already open in the background: just show it
        sys.exit()
    sharp_text()  # must run before the first window is created
    App().mainloop()
