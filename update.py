"""Checks GitHub Releases for a newer version."""
import hashlib, json, re, subprocess, tempfile
import urllib.error, urllib.parse, urllib.request
from pathlib import Path
import tools

SETUP = f"SDM-mac-{tools.MAC_CPU}.dmg" if tools.MAC else "SDM-Setup.exe"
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


def open_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "SajitDownloadManager"})
    return urllib.request.urlopen(req, timeout=20)


def page():
    return f"https://github.com/{read('repo.txt')}/releases/latest"


def changes(notes):
    """The points ("- ...") of the release notes."""
    return [line[2:].replace("**", "").strip() for line in notes.splitlines() if line.startswith("- ")]


def notes_file(repo, tag):
    try:
        with open_url(f"https://raw.githubusercontent.com/{repo}/{tag}/RELEASE_NOTES.md") as r:
            return r.read().decode("utf-8", "replace")
    except OSError:
        return ""


def from_website(repo):
    """The API allows few requests per IP address, the normal web page does not count.

    github.com/<repo>/releases/latest redirects to .../releases/tag/<tag>.
    """
    with open_url(f"https://github.com/{repo}/releases/latest") as r:
        final = r.geturl()
    if "/releases/tag/" not in final:
        raise IOError("no release has been published yet")
    tag = final.rsplit("/releases/tag/", 1)[1]
    url = f"https://github.com/{repo}/releases/download/{tag}/{SETUP}"
    notes = notes_file(repo, tag)
    if tools.MAC:
        try:
            open_url(url).close()
        except urllib.error.HTTPError:  # this release has no Mac version
            return {"tag_name": urllib.parse.unquote(tag), "body": notes, "assets": []}
    return {"tag_name": urllib.parse.unquote(tag), "body": notes,
            "assets": [{"name": SETUP, "browser_download_url": url}]}


def check():
    """Return the newer release as a dict, or None when up to date."""
    repo = read("repo.txt")
    try:
        with open_url(API.format(repo)) as r:
            release = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code not in (403, 429):  # only the rate limit has another way
            raise
        release = from_website(repo)
    if number(release["tag_name"]) <= number(read("version.txt")):
        return None
    for asset in release["assets"]:
        if asset["name"] == SETUP:
            return dict(version=release["tag_name"].lstrip("v"), url=asset["browser_download_url"],
                        digest=asset.get("digest") or "", notes=release.get("body") or "")
    return None


def download(release, progress):
    path = Path(tempfile.mkdtemp(prefix="sdm-update-")) / SETUP
    tools.fetch(release["url"], path, progress)
    if release["digest"].startswith("sha256:"):
        if hashlib.sha256(path.read_bytes()).hexdigest() != release["digest"][7:]:
            path.unlink()
            raise IOError("the update file is damaged, please try again")
    return path


def install(path):
    """Run the installer quietly. The caller must close SDM right after."""
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"])
