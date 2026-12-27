"""Downloads yt-dlp, FFmpeg and Deno into the tools folder."""
import gzip, hashlib, os, platform, re, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

# the installed SDM.exe keeps its files next to itself
APP = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
MAC = sys.platform == "darwin"
DATA = APP  # settings, history and tools
if MAC:
    APP = Path(getattr(sys, "_MEIPASS", APP))  # the files inside SDM.app, which must not change
    DATA = Path.home() / "Library" / "Application Support" / "SDM"
    DATA.mkdir(parents=True, exist_ok=True)
    import certifi  # Python on a Mac has no list of trusted certificates of its own
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
TOOLS = DATA / "tools"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
YTDLP = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
# a fixed version that many people use: Smart App Control blocks unsigned files that Microsoft does not know
FFMPEG = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
FFMPEG_SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
DENO_PAGE = "https://github.com/denoland/deno/releases/latest"
DENO = ("https://github.com/denoland/deno/releases/latest/download/"
        "deno-x86_64-pc-windows-msvc.zip")
MAC_CPU = "arm64" if platform.machine() == "arm64" else "x64"
MAC_DENO = ("https://github.com/denoland/deno/releases/latest/download/deno-"
            + ("aarch64" if MAC_CPU == "arm64" else "x86_64") + "-apple-darwin.zip")
MAC_FFMPEG = "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/"
MAC_SHA256 = {
    "ffmpeg-darwin-arm64.gz": "8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa",
    "ffmpeg-darwin-x64.gz": "929b375c1182d956c51f7ac25e0b2b0411fb01f6f407aa15c9758efeb4242106",
    "ffprobe-darwin-arm64.gz": "d986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be",
    "ffprobe-darwin-x64.gz": "d4da574d6e2e197bd259b47d69cf262df9e312af24ad960444f6d806d3d4c186"}


def tool(name):
    """Full path of yt-dlp, ffmpeg, ffprobe or deno."""
    return TOOLS / (name + ("" if MAC else ".exe"))


def ready():
    return all(tool(n).exists() for n in ("yt-dlp", "ffmpeg", "deno"))


_runs = None


def ffmpeg_runs():
    """Does Windows let ffmpeg.exe run? Asked once, because Windows shows a message each time it blocks it."""
    global _runs
    if _runs is None:
        try:
            _runs = not subprocess.run([str(tool("ffmpeg")), "-version"], stdin=subprocess.DEVNULL, timeout=60,
                                       capture_output=True, creationflags=NOWIN).returncode
        except (OSError, subprocess.SubprocessError):
            _runs = False
    return _runs


def smart_app_control():
    """Is Windows' Smart App Control on? (2 = it only watches)"""
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\CI\Policy") as key:
            return winreg.QueryValueEx(key, "VerifiedAndReputablePolicyState")[0] == 1
    except OSError:
        return False


def fetch(url, dest, progress):
    """progress(bytes done, total bytes, bytes per second)"""
    req = urllib.request.Request(url, headers={"User-Agent": "SajitDownloadManager"})
    started, done = time.monotonic(), 0
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(262144):
            f.write(chunk)
            done += len(chunk)
            progress(done, total, done / max(time.monotonic() - started, 0.001))
    if total and done != total:
        raise IOError("download incomplete, please try again")


def unzip_only(archive, names):
    with zipfile.ZipFile(archive) as z:
        for item in z.namelist():
            name = item.rsplit("/", 1)[-1]
            if name in names:
                with z.open(item) as src, open(TOOLS / (name + ".new"), "wb") as out:
                    shutil.copyfileobj(src, out)
    archive.unlink()
    for name in names:
        put(TOOLS / name)


def put(path):
    """Use the new file. Windows does not allow that while the old one runs, so wait for it."""
    new = path.with_name(path.name + ".new")
    if MAC:
        new.chmod(0o755)
    for wait in (1, 2, 5, 10, 20, 0):
        try:
            return new.replace(path)
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install(report):
    """Gets the tools that are missing or old. report(label, done, total, speed)"""
    TOOLS.mkdir(exist_ok=True)
    step = lambda label: lambda d, t, s: report(label, d, t, s)
    get_ytdlp(step("File 1 of 3: yt-dlp"))
    (mac_ffmpeg if MAC else get_ffmpeg)(step("File 2 of 3: FFmpeg"))
    get_deno(step("File 3 of 3: Deno"))


def get_ytdlp(progress):
    asset, sums = "yt-dlp_macos" if MAC else "yt-dlp.exe", TOOLS / "SHA256SUMS"
    fetch(YTDLP + "SHA2-256SUMS", sums, lambda *a: None)
    want = next(line.split()[0] for line in sums.read_text().splitlines() if line.split()[-1] == asset)
    sums.unlink()
    path = tool("yt-dlp")
    if path.exists() and sha256(path) == want:
        return
    new = path.with_name(path.name + ".new")
    fetch(YTDLP + asset, new, progress)
    if sha256(new) != want:
        new.unlink()
        raise IOError("yt-dlp checksum does not match, please try again")
    put(path)


def get_ffmpeg(progress):
    """The version above. An older SDM took a new one each day: that stays if Windows lets it run."""
    global _runs
    mark, names = TOOLS / "ffmpeg.txt", {"ffmpeg.exe", "ffprobe.exe"}
    if all((TOOLS / n).exists() for n in names) and (
            mark.read_text() == FFMPEG_SHA256 if mark.exists() else ffmpeg_runs()):
        return
    archive = TOOLS / "temp.zip"
    fetch(FFMPEG, archive, progress)
    if sha256(archive) != FFMPEG_SHA256:
        archive.unlink()
        raise IOError("FFmpeg checksum does not match, please try again")
    unzip_only(archive, names)
    mark.write_text(FFMPEG_SHA256)  # also when Windows blocks it: do not download it again each time
    _runs = None


def get_deno(progress):
    """Only for bigger steps (2.9 to 2.10): it is a large file and yt-dlp needs no more."""
    if tool("deno").exists():
        with urllib.request.urlopen(urllib.request.Request(
                DENO_PAGE, headers={"User-Agent": "SajitDownloadManager"}), timeout=60) as r:
            newest = re.search(r"/tag/v(\d+)\.(\d+)", r.geturl())
        run = subprocess.run([str(tool("deno")), "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, timeout=60, creationflags=NOWIN)
        have = re.search(r"deno (\d+)\.(\d+)", run.stdout)
        if not newest or not have or [*map(int, newest.groups())] <= [*map(int, have.groups())]:
            return
    archive = TOOLS / "temp.zip"
    fetch(MAC_DENO if MAC else DENO, archive, progress)
    unzip_only(archive, {tool("deno").name})


def mac_ffmpeg(progress):
    archive = TOOLS / "temp.download"
    for name in ("ffmpeg", "ffprobe"):
        if tool(name).exists():
            continue
        asset = f"{name}-darwin-{MAC_CPU}.gz"
        fetch(MAC_FFMPEG + asset, archive, progress)
        if sha256(archive) != MAC_SHA256[asset]:
            archive.unlink()
            raise IOError(f"{name} checksum does not match, please try again")
        with gzip.open(archive) as src, open(TOOLS / (name + ".new"), "wb") as out:
            shutil.copyfileobj(src, out)
        archive.unlink()
        put(tool(name))
