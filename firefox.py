"""Firefox: finds it, and hands it the signed SDM extension (Firefox then asks "Add?")."""
import json, os, subprocess, zipfile
from pathlib import Path
from tools import APP

ID = "sdm@sajithasan"
XPI = APP / "sdm-firefox.xpi"


def program():
    """Path of firefox.exe, or None."""
    if os.name != "nt":
        return None
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = Path(winreg.QueryValue(
                root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe").strip('"'))
        except OSError:
            continue
        if path.is_file():
            return path
    return None


def version(xpi=None, folder=None):
    """The version of an extension file or folder, "" if it cannot be read."""
    try:
        if folder:
            return str(json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["version"])
        with zipfile.ZipFile(xpi or XPI) as z:
            return str(json.loads(z.read("manifest.json"))["version"])
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return ""


def added(old=False):
    """Is this version of the extension in a Firefox profile? old: any version."""
    profiles = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
    return any(old or version(file) == version() for file in profiles.glob(f"*/extensions/{ID}.xpi"))


def add():
    """Open the extension in Firefox. False if Firefox is not installed."""
    path = program()
    if path:
        subprocess.Popen([str(path), str(XPI)])
    return bool(path)
