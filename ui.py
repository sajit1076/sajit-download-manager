"""Main window: menu, toolbar, categories, download list, right-click menu, settings."""
import json, time, webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import dialogs, engine, firefox, update
from tools import APP, DATA, MAC

CONTACT = "https://t.me/sajit_hasan"
HISTORY = DATA / "history.json"
KEEP = ("url", "direct", "name", "folder", "choice", "state", "playlist", "size", "path",
        "status", "added", "category")
EXTRA = {"first_url": "", "file": "", "stream": False, "title": "", "subs": "", "quiet": False, "bytes": 0}  # new in 3.8
FRESH = {"auth": None, "tries": 0, "had": 0, "retry_at": 0}  # never saved: auth holds the browser's cookies
GROUPS = ["All Downloads"] + list(engine.CATEGORIES) + ["Others", "Unfinished", "Finished"]


class MainWindow:
    """Mixed into App."""

    def build_ui(self):
        self.group = "All Downloads"
        menu = tk.Menu(self)
        for title, entries in (
                ("Tasks", (("Add links", self.add_url_box), ("Start Queue", self.start_queue),
                           ("Stop All", self.stop_all), None, ("Exit", self.close))),
                ("Downloads", (("Resume", self.resume), ("Stop", self.stop_selected),
                               ("New link (link expired)", self.ask_new_link),
                               ("Remove from list", self.remove), None,
                               ("Clear completed", self.clear_completed),
                               ("Clear whole list", self.clear_all))),
                ("Options", (("Settings", self.settings_dialog), ("Update Tools", self.update_tools))
                 + ((("Add to browser", self.open_guide),) if self.has_guide() else ())
                 + ((("Add to Firefox", self.add_to_firefox),) if firefox.XPI.exists() else ())),
                ("Help", (("Contact on Telegram", lambda: webbrowser.open(CONTACT)),
                          ("Check for Update", lambda: self.check_update(True)), None,
                          ("About SDM", self.about)))):
            sub = tk.Menu(menu, tearoff=False)
            for entry in entries:
                if entry:
                    sub.add_command(label=entry[0], command=entry[1])
                else:
                    sub.add_separator()
            menu.add_cascade(label=title, menu=sub)
        self.configure(menu=menu)

        if (APP / "banner.png").exists():  # big logo, centred at the top
            self.banner = tk.PhotoImage(file=str(APP / "banner.png"))
            ttk.Label(self, image=self.banner).pack(pady=(8, 0))
        bar = ttk.Frame(self, padding=(6, 4))
        bar.pack(fill="x")
        size = min((32, 48, 64), key=lambda n: abs(n - dialogs.px(self, 32)))
        self.icons = []
        for text, icon, command in (
                ("Add URL", "add", self.add_url_box), ("Resume", "resume", self.resume),
                ("Stop", "stop", self.stop_selected), ("Stop All", "stopall", self.stop_all),
                ("Delete", "delete", self.remove), ("Delete Completed", "clear", self.clear_completed),
                ("Settings", "settings", self.settings_dialog), ("Start Queue", "queue", self.start_queue)):
            options = dict(text=text, command=command, style="Toolbutton")
            file = APP / "icons" / f"{icon}{size}.png"
            if file.exists():
                self.icons.append(tk.PhotoImage(file=str(file)))
                options.update(image=self.icons[-1], compound="top")
            ttk.Button(bar, **options).pack(side="left", padx=2)
        ttk.Separator(self).pack(fill="x")

        ttk.Label(self, textvariable=self.status, padding=(8, 2)).pack(side="bottom", anchor="w")
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=6, pady=6)
        self.groups = ttk.Treeview(body, show="tree headings", selectmode="browse")
        self.groups.heading("#0", text="Categories")
        self.groups.column("#0", width=dialogs.px(self, 160))
        for name in GROUPS:
            parent = "All Downloads" if name in engine.CATEGORIES or name == "Others" else ""
            self.groups.insert(parent, "end", iid=name, text=name, open=True)
        self.groups.bind("<<TreeviewSelect>>", lambda e: self.show_group())
        body.add(self.groups, weight=0)

        columns = (("name", "File Name", 320), ("size", "Size", 90), ("status", "Status", 110),
                   ("left", "Time left", 90), ("rate", "Transfer rate", 110), ("added", "Date added", 110))
        self.table = ttk.Treeview(body, columns=[c[0] for c in columns], show="headings")
        for col, text, width in columns:
            self.table.heading(col, text=text, anchor="w")
            self.table.column(col, width=dialogs.px(self, width), stretch=col == "name")
        body.add(self.table, weight=1)

        self.popup = tk.Menu(self, tearoff=False)
        for entry in (("Open", self.open_selected), ("Open folder", self.folder_selected), None,
                      ("Resume", self.resume), ("Stop", self.stop_selected),
                      ("Copy address", self.copy_address), ("New link (link expired)", self.ask_new_link), None,
                      ("Remove from list", self.remove), ("Delete file from disk", self.delete_files),
                      None, ("Clear completed", self.clear_completed),
                      ("Clear whole list", self.clear_all)):
            if entry:
                self.popup.add_command(label=entry[0], command=entry[1])
            else:
                self.popup.add_separator()
        self.table.bind("<Button-3>", self.right_click)
        if MAC:  # the right button is number 2 there, and Control-click means the same
            self.table.bind("<Button-2>", self.right_click)
            self.table.bind("<Control-Button-1>", self.right_click)
            self.table.bind("<BackSpace>", lambda e: self.remove())
        self.table.bind("<Double-1>", lambda e: self.open_selected())
        self.table.bind("<Delete>", lambda e: self.remove())

    # ---- list
    def show_row(self, key):
        item = self.items[key]
        group = self.group
        show = (group == "All Downloads" or item["category"] == group
                or (group == "Finished" and item["state"] == "done")
                or (group == "Unfinished" and item["state"] != "done"))
        if show:
            self.table.move(key, "", "end")
        else:
            self.table.detach(key)

    def show_group(self):
        chosen = self.groups.selection()
        if chosen:
            self.group = chosen[0]
            for key in self.items:
                self.show_row(key)

    def add_item(self, url, direct, name, folder, choice, size, state, **extra):
        category = (engine.category(name) if direct
                    else "Music" if choice in ("audio", "mp3") else "Video")
        item = dict(url=url, direct=direct, name=name, folder=folder, choice=choice, state=state,
                    playlist=self.playlist.get(), size=size if "B" in size else "",
                    path="", status="Queued" if state == "waiting" else "Later",
                    added=time.strftime("%d %b %H:%M"), category=category)
        item = {**EXTRA, **FRESH, **item, "first_url": url, **extra}
        key = self.insert_row(item)
        self.save_history()
        return key

    def insert_row(self, item):
        key = self.table.insert("", "end", values=(item["name"], item["size"], item["status"],
                                                   "", "", item["added"]))
        self.items[key] = item
        self.show_row(key)
        return key

    def save_history(self):
        rows = [{k: item[k] for k in (*KEEP, *EXTRA)} for item in self.items.values()]
        try:
            temp = HISTORY.with_suffix(".tmp")
            temp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            temp.replace(HISTORY)
        except OSError:
            pass

    def load_history(self):
        try:
            for row in json.loads(HISTORY.read_text(encoding="utf-8")):
                item = {**EXTRA, "first_url": row["url"], **{k: row[k] for k in KEEP},
                        **{k: row[k] for k in EXTRA if k in row}, **FRESH}
                if item["state"] != "done":
                    item.update(state="paused", status="Stopped")
                self.insert_row(item)
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def right_click(self, event):
        row = self.table.identify_row(event.y)
        if row and row not in self.table.selection():
            self.table.selection_set(row)
        self.popup.tk_popup(event.x_root, event.y_root)

    def selected_path(self):
        for key in self.table.selection():
            item = self.items[key]
            return Path(item["path"]) if item["path"] else None

    def open_selected(self):
        running = [key for key in self.table.selection() if key in self.jobs]
        if running:
            return self.show_progress(running[0])
        path = self.selected_path()
        if path and path.exists():
            dialogs.open_file(path)
        elif path:
            messagebox.showinfo("Open", "The file was moved or deleted.")

    def folder_selected(self):
        path = self.selected_path()
        if path and path.exists():
            dialogs.open_folder(path)
        else:
            for key in self.table.selection():
                folder = Path(self.items[key]["folder"])
                if folder.exists():
                    dialogs.open_file(folder)
                break

    def copy_address(self):
        urls = [self.items[k]["url"] for k in self.table.selection()]
        if urls:
            self.clipboard_clear()
            self.last_clip = "\n".join(urls)  # so the clipboard watcher ignores it
            self.clipboard_append(self.last_clip)

    def remove(self):
        """Take items off the list. Finished files stay on disk."""
        for key in list(self.table.selection()):
            self.cancel(key, keep_done=False)

    def delete_files(self):
        keys = list(self.table.selection())
        if not keys or not messagebox.askyesno(
                "Delete file", "Delete the selected file(s) from your computer? This cannot be undone."):
            return
        for key in keys:
            path = self.items[key]["path"]
            try:
                if path:
                    Path(path).unlink(missing_ok=True)
            except OSError as e:
                messagebox.showerror("Delete file", str(e))
                continue
            self.cancel(key, keep_done=False)

    def clear_completed(self):
        for key in [k for k, v in self.items.items() if v["state"] == "done"]:
            self.cancel(key, keep_done=False)

    def clear_all(self):
        if messagebox.askyesno("Clear list", "Remove everything from the list? Unfinished downloads "
                               "are cancelled. Finished files stay on your computer."):
            for key in list(self.items):
                self.cancel(key, keep_done=False)

    # ---- windows
    def about(self):
        messagebox.showinfo("About SDM", "Sajit Download Manager (SDM) " + update.read("version.txt")
                            + "\n(c) 2026 Sajit Hasan\nFree and open source (MIT License)\n\n" + CONTACT)

    def settings_dialog(self):
        win = tk.Toplevel(self)
        win.title("Settings")
        win.resizable(False, False)
        box = ttk.Frame(win, padding=14)
        box.pack()
        for row, text in enumerate(("Download folder", "Default quality", "Connections",
                                    "Speed limit KB/s (0 = off)", "Start queue at (HH:MM)",
                                    "Downloads at the same time")):
            ttk.Label(box, text=text).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 10))
        ttk.Entry(box, textvariable=self.base, width=42).grid(row=0, column=1, sticky="w")
        ttk.Button(box, text="Browse", command=self.browse).grid(row=0, column=2, padx=4)
        ttk.Combobox(box, textvariable=self.quality, width=8, state="readonly",
                     values=["1080p", "720p", "480p", "360p"]).grid(row=1, column=1, sticky="w")
        ttk.Spinbox(box, textvariable=self.conns, from_=1, to=64, width=8).grid(row=2, column=1, sticky="w")
        ttk.Spinbox(box, textvariable=self.limit, from_=0, to=100000, width=8).grid(row=3, column=1, sticky="w")
        ttk.Entry(box, textvariable=self.when, width=10).grid(row=4, column=1, sticky="w")
        ttk.Spinbox(box, textvariable=self.together, from_=1, to=10, width=8).grid(row=5, column=1, sticky="w")
        for row, (text, var) in enumerate((("Download whole playlist", self.playlist),
                                           ("Watch clipboard for links", self.clip),
                                           ("Turn off PC when downloads finish", self.shutdown),
                                           ("Dark theme", self.dark)), 6):
            if MAC and var is self.shutdown:
                continue
            ttk.Checkbutton(box, text=text, variable=var, command=self.theme).grid(
                row=row, column=1, sticky="w")

        def close():
            self.save_settings()
            win.destroy()
        ttk.Button(box, text="OK", command=close).grid(row=10, column=1, pady=(10, 0), sticky="e")
        win.protocol("WM_DELETE_WINDOW", close)
        dialogs.front(win)

    def browse(self):
        chosen = filedialog.askdirectory(initialdir=self.base.get())
        if chosen:
            self.base.set(chosen)

    def theme(self):
        dark = self.dark.get()
        # the native Windows look in light mode; it cannot be recoloured, so dark uses clam
        native = "vista" in self.style.theme_names() and not dark
        self.style.theme_use("vista" if native else "clam")
        bg, fg, field = (("#1e1e1e", "#eeeeee", "#2d2d2d") if dark
                         else ("#f0f0f0", "#000000", "#ffffff"))
        self.style.configure("Treeview", rowheight=dialogs.px(self, 22))
        self.style.configure(".", background=bg, foreground=fg, fieldbackground=field)
        self.style.configure("Treeview", background=field, foreground=fg, fieldbackground=field)
        self.style.map("TCombobox", fieldbackground=[("readonly", field)])
        self.style.map("TButton", background=[("active", field)])
        self.style.map("TCheckbutton", background=[("active", bg)])
        self.configure(bg=bg)
        self.option_add("*Toplevel.background", bg)  # for windows opened from now on
