"""IDM style windows: file info, progress, download complete, tool setup."""
import os, re, subprocess, threading
import tkinter as tk
from tkinter import ttk, filedialog
import engine, update
from tools import MAC

WIDTH, GREEN, BLUE, RED, GREY = 560, "#2e9e44", "#1e73d8", "#d93025", "#dddddd"
MOST_POINTS = 10  # of the changes in the update window


def px(widget, n):
    """Scale a pixel size to the screen's DPI."""
    if MAC:  # the Mac scales everything itself
        return n
    try:
        return int(n * float(widget.winfo_fpixels("1i")) / 96)
    except (TypeError, ValueError):
        return n


def nice(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.2f} {unit}"
        n /= 1024


def clock(seconds):
    return f"{int(seconds) // 60} min {int(seconds) % 60} sec"


def open_file(path):
    if os.name == "nt":
        os.startfile(path)
    elif MAC:
        subprocess.Popen(["open", str(path)])


def open_with(path):
    if os.name == "nt":
        subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", str(path)])


def open_folder(path):
    if os.name == "nt":
        subprocess.Popen(f'explorer /select,"{path}"')
    elif MAC:
        subprocess.Popen(["open", "-R", str(path)])


def front(window):
    window.attributes("-topmost", True)
    window.lift()
    window.focus_force()
    window.after(600, lambda: window.winfo_exists() and window.attributes("-topmost", False))


class FileInfo(tk.Toplevel):
    """done(None) on cancel, else done(dict(category, folder, choice, later, remember, subs))."""

    def __init__(self, app, url, category, done, video=True):
        super().__init__(app)
        self.app, self.done, self.choices, self.closed = app, done, [], False
        self.title("Download File Info")
        self.resizable(False, False)
        self.category = tk.StringVar(value=category)
        self.folder = tk.StringVar(value=app.folder_for(category))
        self.quality, self.remember = tk.StringVar(), tk.BooleanVar()
        self.name, self.size = tk.StringVar(value=""), tk.StringVar(value="Checking...")
        box = ttk.Frame(self, padding=12)
        box.pack(fill="both", expand=True)

        def label(row, text):
            ttk.Label(box, text=text).grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)

        label(0, "URL")
        address = ttk.Entry(box, width=62)
        address.insert(0, url)
        address.configure(state="readonly")
        address.grid(row=0, column=1, columnspan=2, sticky="w")
        label(1, "File name")
        ttk.Label(box, textvariable=self.name, wraplength=px(self, 420)).grid(row=1, column=1, sticky="w")
        label(2, "Category")
        combo = ttk.Combobox(box, textvariable=self.category, state="readonly", width=20,
                             values=list(app.categories))
        combo.grid(row=2, column=1, sticky="w")
        combo.bind("<<ComboboxSelected>>", lambda e: self.set_category(self.category.get()))
        label(3, "Save to")
        ttk.Entry(box, textvariable=self.folder, width=55).grid(row=3, column=1, sticky="w")
        ttk.Button(box, text="...", width=3, command=self.browse).grid(row=3, column=2)
        ttk.Checkbutton(box, text="Remember this folder for this category",
                        variable=self.remember).grid(row=4, column=1, sticky="w")
        quality_label = ttk.Label(box, text="Quality")
        quality_label.grid(row=5, column=0, sticky="e", padx=(0, 8), pady=3)
        self.qualities = ttk.Combobox(box, textvariable=self.quality, state="disabled", width=44)
        self.qualities.grid(row=5, column=1, sticky="w")
        self.qualities.bind("<<ComboboxSelected>>", lambda e: self.picked())
        subs_label = ttk.Label(box, text="Subtitles")
        subs_label.grid(row=6, column=0, sticky="e", padx=(0, 8), pady=3)
        self.subs, self.sub_codes = tk.StringVar(value="None"), {}
        self.sub_list = ttk.Combobox(box, textvariable=self.subs, state="disabled", width=44, values=["None"])
        self.sub_list.grid(row=6, column=1, sticky="w")
        if not video:  # ordinary files have no quality list
            subs_label.grid_remove()
            self.sub_list.grid_remove()
            quality_label.grid_remove()
            self.qualities.grid_remove()
        label(7, "Size")
        ttk.Label(box, textvariable=self.size, wraplength=px(self, 420)).grid(row=7, column=1, sticky="w")
        buttons = ttk.Frame(box)
        buttons.grid(row=8, column=0, columnspan=3, pady=(12, 0))
        for text, command in (("Download Later", lambda: self.finish(True)),
                              ("Start Download", lambda: self.finish(False)),
                              ("Cancel", self.cancel)):
            ttk.Button(buttons, text=text, command=command).pack(side="left", padx=8)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        front(self)

    def set_category(self, category):
        self.category.set(category)
        self.folder.set(self.app.folder_for(category))

    def browse(self):
        chosen = filedialog.askdirectory(initialdir=self.folder.get(), parent=self)
        if chosen:
            self.folder.set(chosen)

    def set_choices(self, title, choices, preferred):
        self.name.set(title)
        self.choices = choices
        self.qualities.configure(values=[c["label"] for c in choices], state="readonly")
        self.quality.set(preferred["label"])
        self.picked()

    def set_subtitles(self, found, preferred):
        self.sub_codes = {label: code for code, label in found}
        self.sub_list.configure(values=["None", *self.sub_codes], state="readonly" if found else "disabled")
        self.subs.set(next((label for code, label in found if code == preferred), "None"))

    def picked(self):
        c = next((c for c in self.choices if c["label"] == self.quality.get()), None)
        if c:
            self.size.set(nice(c["size"]) if c["size"] else "Unknown")
            self.set_category("Video" if c["kind"] == "video" else "Music")

    def finish(self, later):
        if self.closed:
            return
        choice = next((c["id"] for c in self.choices if c["label"] == self.quality.get()), None)
        self.closed = True
        self.done(dict(category=self.category.get(), folder=self.folder.get(), choice=choice,
                       later=later, remember=self.remember.get(),
                       subs=self.sub_codes.get(self.subs.get(), "")))
        self.destroy()

    def cancel(self):
        if not self.closed:
            self.closed = True
            self.done(None)
        self.destroy()


class Progress(tk.Toplevel):
    def __init__(self, app, key, url, name, job, place=0):
        super().__init__(app)
        if place:  # not exactly on top of the other progress windows
            self.geometry(f"+{px(self, 60 + 36 * (place % 8))}+{px(self, 60 + 36 * (place % 8))}")
        self.app, self.key, self.job, self.name = app, key, job, name
        self.width = px(self, WIDTH)
        self.state, self.message, self.details_shown = "active", "", True
        self.resizable(False, False)
        tabs = ttk.Notebook(self)
        tabs.pack(fill="x", padx=8, pady=(8, 0))

        status = ttk.Frame(tabs, padding=10)
        tabs.add(status, text="Download status")
        ttk.Label(status, text=url[:85]).grid(row=0, column=0, columnspan=2, sticky="w")
        self.values = {}
        for row, text in enumerate(("Status", "File size", "Downloaded", "Transfer rate",
                                    "Time left", "Resume capability"), 1):
            ttk.Label(status, text=text, width=18).grid(row=row, column=0, sticky="w")
            self.values[text] = tk.StringVar()
            ttk.Label(status, textvariable=self.values[text], wraplength=px(self, 400)).grid(
                row=row, column=1, sticky="w")

        limit = ttk.Frame(tabs, padding=10)
        tabs.add(limit, text="Speed Limiter")
        self.limit_on, self.limit = tk.BooleanVar(), tk.StringVar(value="500")
        ttk.Checkbutton(limit, text="Use speed limiter", variable=self.limit_on).pack(anchor="w")
        ttk.Label(limit, text="Maximum speed (KB/sec)").pack(anchor="w")
        ttk.Entry(limit, textvariable=self.limit, width=10).pack(anchor="w")

        done = ttk.Frame(tabs, padding=10)
        tabs.add(done, text="Options on completion")
        ttk.Checkbutton(done, text="Show download complete dialog",
                        variable=app.show_complete, command=app.save_settings).pack(anchor="w")
        if not MAC:
            ttk.Checkbutton(done, text="Turn off computer when all downloads finish",
                            variable=app.shutdown).pack(anchor="w")

        self.total = tk.Canvas(self, width=self.width, height=px(self, 18), bg=GREY, highlightthickness=0)
        self.total.pack(padx=8, pady=8)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=8)
        self.toggle_button = ttk.Button(buttons, text="<< Hide details", command=self.hide)
        self.toggle_button.pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="right")
        self.pause_button = ttk.Button(buttons, text="Pause", command=lambda: app.toggle(key))
        self.pause_button.pack(side="right", padx=6)

        self.details = ttk.Frame(self)
        self.details.pack(fill="both", padx=8, pady=8)
        ttk.Label(self.details, text="Start positions and download progress by connections").pack()
        self.parts = tk.Canvas(self.details, width=self.width, height=px(self, 14), bg=GREY, highlightthickness=0)
        self.parts.pack()
        self.table = ttk.Treeview(self.details, columns=("n", "got", "info"), show="headings",
                                  height=7)
        for col, text, width in (("n", "N.", 50), ("got", "Downloaded", 130), ("info", "Info", 380)):
            self.table.heading(col, text=text)
            self.table.column(col, width=px(self, width))
        self.table.pack(fill="both")
        front(self)
        self.refresh()

    def hide(self):
        self.details_shown = not self.details_shown
        if self.details_shown:
            self.details.pack(fill="both", padx=8, pady=8)
        else:
            self.details.pack_forget()
        self.toggle_button.configure(text="<< Hide details" if self.details_shown
                                     else "Show details >>")

    def cancel(self):
        self.app.cancel(self.key)
        self.destroy()

    def restart(self, job):
        """The same download goes on: after a pause, or by itself after an error."""
        self.job = job
        self.set_state("active")

    def set_state(self, state, text=""):
        self.state, self.message = state, text
        self.pause_button.configure(text="Pause" if state in ("active", "waiting") else "Resume")

    def refresh(self):
        info = self.job.info
        self.name = info.get("title") or self.name
        limiter = info.get("limiter")
        if limiter:
            text = self.limit.get()
            limiter.rate = int(text) * 1024 if self.limit_on.get() and text.isdigit() else 0
        now = self.job.measure()
        size, piece, done, active = now["size"], now["piece"], now["done"], now["active"]
        got, total = now["got"], now["total"]
        length = lambda i: min(piece, size - i * piece)
        percent = now["percent"]
        running = self.state == "active"
        status = info.get("status") or ("Receiving data..." if got else "Connecting...")
        values = self.values
        values["Status"].set(status if running else self.message)
        values["File size"].set(nice(total) if total else "Unknown")
        values["Downloaded"].set(f"{nice(got)}  ({percent:.2f} %)")
        values["Transfer rate"].set(f"{nice(now['speed'] if running else 0)}/sec")
        values["Time left"].set(clock(now["left"]) if running and now["left"] else "-")
        values["Resume capability"].set("Yes" if info.get("resume") else "No" if size else "-")
        self.title(f"{percent:.0f}% {self.name}")
        self.total.delete("all")
        self.total.create_rectangle(0, 0, self.width * percent / 100, px(self, 18), fill=GREEN, width=0)
        self.parts.delete("all")

        def paint(start, amount, colour):
            x = self.width * start / size
            self.parts.create_rectangle(x, 0, max(x + 1, self.width * (start + amount) / size),
                                        px(self, 14),
                                        fill=colour, width=0)

        if size and piece:
            for i in done:
                paint(i * piece, length(i), BLUE)
            for i, count, text in active.values():
                error = text.startswith("Error")
                paint(i * piece, length(i) if error else count, RED if error else BLUE)
        self.table.delete(*self.table.get_children())
        for number, (_, count, text) in sorted(active.items()):
            self.table.insert("", "end", values=(number, nice(count), text))
        self.after(500, self.refresh)


class Complete(tk.Toplevel):
    def __init__(self, app, url, path):
        super().__init__(app)
        self.app = app
        self.title("Download complete")
        self.resizable(False, False)
        box = ttk.Frame(self, padding=12)
        box.pack(fill="both", expand=True)
        size = path.stat().st_size if path.exists() else 0
        ttk.Label(box, text=f"Download complete\nDownloaded {nice(size)} ({size} Bytes)").pack(anchor="w")
        for title, value in (("Address", url), ("The file saved as", str(path))):
            ttk.Label(box, text=title).pack(anchor="w", pady=(8, 0))
            entry = ttk.Entry(box, width=70)
            entry.insert(0, value)
            entry.configure(state="readonly")
            entry.pack(fill="x")
        buttons = ttk.Frame(box)
        buttons.pack(pady=10)
        for text, command in (("Open", lambda: open_file(path)), ("Open with...", lambda: open_with(path)),
                              ("Open folder", lambda: open_folder(path)), ("Close", None)):
            if MAC and command and text == "Open with...":
                continue  # Finder has it in the right-click menu
            ttk.Button(buttons, text=text,
                       command=lambda c=command: (c and c(), self.destroy())).pack(side="left", padx=4)
        hide = tk.BooleanVar()

        def changed():
            app.show_complete.set(not hide.get())
            app.save_settings()
        ttk.Checkbutton(box, text="Don't show this dialog again", variable=hide,
                        command=changed).pack(anchor="w")
        front(self)


class UpdateOffer(tk.Toplevel):
    """What is new. Cancel shows what the user misses, Close leaves it for now."""

    def __init__(self, app, release, install, have):
        super().__init__(app)
        self.release, self.install, self.have = release, install, have
        self.title("Update SDM")
        self.resizable(False, False)
        self.box = None
        self.page(f"SDM {release['version']} is here", "What is new and fixed:", "", "Cancel", self.cancel)

    def page(self, title, intro, end, button, command):
        if self.box:
            self.box.destroy()
        self.box = box = ttk.Frame(self, padding=18)
        box.pack(fill="both")
        points = update.changes(self.release["notes"])
        ttk.Label(box, text=title, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        if points:
            ttk.Label(box, text=intro).pack(anchor="w", pady=(8, 4))
        for n, point in enumerate(points[:MOST_POINTS], 1):
            row = ttk.Frame(box)
            row.pack(anchor="w", pady=2)
            ttk.Label(row, text=f"{n}.", width=3, font=("Segoe UI", 10, "bold")).pack(side="left", anchor="n")
            ttk.Label(row, text=point, font=("Segoe UI", 10, "bold"), wraplength=px(self, 430)).pack(side="left")
        if len(points) > MOST_POINTS:
            ttk.Label(box, text=f"and {len(points) - MOST_POINTS} more").pack(anchor="w")
        if end:
            ttk.Label(box, text=end, wraplength=px(self, 460)).pack(anchor="w", pady=(10, 0))
        buttons = ttk.Frame(box)
        buttons.pack(pady=(16, 0))
        ttk.Button(buttons, text="Open download page" if MAC else "Update Now",
                   command=lambda: (self.destroy(), self.install())).pack(side="left", padx=8)
        ttk.Button(buttons, text=button, command=command).pack(side="left", padx=8)
        front(self)

    def cancel(self):
        self.page("Are you sure?", f"Without SDM {self.release['version']} you miss:",
                  f"You can go on with SDM {self.have}. SDM asks again the next time you open it or download something.",
                  "Close", self.destroy)


def find_links(text):
    """The http links in a text, each once."""
    found = re.findall(r"https?://[^\s<>\"']+", text)
    return list(dict.fromkeys(link.rstrip(".,;)") if "(" not in link else link for link in found))


class AddLinks(tk.Toplevel):
    """One link, or many (one per line, or any text with links in it)."""

    def __init__(self, app, done):
        super().__init__(app)
        self.done = done
        self.title("Add links")
        box = ttk.Frame(self, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Paste one link, or many links (one on each line)").pack(anchor="w")
        self.text = tk.Text(box, width=74, height=7, wrap="none", undo=True)
        self.text.pack(fill="both", expand=True, pady=8)
        try:
            self.text.insert("1.0", "\n".join(find_links(self.clipboard_get())))
        except tk.TclError:
            pass
        self.note = tk.StringVar()
        ttk.Label(box, textvariable=self.note).pack(side="left")
        ttk.Button(box, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(box, text="OK", command=self.ok).pack(side="right", padx=8)
        self.text.bind("<Control-Return>", lambda e: self.ok() or "break")
        self.text.bind("<Return>", self.enter)
        front(self)
        self.text.focus_set()

    def enter(self, event):
        """Enter means OK while there is only one line."""
        if "\n" not in self.text.get("1.0", "end-1c"):
            self.ok()
            return "break"

    def ok(self):
        links = find_links(self.text.get("1.0", "end"))
        if not links:
            self.note.set("No link found. A link starts with http:// or https://")
            return
        self.destroy()
        self.done(links)


class Links(tk.Toplevel):
    """Choose from many links. done(list of links, later)"""

    def __init__(self, app, links, done):
        super().__init__(app)
        self.links, self.done = links, done
        self.title(f"Download {len(links)} links")
        box = ttk.Frame(self, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Click a link to leave it out or take it back. Videos use your default quality.").pack(anchor="w")
        frame = ttk.Frame(box)
        frame.pack(fill="both", expand=True, pady=8)
        self.list = tk.Listbox(frame, selectmode="multiple", width=90, height=min(16, max(6, len(links))),
                               activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(frame, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)
        self.list.insert("end", *links)
        self.list.selection_set(0, "end")
        for text, command in (("Cancel", self.destroy), ("Download Later", lambda: self.finish(True)),
                              ("Start Download", lambda: self.finish(False)),
                              ("None", lambda: self.list.selection_clear(0, "end")),
                              ("All", lambda: self.list.selection_set(0, "end"))):
            side = "left" if text in ("All", "None") else "right"
            ttk.Button(box, text=text, command=command).pack(side=side, padx=4)
        front(self)

    def finish(self, later):
        chosen = [self.links[i] for i in self.list.curselection()]
        self.destroy()
        if chosen:
            self.done(chosen, later)


class NewLink(tk.Toplevel):
    """Finds the new address of a half finished file. use(url, auth) when it is the same file."""

    def __init__(self, app, item, use):
        super().__init__(app)
        self.app, self.item, self.use = app, item, use
        self.title("New link")
        self.resizable(False, False)
        box = ttk.Frame(self, padding=14)
        box.pack()
        ttk.Label(box, wraplength=px(self, 460), text=f"The link of {item['name']} has expired? Click the download "
                  "in your browser again: SDM takes the new link and goes on where it stopped.\n\n"
                  "Or paste the new link here:").pack(anchor="w")
        self.link = ttk.Entry(box, width=70)
        self.link.pack(fill="x", pady=8)
        self.note = tk.StringVar()
        ttk.Label(box, textvariable=self.note, wraplength=px(self, 460)).pack(anchor="w")
        ttk.Button(box, text="Cancel", command=self.destroy).pack(side="right")
        self.go = ttk.Button(box, text="Continue download", command=self.pasted)
        self.go.pack(side="right", padx=8)
        front(self)

    def pasted(self):
        links = find_links(self.link.get())
        if links:
            self.check(links[0], self.item["auth"])
        else:
            self.note.set("A link starts with http:// or https://")

    def check(self, url, auth, answered=None, reply=None):
        self.note.set("Checking the new link...")

        def look():
            error = ""
            try:
                _, size, ranged, _ = engine.probe(url, engine.browser_headers(auth),
                                                  engine.cookie_jar(auth and auth["cookies"]))
                if self.item["bytes"] and size != self.item["bytes"]:
                    error = "This is another file: its size is different."
                elif not ranged:
                    error = "This server cannot go on in the middle of a file."
            except Exception as e:
                error = f"The new link does not work: {e}"
            self.app.ui.put(lambda: self.checked(url, auth, error, answered, reply))
        threading.Thread(target=look, daemon=True).start()

    def checked(self, url, auth, error, answered, reply):
        good = not error and self.winfo_exists()
        if answered:  # another file stays with the browser
            reply["ok"] = bool(good)
            answered.set()
        if good:
            self.destroy()
            self.use(url, auth)
        elif self.winfo_exists():
            self.note.set(error)


class FirefoxOffer(tk.Toplevel):
    def __init__(self, app, add, update=False):
        super().__init__(app)
        self.title("Add SDM to Firefox")
        self.resizable(False, False)
        box = ttk.Frame(self, padding=14)
        box.pack()
        ttk.Label(box, wraplength=px(self, 400), text=(
            "There is a new version of the SDM extension for Firefox. Update it now?" if update else
            "Firefox is on this computer. Add the SDM extension, so that SDM can download files and videos "
            "from Firefox?") + "\n\nFirefox opens and asks you too: click Add there."
                  ).pack(anchor="w")
        buttons = ttk.Frame(box)
        buttons.pack(pady=(12, 0))
        ttk.Button(buttons, text="Update in Firefox" if update else "Add to Firefox",
                   command=lambda: (self.destroy(), add())).pack(side="left", padx=8)
        ttk.Button(buttons, text="No", command=self.destroy).pack(side="left", padx=8)
        front(self)


class Setup(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("Downloading required files")
        self.resizable(False, False)
        box = ttk.Frame(self, padding=14)
        box.pack()
        self.label, self.detail = tk.StringVar(value="Connecting..."), tk.StringVar()
        ttk.Label(box, textvariable=self.label).pack(anchor="w")
        self.bar = ttk.Progressbar(box, length=px(self, 420), maximum=100)
        self.bar.pack(pady=8)
        ttk.Label(box, textvariable=self.detail).pack(anchor="w")
        front(self)

    def show(self, label, done, total, speed):
        percent = done * 100 / total if total else 0
        self.label.set(label)
        self.bar["value"] = percent
        left = clock((total - done) / speed) if total and speed > 1 else "-"
        self.detail.set(f"{percent:.0f}%   {nice(done)} of {nice(total)}   "
                        f"{nice(speed)}/sec   Time left: {left}")
