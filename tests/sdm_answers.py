"""Runs SDM from the source and clicks Start Download in its windows, for tests/browser.py."""
import importlib.machinery, importlib.util, os, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
import dialogs, tools
folder = Path(os.environ["SDM_TEST_DATA"])
tools.DATA, tools.TOOLS = folder, folder / "tools"
loader = importlib.machinery.SourceFileLoader("sdm", str(root / "downloader.pyw"))
sdm = importlib.util.module_from_spec(importlib.util.spec_from_loader("sdm", loader))
sys.argv = ["sdm"]
loader.exec_module(sdm)
sdm.App.auto_check = sdm.App.offer_firefox = sdm.App.register_browsers = lambda self: None
app = sdm.App()
app.base.set(str(folder / "files"))
app.folders = {}
app.show_complete.set(False)


def answer():
    app.after(300, answer)
    for window in app.winfo_children():
        if isinstance(window, dialogs.FileInfo) and window.size.get() != "Checking...":
            window.finish(False)
        elif isinstance(window, dialogs.Links):
            window.finish(False)


answer()
app.mainloop()
