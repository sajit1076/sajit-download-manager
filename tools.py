"""Downloads yt-dlp, FFmpeg and Deno into the tools folder."""
import hashlib, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

# the installed SDM.exe keeps its files next to itself
APP = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
TOOLS = APP / "tools"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
YTDLP = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
FFMPEG = ("https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/"
          "ffmpeg-master-latest-win64-gpl.zip")
DENO = ("https://github.com/denoland/deno/releases/latest/download/"
        "deno-x86_64-pc-windows-msvc.zip")


def ready():
    return all((TOOLS / n).exists() for n in ("yt-dlp.exe", "ffmpeg.exe", "deno.exe"))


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
                with z.open(item) as src, open(TOOLS / name, "wb") as out:
                    shutil.copyfileobj(src, out)


def install(report):
    """report(label, done, total, speed)"""
    TOOLS.mkdir(exist_ok=True)
    step = lambda label: lambda d, t, s: report(label, d, t, s)
    new, sums = TOOLS / "yt-dlp.new", TOOLS / "SHA256SUMS"
    fetch(YTDLP + "yt-dlp.exe", new, step("File 1 of 3: yt-dlp"))
    fetch(YTDLP + "SHA2-256SUMS", sums, lambda *a: None)
    want = next(line.split()[0] for line in sums.read_text().splitlines()
                if line.split()[-1] == "yt-dlp.exe")
    if hashlib.sha256(new.read_bytes()).hexdigest() != want:
        new.unlink()
        raise IOError("yt-dlp checksum does not match, please try again")
    new.replace(TOOLS / "yt-dlp.exe")
    sums.unlink()
    for label, url, names in (("File 2 of 3: FFmpeg", FFMPEG, {"ffmpeg.exe", "ffprobe.exe"}),
                              ("File 3 of 3: Deno", DENO, {"deno.exe"})):
        if all((TOOLS / n).exists() for n in names):
            continue
        archive = TOOLS / "temp.zip"
        fetch(url, archive, step(label))
        unzip_only(archive, names)
        archive.unlink()
