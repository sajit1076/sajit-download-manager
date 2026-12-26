"""Firefox: finds it, and hands it the signed SDM extension (Firefox then asks "Add?")."""
import os, subprocess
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


def added():
    """Is the extension already in a Firefox profile?"""
    profiles = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
    return any(profiles.glob(f"*/extensions/{ID}.xpi"))


def add():
    """Open the extension in Firefox. False if Firefox is not installed."""
    path = program()
    if path:
        subprocess.Popen([str(path), str(XPI)])
    return bool(path)
