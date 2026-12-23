"""Checks GitHub Releases for a newer SDM-Setup.exe."""
import hashlib, json, re, subprocess, tempfile, urllib.request
from pathlib import Path
import tools

API = "https://api.github.com/repos/{}/releases/latest"


def read(name):
    try:
        return (tools.APP / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def number(version):
    parts = [int(x) for x in re.findall(r"\d+", version)][:3]
    return tuple(parts + [0] * (3 - len(parts)))


def configured():
    repo = read("repo.txt")
    return "/" in repo and not repo.startswith("YOUR-")


def check():
    """Return the newer release as a dict, or None when up to date."""
    req = urllib.request.Request(API.format(read("repo.txt")),
                                 headers={"User-Agent": "SajitDownloadManager"})
    with urllib.request.urlopen(req, timeout=20) as r:
        release = json.load(r)
    if number(release["tag_name"]) <= number(read("version.txt")):
        return None
    for asset in release["assets"]:
        if asset["name"] == "SDM-Setup.exe":
            return dict(version=release["tag_name"].lstrip("v"), url=asset["browser_download_url"],
                        digest=asset.get("digest") or "", notes=release.get("body") or "")
    return None


def download(release, progress):
    path = Path(tempfile.mkdtemp(prefix="sdm-update-")) / "SDM-Setup.exe"
    tools.fetch(release["url"], path, progress)
    if release["digest"].startswith("sha256:"):
        if hashlib.sha256(path.read_bytes()).hexdigest() != release["digest"][7:]:
            path.unlink()
            raise IOError("the update file is damaged, please try again")
    return path


def install(path):
    """Run the installer quietly. The caller must close SDM right after."""
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"])
